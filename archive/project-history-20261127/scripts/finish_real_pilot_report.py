"""Build the task-level screening table and a plain-Chinese experiment report."""
import csv,json,sys
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r
from scripts.summarize_real_pilot import rows,NAMES

SOURCES={
 'NL2RepoBench':{'paper':'https://arxiv.org/abs/2512.12730','code':'https://github.com/multimodal-art-projection/NL2RepoBench','data':'https://github.com/multimodal-art-projection/NL2RepoBench/tree/781a1da1ee41fb8edb0bed22f586d69111610edf/test_files'},
 'FeatureBench V1.1':{'paper':'https://arxiv.org/abs/2602.10975','code':'https://github.com/LiberCoders/FeatureBench','data':'https://huggingface.co/datasets/LiberCoders/FeatureBench/tree/76b4a45/data'},
 'SWE-EVO':{'paper':'https://arxiv.org/abs/2512.18470','code':'https://github.com/SWE-EVO/SWE-EVO','data':'https://huggingface.co/datasets/Fsoft-AIC/SWE-EVO'}}

def outcome(d):
    if not d:return '未运行'
    word='通过'if d['reward']==1 else'未通过'
    if d['errors']:
        tests=f'{d["passed"]}项通过，另有测试导入/收集错误'
    else:
        tests=f'{d["passed"]}项通过、{d["failures"]}项失败'
        if d['skipped']:tests+=f'、{d["skipped"]}项跳过'
    return f'{word}；{d["request_attempts"]}次请求；{tests}'

def main():
    data=rows();valid=[d for d in data if not d['probe']and d['status']=='scored']
    gpt=[d for d in valid if d['provider']=='gpt'];deep=[d for d in valid if d['provider']=='deepseek']
    groups=defaultdict(list)
    for d in gpt:groups[d['task_id']].append(d)
    quality=r.read_json(r.ROOT/'configs/experiments/task-quality-20261126.json');reg=r.entries()
    screening=[]
    for ident,ds in groups.items():
        c=reg[ident];q=quality.get(ident,{});dd=next((d for d in deep if d['task_id']==ident),None);source=SOURCES[c['benchmark']]
        screening.append({'题源':c['benchmark'],'本地任务ID':ident,'原始题目ID':c['instance_id'],
          '题面任务说明':NAMES.get(ident,ident),'GPT首轮':outcome(ds[0]),
          'GPT原始验收通过次数':f'{sum(d["reward"]==1 for d in ds)}/{len(ds)}',
          'GPT各次实际请求数':'、'.join(str(d['request_attempts'])for d in ds),
          'DeepSeek同题对照':outcome(dd),'预检':'起点未通过、参考实现通过'if c['preflight']['passed']else'待验证',
          '筛选建议':q.get('screening_status','待筛选'),'原因或疑点':q.get('quality_note',''),
          '题面位置':c['prompt_source'],'论文':source['paper'],'代码':source['code'],'数据集或原题入口':source['data']})
    with(r.SUITE/'task-screening.csv').open('w',encoding='utf-8-sig',newline='')as f:
        writer=csv.DictWriter(f,fieldnames=list(screening[0]));writer.writeheader();writer.writerows(screening)
    r.write_json(r.SUITE/'task-screening.json',screening)
    local=r.datetime.now(ZoneInfo('Asia/Singapore')).strftime('%Y-%m-%d %H:%M')
    cleanup_file=r.SUITE/'retention-summary.json';cleanup=r.read_json(cleanup_file)if cleanup_file.exists()else None
    repeats=len(gpt)-len(groups)
    lines=['# Coding 原题预实验总结','',f'更新：{local}（新加坡时间）。','',
      f'本轮完成 **{len(groups)} 道原题的 GPT 首轮试跑、{repeats} 次独立复跑，以及3个不同 Benchmark 各1道题的 DeepSeek 对照**。所有模型运行都设置了 B=50 上限。另有1次工具接入无效运行和2次小预算检查，均单独记录，不算能力成绩。','',
      '**最值得保留的结论：已有题源确实能直接开展自动评测，但“原测试未通过”还需要检查失败原因。DeepSeek 有两题用满50次请求仍未通过；另有两道 FeatureBench 样本出现经独立对照确认的题面范围疑点，先暂缓筛选。**','',
      '## 先看三个同题对照','',
      '| 题源／题目 | GPT首轮 | DeepSeek | 本轮如何处理 |','|---|---|---|---|']
    for ident in ['nl2-jsonlines','feature-packaging','evo-requests']:
        a=groups[ident][0];b=next(d for d in deep if d['task_id']==ident)
        note={'nl2-jsonlines':'先复核字符串、输出格式和异常处理细节，不急于认定长程难题。',
              'feature-packaging':'目前最值得继续复测的单次B=50失败候选；仍需核对剩余格式要求。',
              'evo-requests':'保留作通过对照。这个具体版本升级只有一个明确缺陷修复，不能代表整个题源。'}[ident]
        lines.append(f'| {a["benchmark"]}／{ident} | {"通过"if a["reward"]==1 else"未通过"}，{a["request_attempts"]}次请求 | {"通过"if b["reward"]==1 else"未通过"}，{b["request_attempts"]}次请求 | {note} |')
    lines+=['','两道 DeepSeek 失败样本，初步满足你设定的“该配置在B=50下未通过”的单次观察条件；还不能据此断言稳定难度，或断言失败一定来自长程开发。','',
      '## 全部题目的结果','',
      '下面的“通过次数”是原始验收结果，包括首轮和复跑。带范围疑点的0分保持原样，但不直接计作模型能力失败。','',
      '| 题目（按题面要求） | GPT通过次数／运行数 | GPT各次请求数 | 筛选建议 |','|---|---|---|---|']
    for d in screening:lines.append(f'| {d["题面任务说明"]} | {d["GPT原始验收通过次数"]} | {d["GPT各次实际请求数"]} | {d["筛选建议"]} |')
    lines+=['','**B=50是上限，不是必须用完50次。** 模型生成一次回复计一次请求，一次回复可以安排多个命令。模型提前说完成，就冻结代码并验收。例如GPT的jsonlines在8次请求后交卷，26项测试通过、1项失败；这不证明再给42次也无法修好。','',
      '“跳过”是原测试按环境条件不执行的项目，不算失败；测试导入失败时，收集的数量可能少于完整用例数，不能把表面通过比例当完成度。','',
      '## 两个应先暂缓的样本','',
      '- **SMT-LIB文件名对应的样本**：题面实际只要求恢复两个数值辅助函数。即使放入原始正确实现，其他被遮蔽的上下文仍使原验收失败；保留GPT实际两个函数、恢复其余上下文后，原测试通过。',
      '- **FastAPI兼容辅助函数样本**：题面明确只要求四个函数，并排除更广的注解分析；完美四函数加包导出仍未通过。保留GPT实际四函数、恢复其他上下文后，58项原测试全过。','',
      '这些额外上下文包含参考代码，只用于评分后的定位，**不能计作GPT成功，也没有反馈给后续被测会话**。原始成绩均未覆盖。零空间和求逆两个样本也出现未列出辅助函数相关失败，但尚未完成同等强度的范围对照，先标为待复核。','',
      '完整说明见 [题面范围核对](featurebench-scope-review-20261126.md)。本地数据校验码与官方固定版本一致，恢复的隐藏测试也与官方test_patch逐字节相同，因此这些疑点不是由下载错版本或恢复错测试造成的。该发现只覆盖本轮具体样本，不外推到整个FeatureBench。','',
      '## 建议下一轮怎么选','',
      '1. 优先复核 packaging：DeepSeek确实用满50次未通过，GPT多次也未全过。先确认剩余大小写、编码、换行等要求是否足够明确，再决定保留。',
      '2. 保留 requests 与分数幂多项式任务作通过对照，检验后续框架改动有没有把原来能过的题弄坏。',
      '3. 暂缓已确认或待核对范围的样本，不为了让它们成为难题而改题面、改测试。',
      '4. 将“题面要求—起始代码被删范围—验收范围一致”增加为接入条件。起点失败、参考解通过，只能说明测试链条能工作，还不能证明任务范围合理。','',
      'Conan多功能版本演进题也做了准备尝试，但原镜像下载限时未完成，固定摘要的镜像源尝试也未成功；没有启动模型，不计成任务失败。LongCLI和SWE-bench Pro本轮未进入模型试跑，保留后续接入。','',
      '## 运行方式和结果边界','',
      '- GPT：`gpt-6.1-sol / medium`，ChatGPT订阅登录的Codex CLI；未使用付费OpenAI API。DeepSeek：`deepseek-flash + Claude Code`，使用已有API渠道。',
      '- 两者使用同题面、同代码起点、同Linux容器和同一个离线命令工具。模型写代码后停止修改，复制为交卷版本，再在另一个容器里跑原测试，隐藏结果不回传。',
      '- 本轮使用Docker与自动化脚本；不是原生Harbor默认工具组合的等价性证明。脚本目前面向这批Python题。模型与框架不同，成绩反映组合表现。',
      '- 请求尝试包含重试；订阅钩子能锁住交卷状态，不能精确保证没有额外模型通信消耗。未把请求数换算成实际账单或额度比例。',
      '- 部分依赖环境做了重建，SWE-EVO按覆盖记录F2P/P2P的原测试文件验收；这不是原作者整套trajectory入口的复现。具体适配与版本指纹已记录。',
      '- 这是按可运行性选择的小批量预实验，不能据此给五个Bench排总体难度。多道SymPy题属于同一个仓库家族，后续训练和测试仍要按家族隔离。','',
      '## 文件和清理','']
    if cleanup:
        mb=cleanup['after']['suite']['allocated_bytes']/1024**2
        lines.append(f'本轮实验目录约 **{mb:.2f} MiB**（按分配块统计）。已清理完整模型对话、重复临时日志、本轮临时源码与登录副本；临时容器和本轮镜像标签的处理记录见清理清单。')
    else:lines.append('模型运行已按次删除完整对话和临时提交归档；最终资源清理记录正在生成。')
    lines+=['','保留的是原始成绩、题面与版本指纹、代码改动、必要控制事件、关键反例和结论。完整对话已删除，不能声称可完整回放；重新运行需要重建环境并重新预检。','',
      '- [题目筛选表（每题一行）](../runs/20261126-real-pilot/task-screening.csv)：保留论文、代码、数据集链接及筛选建议。',
      '- [逐次运行表](../runs/20261126-real-pilot/results.csv)：中文列名，区分原始结果、接入无效运行和小预算检查。',
      '- [独立核查结果](../runs/20261126-real-pilot/validation-summary.json)：检查预算、隔离、冻结后拒写及成功成绩的原测试编号覆盖。',
      '- [清理清单](../runs/20261126-real-pilot/retention-summary.json)。','',
      '核查旧成绩的命令不会调用模型：','',
      '```sh','./scripts/bench-python scripts/summarize_real_pilot.py',
      './scripts/bench-python scripts/audit_real_results.py','```','',
      '后续新实验应使用新计划和结果目录，避免覆盖本轮材料。此次配置已达到授权运行数上限，不会继续自动启动模型。']
    (r.ROOT/'docs/gpt-pilot-report-20261126.md').write_text('\n'.join(lines)+'\n')
    print('Report/task screening table written:',len(screening),'tasks,',len(valid),'valid trials')
if __name__=='__main__':main()
