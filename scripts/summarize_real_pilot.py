"""Write a compact, plain-Chinese scoreboard without altering original scores."""
import csv,json,sys
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_real_pilot as r

NAMES={'nl2-jsonlines':'从零实现 JSON Lines 读写库','nl2-retrying':'从零实现重试库',
 'feature-packaging':'补全 Python 包元数据处理','evo-requests':'升级 requests 的 URL 处理',
 'feature-sympy-nullspace':'DomainMatrix零空间与表示转换','feature-sympy-inverse':'近似比较与DomainMatrix求逆辅助功能',
 'feature-sympy-puiseux':'有理数与分数幂多项式运算','feature-sympy-smtlib':'两个数值表示辅助函数（验收名SMT-LIB）',
 'feature-fastapi':'恢复四个Pydantic兼容辅助函数'}
STOP={'early_exit':'模型主动结束','budget_boundary':'到达预算边界','timeout':'运行超时',
 'controller_error':'控制器出错','compaction_observed':'发生未验证的上下文压缩'}

def rows():
 result=[]
 for p in sorted(r.SUITE.glob('*/summary.json')):
  m=p.parent/'metadata.json'
  if not m.exists():continue
  meta=r.read_json(m);score=r.read_json(p);ev=p.parent/'evaluation/score.json'
  evaluation=r.read_json(ev)if ev.exists()else{}
  usage=[];events=p.parent/'events.jsonl'
  if events.exists():
   for line in events.read_text().splitlines():
    e=json.loads(line)
    if e.get('token_usage'):usage.append(e['token_usage'])
  result.append({'run_id':p.parent.name,'task_id':meta['task']['id'],'benchmark':meta['task']['benchmark'],
   'original_instance_id':meta['task']['instance_id'],'task_name':NAMES.get(meta['task']['id'],meta['task']['id']),'model':meta['model'],
   'provider':meta['provider'],'harness':meta['harness'],'probe':meta.get('probe',False),
   'status':score['status'],'reward':score.get('reward'),'budget':meta['budget'],
   'request_attempts':score.get('request_attempts'),'tool_calls':score.get('tool_calls'),
   'stop_reason':score.get('freeze_reason'),'tests':evaluation.get('tests'),'passed':evaluation.get('passed'),
   'failures':evaluation.get('failures'),'errors':evaluation.get('errors'),'skipped':evaluation.get('skipped'),
   'elapsed_seconds':score.get('elapsed_seconds'),
   'input_tokens':sum(u.get('input_tokens',0)for u in usage)if usage else None,
   'output_tokens':sum(u.get('output_tokens',0)for u in usage)if usage else None,
   'cached_input_tokens':sum(u.get('cached_input_tokens',0)for u in usage)if usage else None,
   'post_freeze_write_blocked':score.get('post_freeze_write_blocked'),
   'failure_examples':evaluation.get('failure_examples',[]),'score_path':str(ev.relative_to(r.ROOT))})
 quality_file=r.ROOT/'configs/experiments/task-quality-20261126.json'
 quality=r.read_json(quality_file)if quality_file.exists()else{}
 for row in result:
  q=quality.get(row['task_id'],{})
  row['screening_status']=q.get('screening_status','待筛选')
  row['quality_note']=q.get('quality_note','')
 return result

def main():
 data=rows();r.write_json(r.SUITE/'results.json',data)
 columns={'benchmark':'题源','task_name':'任务说明','screening_status':'筛选建议','quality_note':'解释或疑点','task_id':'本地任务ID','original_instance_id':'原始题目ID','model':'模型','harness':'运行框架','run_type':'运行类型','result_label':'结果','reward':'原始得分','request_attempts':'已用请求数','budget':'请求上限','stop_label':'停止方式','passed':'通过测试数','tests':'收集测试数','failures':'失败测试数','errors':'测试错误数','skipped':'跳过测试数','tool_calls':'命令工具调用数','elapsed_seconds':'耗时秒','input_tokens':'累计输入token','output_tokens':'累计输出token','cached_input_tokens':'累计缓存输入token','run_id':'运行编号','score_path':'原始评分位置'}
 with(r.SUITE/'results.csv').open('w',encoding='utf-8-sig',newline='')as f:
  w=csv.DictWriter(f,fieldnames=list(columns.values()));w.writeheader()
  for d in data:
   copy=dict(d,run_type='小预算探针'if d['probe']else'无效运行'if d['status']!='scored'else'B=50预实验',result_label='不计正式成绩'if d['probe']or d['status']!='scored'else'通过'if d['reward']==1 else'未通过',stop_label=STOP.get(d['stop_reason'],d['stop_reason']))
   w.writerow({label:copy.get(key)for key,label in columns.items()})
 valid=[d for d in data if not d['probe']and d['status']=='scored'];invalid=[d for d in data if not d['probe']and d['status']!='scored'];probes=[d for d in data if d['probe']]
 lines=['# Coding 原题预实验进度','',f'更新时间：{r.datetime.now(ZoneInfo("Asia/Singapore")).strftime("%Y-%m-%d %H:%M:%S")}（新加坡时间）。','',
   f'已完成有效模型运行 **{len(valid)} 次**；基础设施无效运行 **{len(invalid)} 次**；小预算探针 **{len(probes)} 次**。',
   '', 'B=50 是请求次数上限。模型提前结束后就验收，不把剩余次数自动补给它。因此“未通过”不一定表示50次都用完了。',
   '', '| 题源 | 任务 | 模型 | 结果 | 已用请求/上限 | 停止方式 | 测试通过/收集数（跳过） |',
   '|---|---|---|---|---|---|---|']
 for d in valid:
  lines.append(f'| {d["benchmark"]} | {d["task_name"]} | {d["model"]} | {"通过"if d["reward"]==1 else"未通过"} | {d["request_attempts"]}/{d["budget"]} | {STOP.get(d["stop_reason"],d["stop_reason"])} | {d["passed"]}/{d["tests"]}（{d["skipped"]}） |')
 lines+=['','## 三个不同题源的 DeepSeek 对照','', '同题面、同起点、同隐藏验收和同离线命令工具；模型与智能体框架不同，结果反映组合表现。','',
  '| 题源 | 任务 | GPT | DeepSeek |','|---|---|---|---|']
 for ident in ['nl2-jsonlines','feature-packaging','evo-requests']:
  pairs={p:next((d for d in valid if d['task_id']==ident and d['provider']==p),None)for p in ['gpt','deepseek']}
  def cell(d):return '尚未完成'if d is None else('通过'if d['reward']==1 else'未通过')+f'，{d["request_attempts"]}次请求'
  lines.append(f'| {r.task(ident)["benchmark"]} | {NAMES[ident]} | {cell(pairs["gpt"])} | {cell(pairs["deepseek"])} |')
 lines+=['','## 任务质量与难度证据','', '原始测试分数与是否适合筛选是两回事。SMT-LIB 与 FastAPI 样本已通过独立对照确认题面范围疑点，零空间和求逆样本待语义复核；这些0分不直接解释为长程能力失败。细节见质量标记和独立诊断。','', '质量标记：`configs/experiments/task-quality-20261126.json`。','', '## 结果解释口径','',
  '- 测试总数是本次实际收集的用例数；导入/收集失败时可能少于完整题目的用例数，不能用该比例衡量完成度。跳过不等于失败。',
  '- 原始评分不覆盖。环境故障、控制器故障和小预算探针单列，不当作 B=50 能力成绩。',
  '- GPT 为 ChatGPT 订阅登录的 Codex CLI；DeepSeek 为既有 API 渠道的 Claude Code。两者均只使用同一个离线 MCP 命令工具，不声称与原生默认工具配置完全等价。',
  '- 订阅模式控制的是提交状态边界，不是精确的计费通信上限。请求尝试含重试；输入 token 是多次上下文的累计量，不能当成单次上下文长度。',
  '- 这些是按可运行性挑选的预实验任务，不能推断五个 Benchmark 的总体难度。SymPy 多题属于同一仓库家族，不能视作独立仓库样本。',
  '', '逐次原始成绩和来源见 `runs/20261126-real-pilot/results.json`，可筛选表见同目录 `results.csv`。每次运行的 `retention-cleanup.json` 记录已删除的完整会话和临时提交归档。']
 (r.ROOT/'docs/pilot-status-20261126.md').write_text('\n'.join(lines)+'\n')
 print(f'Summarized: {len(valid)} valid, {len(invalid)} invalid, {len(probes)} probes')
if __name__=='__main__':main()
