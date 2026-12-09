"""Decode Hadoop's Avro-Json history into the shared normalized job pipeline."""
import json
import re
from domain import array, integer, job_id, obj, require, text

NAMESPACE = 'org.apache.hadoop.mapreduce.jobhistory.'
JOB_CLASSES = {'JOB_SUBMITTED': 'JobSubmitted', 'JOB_INITED': 'JobInited',
               'JOB_FINISHED': 'JobFinished', 'JOB_FAILED': 'JobUnsuccessfulCompletion',
               'JOB_KILLED': 'JobUnsuccessfulCompletion'}


def remember(records, key, record):
    if key in records:
        require(records[key] == record)
    else:
        records[key] = record


def parse_document(document):
    text(document)
    lines = document.splitlines()
    require(bool(lines) and lines[0] == 'Avro-Json')
    rest = [line for line in lines[1:] if line.strip()]
    require(bool(rest))
    try:
        schema = json.loads(rest[0])
        obj(schema)
        require(schema.get('type') == 'record')
        events = [json.loads(line) for line in rest[1:]]
    except (ValueError, UnicodeDecodeError) as exc:
        from domain import Fault
        raise Fault(422) from exc
    job_records, starts, finishes = {}, {}, {}
    for wrapped in events:
        obj(wrapped)
        kind = text(wrapped.get('type'))
        if kind in JOB_CLASSES:
            record = obj(obj(wrapped.get('event')).get(NAMESPACE + JOB_CLASSES[kind]))
            remember(job_records, 'terminal' if kind in ('JOB_FINISHED', 'JOB_FAILED', 'JOB_KILLED') else kind,
                     {'kind': kind, 'record': record})
            continue
        if not isinstance(kind, str):
            continue
        matched = re.fullmatch(r'(MAP|REDUCE)_ATTEMPT_(STARTED|FINISHED|FAILED|KILLED)', kind)
        if matched is None:
            continue
        family, action = matched.groups()
        if action == 'STARTED':
            classname = 'TaskAttemptStarted'
        elif action == 'FINISHED':
            classname = 'MapAttemptFinished' if family == 'MAP' else 'ReduceAttemptFinished'
        else:
            classname = 'TaskAttemptUnsuccessfulCompletion'
        record = obj(obj(wrapped.get('event')).get(NAMESPACE + classname))
        identity = text(record.get('attemptId'))
        match = re.fullmatch(r'attempt_([0-9]+)_([0-9]+)_(m|r)_([0-9]+)_([0-9]+)', identity)
        require(match is not None)
        require(record.get('taskType') == family and match[3] == ('m' if family == 'MAP' else 'r'))
        value = {'record': record, 'family': family, 'action': action, 'parts': list(match.groups())}
        remember(starts if action == 'STARTED' else finishes, identity, value)
    require('JOB_SUBMITTED' in job_records and 'JOB_INITED' in job_records and 'terminal' in job_records)
    require(set(finishes) <= set(starts))
    return job_records, starts, finishes


def history_job(body):
    job_records, starts, finishes = parse_document(body.get('history'))
    submitted = job_records['JOB_SUBMITTED']['record']
    inited = job_records['JOB_INITED']['record']
    terminal = job_records['terminal']['record']
    identity = job_id(submitted.get('jobid'))
    require(job_id(inited.get('jobid')) == identity and job_id(terminal.get('jobid')) == identity)
    terminal_kind = job_records['terminal']['kind']
    state = 'SUCCEEDED' if terminal_kind == 'JOB_FINISHED' else terminal.get('jobStatus')
    require(state in ('SUCCEEDED', 'FAILED', 'KILLED'))
    require(terminal_kind == 'JOB_FINISHED' or state in ('FAILED', 'KILLED'))
    tasks = {}
    counter_groups = []
    for aid, start_event in starts.items():
        parts = start_event['parts']
        start = start_event['record']
        end_event = finishes.get(aid)
        end = end_event['record'] if end_event else {}
        time = integer(start.get('startTime'))
        finish = integer(end.get('finishTime', 0))
        require(not finish or finish >= time)
        action = end_event['action'] if end_event else None
        attempt_state = {'FINISHED': 'SUCCEEDED', 'FAILED': 'FAILED', 'KILLED': 'KILLED', None: 'RUNNING'}[action]
        attempt = {'id': aid, 'state': attempt_state, 'startTime': time, 'finishTime': finish,
                   'hostname': end.get('hostname', start.get('hostname', '')), 'error': end.get('error', '')}
        task_id = 'task_' + '_'.join(parts[:4])
        task = tasks.setdefault(task_id, {'id': task_id, 'type': start_event['family'], 'attempts': []})
        task['attempts'].append(attempt)
        counters = obj(end.get('counters', {}))
        for group in array(counters.get('groups', [])):
            obj(group)
            counts = []
            for count in array(group.get('counts')):
                obj(count)
                value = integer(count.get('value'))
                counts.append({'name': text(count.get('name')), 'totalCounterValue': value,
                               'mapCounterValue': value if start_event['family'] == 'MAP' else 0,
                               'reduceCounterValue': value if start_event['family'] == 'REDUCE' else 0})
            counter_groups.append({'counterGroupName': text(group.get('name')), 'counter': counts})
    for task in tasks.values():
        attempts = task['attempts']
        latest = max(attempts, key=lambda attempt: int(attempt['id'].rsplit('_', 1)[1]))
        task.update(state=latest['state'], startTime=min(attempt['startTime'] for attempt in attempts),
                    finishTime=0 if any(attempt['finishTime'] == 0 for attempt in attempts)
                    else max(attempt['finishTime'] for attempt in attempts))
    return {'id': identity, 'name': text(submitted.get('jobName')), 'user': text(submitted.get('userName')),
            'state': state, 'startTime': integer(inited.get('launchTime')), 'finishTime': integer(terminal.get('finishTime'), 1),
            'tasks': list(tasks.values()), 'counters': counter_groups, 'conf': body.get('conf', []),
            'flowID': body.get('flowID', ''), 'parents': body.get('parents', [])}
