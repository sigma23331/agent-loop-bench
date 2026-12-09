from pathlib import Path
from collections import Counter
import gzip,json,math,subprocess,sys
build=Path(__file__).parent;project=Path(sys.argv[1]);stage=build/'release';cfg=stage/'configs/batch300-diverse';docs=stage/'docs/batch300-diverse'
def read(p):return json.loads(p.read_bytes())
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
dist=read(cfg/'distribution.json');sim=read(cfg/'similarity.json');summ=read(cfg/'training/summary.json')
full=sim['final300'];n=summ['added_count'];rows=read(cfg/'combined-index.json')['tasks']; nearest=read(cfg/'nearest-training-tasks.json')
def fmt(x):return '%.3f'%x
def pc(x):return '%.1f%%'%(x*100)
s=['# 多来源 300 题与训练集对照','','[300 题总表](table.md) · [测试索引](../../configs/batch300-diverse/combined-index.json) · [训练题单](training.md) · [逐题最近邻](../../configs/batch300-diverse/nearest-training-tasks.json)','','冻结 T01–T100。新版在 T101–T300 中保留上一版的 38 题，另 162 题取自原百题的七个 benchmark。沿用题保留原展示编号，替换题的跨版本标识以来源和 instance_id 为准。旧版题单和历史记录可独立回溯。','','| Benchmark | 冻结 100 | 上版新增 200 | 本版新增 200 | 本版 300 | 新增训练 |','|---|---:|---:|---:|---:|---:|']
for b in dist['all300']['benchmark']:
    s.append('| '+' | '.join([b]+[str(dist[k]['benchmark'].get(b,0)) for k in ['old100','prior_added200','new200','all300']]+[str(summ['sources'].get(b,0))])+' |')
s+=['','## 与训练集的相似度','',f'同一组 300 道测试题分别对照原训练 1,000 题和加入 {n} 道后的 {1000+n:,} 题。所有原训练题面都按冻结版本恢复，已核对全部 1,000 条上游行的 SHA-256。新增训练仅参与补题后比较。','','| 指标 | 原训练 | 补题后 |','|---|---:|---:|']
for code,label in [('benchmark','题源占比 TV'),('form','任务形态占比 TV'),('difficulty_estimate','静态难度占比 TV')]:
    s.append(f"| {label} | {fmt(full['before'][code]['TV'])} | {fmt(full['after'][code]['TV'])} |")
s.append('| 形态 × 难度的联合 TV | '+' | '.join(fmt(full[k]['difficulty_estimate']['joint_form_difficulty']['TV']) for k in ['before','after'])+' |')
s.append('| 题面最近邻 TF-IDF 余弦相似度中位数 | '+' | '.join(fmt(full[k]['nearest_cosine']['median']) for k in ['before','after'])+' |')
s+=['','TV 为总变差距离，取值 0–1。例如 0.30 表示要重新分配 30% 的样本权重才能让两组在所比较的分箱上一致。距离为 0 也只表示当前分箱占比相等。JS 散度及完整比例见[机器结果](../../configs/batch300-diverse/similarity.json)。',
'','| 任务交付 | 测试 | 原训练 | 补题后训练 |','|---|---:|---:|---:|']
cn={'package':'从零实现软件包','repair':'修复已有实现','feature/change':'新增功能、补齐或改造现有实现','course project':'补全课程项目','science function':'实现科学计算函数','release evolution':'版本演化','systems project':'系统实现或优化'}
for k in cn:
    s.append('| '+' | '.join([cn[k],pc(full['after']['form']['test'].get(k,0)),pc(full['before']['form']['train'].get(k,0)),pc(full['after']['form']['train'].get(k,0))])+' |')
s+=['','| 静态难度 | 测试实数 | 原训练估计 | 补题后训练估计 |','|---|---:|---:|---:|']
for k,name in [('easy','简单'),('medium','中等'),('hard','困难')]:
    s.append('| '+' | '.join([name,str(dist['all300']['difficulty'][k]),pc(full['before']['difficulty_estimate']['train_estimate'][k]),pc(full['after']['difficulty_estimate']['train_estimate'][k])])+' |')
s+=['','训练难度按原训练的 10 批 × 2 来源分层，每层从 50 道中按预固定散列抽 3 道，共 60 道。依据题面中的定位线索、交付范围、跨模块状态和外部接口静态分档，各层按原始题数加权。新增训练题全部使用逐题静态等级。测试分档沿用旧百题和各适配器的工作量标准。分来源的专家判断可能有系统性偏差。',f"层内重抽 1,600 次，补题后难度 TV 的描述性 95% 区间为 {full['after']['difficulty_estimate']['bootstrap_TV_95']}。该区间只体现训练抽样波动。逐题依据见[60 题复核表](../../configs/batch300-diverse/training-difficulty-review.json)。",
'','词面相似度采用前 512 个过滤后的英文词元、对数词频和固定在原 1,000 题的 IDF。每道测试题都检索全部训练题面，机器记录保留前三名。补题后中位数上升的一部分可以由候选规模增加解释；模板、术语、自然语言风格也会影响比较。训练内部检索排除同仓后，原 1,000 题的最近邻中位数为 '+fmt(sim['train_leave_one_repository_out_cosine']['median'])+'。','',
'## 拆分与静态核验','','七个旧来源服从同一目标：优先覆盖不同交付方式与功能，训练侧缺失的形态由独立题补齐。一些来源内部仍有仓库集中，例如 Hugging Face Transformers 的不同功能恢复题。淘汰了高度相似的模型配置候选，也排除了一个存在起点泄露疑点的 NL2RepoBench 候选。','',
'训练与测试按实际项目或任务家族隔离。SciCode 发布仓同时承载多个独立科学问题，按问题和主要数学交付区分；逐题保存家族依据。对归一化的来源实例、仓库或家族和题面指纹作了排查。TF-IDF 近邻用于定位相似需求，不能证明自然语言题意完全不同。','',
'200 个新增入口均由 Harbor 0.26.0 静态解析，检查了包内文件指纹、独立 verifier 与包装脚本。T01–T100 共 1,588 个冻结文件逐字节匹配前次快照。此次没有执行题目、参考解或训练。NL2RepoBench 的原测试需在以后的构建阶段从固定上游镜像取出，部分包依赖构建时联网或指定硬件；镜像与脚本的静态核验不代表实测通过。','',
'训练题型覆盖有所改善，原 1,000 道仍占训练集大多数。对后训练效果的结论需要独立运行数据。']
(docs/'report.md').write_text('\n'.join(s)+'\n')
extra=[json.loads(l) for l in gzip.open(cfg/'training/added-tasks.jsonl.gz')]
t=['# 本地训练补充集','',f"冻结云端 1,000 题，另纳入 {n} 个独立任务，合计 {1000+n:,} 题。新增 {summ['with_trajectory']} 道有可恢复的上游成功轨迹，其余 {summ['awaiting_trajectory']} 道可用于后续轨迹采集。",'',
'[合并训练索引](../../configs/batch300-diverse/training/combined-index.jsonl.gz) · [新增题的数据、起点和验收定位](../../configs/batch300-diverse/training/added-tasks.jsonl.gz) · [12 条工具轨迹](../../configs/batch300-diverse/training/nodebb-sft.jsonl.gz) · [清单指纹](../../configs/batch300-diverse/training/summary.json)','','以上三个压缩文件每行一条 JSON。合并索引的 manifest 和 line 字段定位原云端清单或本地补充清单，行号从 1 起。新增题用 instruction 字段作提示，source 等定位信息包含评分材料，应放在评测侧。NodeBB 轨迹保留原始可见用户消息、助手工具调用和工具返回，不含思考字段。成功标记取原 SWE-bench Pro 发布运行；新版 V2 验收此次没有重放。','',
'| 来源 | 仓库或家族 | 题目 | 难度 | 轨迹 |','|---|---|---|---|---|']
for r in extra:t.append('| '+' | '.join(str(x).replace('|','／').replace('\n',' ') for x in [r['benchmark'],r.get('repository_family',r['repository']),r.get('goal',r['instance_id']),r['difficulty'],'有' if r['trajectory_available'] else '待采集'])+' |')
(docs/'training.md').write_text('\n'.join(t)+'\n')
