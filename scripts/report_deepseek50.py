"""Report coverage, Harbor passes and tool feedback round trips for a frozen batch."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from statistics import mean, median
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.render_batch100_table import DIFFICULTIES, FUNCTIONAL_TYPES
from scripts.run_multimodel import DEFAULT_CONFIG, dump, read, slots

DEFAULT_OUTPUT = ROOT / 'runs/20261207-deepseek50-new'
DEFAULT_TASKS = DEFAULT_CONFIG.parent / 'deepseek50-new-tasks-20261207.json'
HISTORICAL_RESULTS = ROOT / 'runs/20261127-sample10/results.json'
HISTORICAL_MANIFEST = ROOT / 'configs/experiments/batch50-sample10-execution-20261127.json'
DISK_BASELINE = 'disk-baseline-resume-01.json'
DOCKER_DISK = Path.home() / 'Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw'
DISK_REPORT_FILES = {'analysis.json', 'analysis.md', DISK_BASELINE}


def requests_so_far(attempt, summary):
    if summary is not None:
        return summary['request_attempts']
    path = attempt / 'controller/requests.jsonl'
    count = 0
    if path.exists():
        with path.open() as stream:
            for line in stream:
                if not line.endswith('\n'):
                    break
                row = json.loads(line)
                count += row['event'] == 'forwarded' and row['generation']
    return count


TRANSIENT_HTTP = {408, 429, 500, 502, 503, 504, 529}


def connection_review(attempt):
    path = attempt / 'controller/requests.jsonl'
    if not path.exists():
        return None
    requests = {}
    faults = {}
    complete = set()
    with path.open() as stream:
        for line in stream:
            if not line.endswith('\n'):
                break
            event = json.loads(line)
            if not event.get('generation'):
                continue
            ident, kind = event.get('request_id'), event['event']
            if kind == 'forwarded':
                requests[ident] = len(requests) + 1
            elif kind in ('upstream_error', 'stream_error'):
                faults[ident] = {'kind': kind, 'error': event.get('error')}
            elif kind == 'upstream_response' and event['status'] in TRANSIENT_HTTP:
                faults[ident] = {'kind': 'transient_http', 'status': event['status']}
            elif kind == 'message_evidence':
                if event['protocol_ok']:
                    complete.add(ident)
                else:
                    faults.setdefault(ident, {'kind': 'incomplete_stream'})
    observed = [(requests[ident], detail) for ident, detail in faults.items() if ident in requests]
    if not observed:
        return None
    last_success = max((requests[ident] for ident in complete - faults.keys() if ident in requests), default=0)
    return {
        'status': 'recovered' if last_success > max(number for number, _ in observed) else 'unrecovered',
        'faults': [{'request': number, **detail} for number, detail in sorted(observed)],
        'last_complete_response': last_success or None,
    }


def collect(plan, metadata):
    rows = []
    wall_seconds = []
    for model, task, repeat, slot in slots(plan):
        attempts = sorted(slot.glob('attempt-*'), key=lambda p: int(p.name.rsplit('-', 1)[1]))
        row = {k: metadata[task['id']][k] for k in ('difficulty', 'source', 'functional_type')}
        row.update(model=model['id'], task=task['id'], repeat=repeat, attempts=len(attempts),
                   cohort='current', state='not_started', request_attempts=0)
        for attempt in attempts:
            summary_path = attempt / 'summary.json'
            summary = read(summary_path) if summary_path.exists() else None
            row['request_attempts'] += requests_so_far(attempt, summary)
            if summary:
                start = read(attempt / 'start.json')['started_at']
                finish = summary.get('finished_at') or datetime.fromtimestamp(
                    summary_path.stat().st_mtime, timezone.utc
                ).isoformat()
                wall_seconds.append((datetime.fromisoformat(finish) - datetime.fromisoformat(start)).total_seconds())
        if attempts:
            path = attempts[-1] / 'summary.json'
            if path.exists():
                summary = read(path)
                row.update(state=summary['state'], end_reason=summary['end_reason'],
                           score_status=summary['score_status'], reward=summary.get('harbor_reward'),
                           latest_request_attempts=summary['request_attempts'],
                           tool_feedback_responses=summary.get('tool_feedback_responses'),
                           returned_model=summary.get('returned_model'), result=str(path))
            else:
                row['state'] = 'in_progress_or_interrupted'
            connection = connection_review(attempts[-1])
            if connection is not None:
                row['connection_review'] = connection
                if connection['status'] == 'unrecovered' and row['state'] == 'completed':
                    row.update(original_score_status=row['score_status'], original_end_reason=row['end_reason'],
                               state='failed', score_status='excluded_connection_or_stream_error',
                               end_reason='unrecovered_connection_or_stream_error')
        rows.append(row)
    return rows, wall_seconds


def historical_trials(current_rows, budget):
    historical_budget = read(HISTORICAL_MANIFEST)['budget']
    records = read(HISTORICAL_RESULTS)
    entries = records['results']
    old_ids = {entry['id'] for entry in entries}
    if (old_ids & {row['task'] for row in current_rows}
            or len(old_ids) != len(entries) or historical_budget != budget):
        raise ValueError('Historical and current cohorts must be disjoint and use the same request cap')
    if sum(entry['attempts'] for entry in entries) != records['total_attempts']:
        raise ValueError('Historical request counts disagree with the frozen results')
    index = read(ROOT / 'configs/batch100/combined-index.json')
    tasks = {row['display_id']: row for row in index['tasks']}
    return [
        {
            'task': entry['id'], 'model': entry['model'], 'repeat': 1, 'attempts': 1,
            'cohort': 'historical', 'state': 'completed',
            'difficulty': tasks[entry['id']]['difficulty'],
            'source': tasks[entry['id']]['benchmark'],
            'functional_type': index['catalogue_view'][entry['id']]['functional_type'],
            'end_reason': entry['stop'], 'score_status': 'passed' if entry['reward'] == 1 else 'model_assertion_failed',
            'reward': entry['reward'], 'request_attempts': entry['attempts'],
            'latest_request_attempts': entry['attempts'], 'tool_feedback_responses': None,
            'result': str(HISTORICAL_RESULTS),
        }
        for entry in entries
    ]


def metrics(rows, budget):
    valid = [r for r in rows if r['state'] == 'completed'
             and r.get('score_status') in ('passed', 'model_assertion_failed')]
    interaction_samples = [r for r in valid if r.get('tool_feedback_responses') is not None]
    passed = sum(r['reward'] == 1 for r in valid)
    interactive = sum(r['tool_feedback_responses'] > 0 for r in interaction_samples)
    rounds = [r['latest_request_attempts'] for r in valid]
    budget_used = sum(count >= budget for count in rounds)
    return {'scheduled': len(rows), 'states': dict(Counter(r['state'] for r in rows)),
            'valid_scored': len(valid), 'passes': passed,
            'pass_rate': passed / len(valid) if valid else None,
            'interaction_observed': len(interaction_samples), 'interaction_met': interactive,
            'interaction_rate': interactive / len(interaction_samples) if interaction_samples else None,
            'mean_interaction_rounds': mean(rounds) if rounds else None,
            'request_budget_used': budget_used,
            'request_budget_used_rate': budget_used / len(valid) if valid else None}


def disk_snapshot(output, docker_disk):
    used = logical = 0
    seen = set()
    for directory, _, files in os.walk(output):
        for name in files:
            if Path(directory) == output and (name in DISK_REPORT_FILES or name.startswith('tmp')):
                continue
            path = Path(directory) / name
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            identity = (info.st_dev, info.st_ino)
            if identity not in seen:
                seen.add(identity)
                used += info.st_blocks * 512
                logical += info.st_size
    try:
        docker_allocated = docker_disk.stat().st_blocks * 512
    except OSError:
        docker_allocated = None
    return {'measured_at': datetime.now(timezone.utc).isoformat(),
            'run_artifacts_allocated_bytes': used, 'run_artifacts_logical_bytes': logical,
            'docker_vm_file_allocated_bytes': docker_allocated}


def disk_report(output):
    base_path = output / DISK_BASELINE
    if not base_path.exists():
        return None
    baseline = read(base_path)
    current = disk_snapshot(output, Path(baseline['docker_vm_file']))
    used = 'docker_vm_file_allocated_bytes'
    now, before = current[used], baseline[used]
    return {
        'baseline': baseline, 'current': current,
        'run_artifacts_allocated_bytes_added_since_baseline': (
            current['run_artifacts_allocated_bytes'] - baseline['run_artifacts_allocated_bytes']
        ),
        'docker_vm_file_allocated_bytes_delta_since_baseline': (
            now - before if now is not None and before is not None else None
        ),
    }


def report(output, task_file):
    plan = read(output / 'plan.json')
    current, durations = collect(plan, {r['id']: r for r in read(task_file)['tasks']})
    budget = plan['budget']
    retry_path = output / 'transport-retry-plan.json'
    retry = read(retry_path) if retry_path.exists() else None
    if retry is not None and retry['state'] in ('queued', 'running', 'waiting_for_batch_resume'):
        for row in current:
            if (row['task'] in retry['candidates'] and row['attempts'] == 1
                    and row['state'] == 'completed' and row.get('reward') != 1
                    and row.get('latest_request_attempts', 0) >= budget and row.get('connection_review')):
                row.update(original_score_status=row['score_status'], score_status='provisional_transport_replay')
    historical = historical_trials(current, budget) if output == DEFAULT_OUTPUT and plan['mode'] == 'real' else []
    rows = current + historical
    overall = metrics(rows, budget)
    pending = sum(r['state'] in ('not_started', 'in_progress_or_interrupted') for r in current)
    average = mean(durations) if durations else None
    result = {
        'mode': plan['mode'], 'generated_at': datetime.now(timezone.utc).isoformat(),
        'request_budget_per_trial': budget,
        'interaction_rounds_definition': 'Mean generation attempts including request retries among valid scored trials',
        'request_budget_used_definition': 'Share of valid scored trials reaching the generation request cap',
        'pass_definition': 'Harbor reward 1 among valid scored trials',
        'interaction_definition': 'At least one completed Messages response to a request carrying an offline tool result',
        'total_generation_attempts_including_prior_attempts': sum(r['request_attempts'] for r in rows),
        'overall': overall,
        'by_cohort': {'本批新题': metrics(current, budget),
                      **({'历史十题': metrics(historical, budget)} if historical else {})},
        'generation_attempts_by_cohort': {
            'current': sum(r['request_attempts'] for r in current),
            'historical': sum(r['request_attempts'] for r in historical),
        },
        'failures_by_reason': dict(Counter(r.get('end_reason', 'unknown') for r in rows if r['state'] == 'failed')),
        'connection_review': [
            {'task': r['task'], 'trial_state': r['state'], 'end_reason': r.get('end_reason'),
             'provisional': r.get('score_status') == 'provisional_transport_replay', **r['connection_review']}
            for r in current if r.get('connection_review') is not None
        ],
        'by_difficulty': {label: metrics([r for r in rows if r['difficulty'] == name], budget)
                          for name, label in DIFFICULTIES.items() if any(r['difficulty'] == name for r in rows)},
        'by_type': {label: metrics([r for r in rows if r['functional_type'] == name], budget)
                    for name, label in FUNCTIONAL_TYPES.items() if any(r['functional_type'] == name for r in rows)},
        'by_source': {source: metrics([r for r in rows if r['source'] == source], budget)
                      for source in sorted({r['source'] for r in rows})},
        'timing': {'observed_attempts': len(durations), 'mean_attempt_seconds': average,
                   'median_attempt_seconds': median(durations) if durations else None,
                   'pending_slots': pending,
                   'estimated_remaining_seconds_at_observed_pace': pending * average if average else None},
        'tasks': rows,
    }
    disk = disk_report(output)
    if disk is not None:
        result['disk'] = disk
    if retry is not None:
        result['transport_retry'] = retry
    return result


def markdown(result):
    states = result['overall']['states']
    settled = sum(states.get(state, 0) for state in ('completed', 'failed'))
    total = result['overall']['scheduled']
    heading = '# DeepSeek 批次统计' if settled == total else '# DeepSeek 批次进度统计'
    timestamp = datetime.fromisoformat(result['generated_at']).astimezone(ZoneInfo('Asia/Singapore'))
    lines = [heading, '',
             f"更新于 {timestamp:%Y-%m-%d %H:%M}（新加坡时间）。",
             f"已结束 {settled}/{total} 题，运行模式为 `{result['mode']}`。",
             f"全部尝试累计生成请求 {result['total_generation_attempts_including_prior_attempts']} 次。", '',
             '通过率以有效 Harbor 评分为分母。交互达标指离线工具反馈回传后至少收到一次完整模型响应。',
             '平均交互轮次按有效轮次的实际生成请求数计算，含请求重试。'
             f"用满请求占比按达到每题 {result['request_budget_per_trial']} 次上限的有效轮次计算。", '']

    def ratio(numerator, denominator):
        if denominator == 0:
            return '—'
        return f'{numerator}/{denominator}（{numerator / denominator:.1%}）'

    def table(title, groups):
        lines.extend([f'## {title}', '', '| 分组 | 计划题数 | 有效评分 | 通过率 | 交互达标率 | 平均交互轮次 | 用满请求占比 |',
                      '|---|---:|---:|---:|---:|---:|---:|'])
        for name, stats in groups.items():
            passed = ratio(stats['passes'], stats['valid_scored'])
            interactive = ratio(stats['interaction_met'], stats['interaction_observed'])
            rounds = stats['mean_interaction_rounds']
            average = f'{rounds:.1f}' if rounds is not None else '—'
            budget_used = ratio(stats['request_budget_used'], stats['valid_scored'])
            lines.append(f"| {name} | {stats['scheduled']} | {stats['valid_scored']} | "
                         f"{passed} | {interactive} | {average} | {budget_used} |")
        lines.append('')

    if '历史十题' in result['by_cohort']:
        counts = result['generation_attempts_by_cohort']
        lines.extend([
            f"累计请求包括本批 {counts['current']} 次和历史批次 {counts['historical']} 次。",
            '合计跨两个批次。历史记录使用 DeepSeek Flash，本批使用共享网关的 DeepSeek V4.1 Flash。',
            '历史请求日志缺少工具结果回传的响应证据，交互达标率仅使用可验证的轮次。', '',
        ])
    table('总体', {'全部': result['overall'], **result['by_cohort']})
    table('分难度', result['by_difficulty'])
    table('分功能类型', result['by_type'])
    table('分题源', result['by_source'])
    if result['failures_by_reason']:
        lines.extend(['## 异常轮次', ''])
        lines.extend(f'- `{reason}` {count} 题' for reason, count in result['failures_by_reason'].items())
        lines.append('')
    if result['connection_review']:
        lines.extend(['## 连接与响应流核查', '',
                      '传输异常后无完整响应的轮次从通过率和交互达标率分母移除。'
                      '若后续收到完整响应并正常结束，保留原评分。', ''])
        for row in result['connection_review']:
            if row['trial_state'] == 'in_progress_or_interrupted':
                detail = '轮次尚无最终结果'
            else:
                detail = {'recovered': '后续收到完整响应', 'unrecovered': '后续未收到完整响应'}[row['status']]
            if row.get('provisional'):
                detail += '，用满预算且未通过，原分已保留，补跑前暂缓计入汇总'
            affected = '、'.join(str(fault['request']) for fault in row['faults'])
            lines.append(f"- {row['task']} 的请求 {affected} 出现异常，{detail}。")
        lines.append('')
    if 'transport_retry' in result:
        retry = result['transport_retry']
        labels = {'queued': '等待原队列结束', 'waiting_for_batch_resume': '原队列暂停，补跑尚未启动',
                  'running': '补跑中', 'complete': '已结束', 'ended_with_errors': '结束时存在异常'}
        ids = '、'.join(retry['candidates'])
        selected = '、'.join(retry['selected']) or '待核定'
        lines.extend(['## 传输异常补跑', '', f'- 核查题号 {ids}。状态为{labels[retry["state"]]}。',
                      f'- 确认补跑 {selected}。每题最多另开一次尝试。', ''])
    if 'disk' in result:
        disk = result['disk']
        baseline = datetime.fromisoformat(disk['baseline']['measured_at']).astimezone(ZoneInfo('Asia/Singapore'))
        total = disk['current']['run_artifacts_allocated_bytes'] / 1024**2
        added = disk['run_artifacts_allocated_bytes_added_since_baseline'] / 1024**2
        vm_delta = disk['docker_vm_file_allocated_bytes_delta_since_baseline']
        lines.extend([
            '## 磁盘占用', '',
            f'- 本批产物目录实际分配 {total:.1f} MiB，含暂停前已保存的结果与轨迹。',
            f'- 自 {baseline:%m-%d %H:%M}（新加坡时间）的续跑测量点起新增 {added:+.1f} MiB。',
        ])
        if vm_delta is not None:
            lines.append(f'- Docker 共享磁盘文件同期变化 {vm_delta / 1024**3:+.2f} GiB，也受其他 Docker 工作负载影响。')
        lines.append('')
    return '\n'.join(lines)


def save_report(output, value):
    for name, body in (('analysis.json', dump(value) + '\n'), ('analysis.md', markdown(value))):
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=output, delete=False) as file:
            temporary = Path(file.name)
            file.write(body)
        temporary.replace(output / name)


def watch_reports(output, task_file, supervisor_log, *, initial_delay=1800):
    """Refresh the local report every 30 minutes until the batch supervisor exits."""
    next_update = time.monotonic() + initial_delay
    while True:
        finished = any(line.startswith('batch runner exit code:') for line in supervisor_log.read_text().splitlines())
        now = time.monotonic()
        if finished or now >= next_update:
            subprocess.run([sys.executable, '-B', __file__, '--output', str(output), '--task-file',
                            str(task_file), '--save'], stdout=subprocess.DEVNULL, check=True)
            value = read(output / 'analysis.json')
            print(dump({'generated_at': value['generated_at'], 'overall': value['overall'],
                        'supervisor_finished': finished}), flush=True)
            if finished:
                return
            next_update = now + 1800
        time.sleep(max(0.1, min(15, next_update - time.monotonic())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--task-file', type=Path, default=DEFAULT_TASKS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--save', action='store_true', help='Save the report beside plan.json')
    mode.add_argument('--watch-supervisor-log', type=Path, help='Refresh reports every 30 minutes until this log records batch exit')
    args = parser.parse_args()
    output = args.output.resolve()
    task_file = args.task_file.resolve()
    if args.watch_supervisor_log:
        watch_reports(output, task_file, args.watch_supervisor_log.resolve())
        return
    value = report(output, task_file)
    if args.save:
        save_report(output, value)
    print(dump({k: v for k, v in value.items() if k != 'tasks'}))


if __name__ == '__main__':
    main()
