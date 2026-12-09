"""Instruction-based fallback tiers for systems tasks without explicit TODO markers."""
import hashlib,json,re
from pathlib import Path
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50';S=R.parent/'reference_bench/longcli-bench/tasks_long_cli'
scopes={
'61810_util':('medium','实现sleep、pingpong、primes、find、xargs等多个用户态工具，涉及进程、管道及文件遍历；工作分布在多个程序。'),
'61810_syscall':('medium','新增trace与sysinfo，连接用户接口、系统调用分派和进程／内存信息采集。'),
'61810_pgtbl':('hard','同时处理加速系统调用的共享页、页表遍历输出与页面访问位检测，涉及用户／内核地址空间和页表状态。'),
'61810_cow':('hard','实现写时复制fork，协调共享页、写入缺页处理、物理页引用与释放，以及内核写用户内存的行为。'),
'61810_traps':('hard','实现栈回溯与定时alarm，涉及陷阱入口、寄存器保存恢复、系统调用及中断后恢复执行。'),
'61810_lock':('hard','优化多核内存分配和buffer cache锁，兼顾竞争、并行性与缓存／分配正确性。'),
'61810_fs':('hard','实现大文件块映射和符号链接，涉及磁盘布局、块回收、路径解析及系统调用行为。'),
'61810_mmap':('hard','实现文件内存映射，协调VMA、延迟缺页加载、取消映射／写回及进程生命周期。')}
annotations=[]
for name,(tier,reason) in scopes.items():
 p=S/name/'INSTRUCTION.md';raw=p.read_bytes();t=raw.decode();annotations.append({'benchmark':'LongCLI-Bench','instance_id':name,'difficulty':tier,'difficulty_confidence':'low','determination_method':'instruction_scope_annotation','reason':reason,'instruction_sha256':hashlib.sha256(raw).hexdigest(),'instruction_headings':re.findall(r'^#{1,4}\s+(.+)',t,re.M),'mentioned_file_references':sorted(set(re.findall(r'(?:kernel|user)/[\w./-]+\.(?:c|h|S)',t))),'model_results_used':False,'note':'题面路径引用不是必须改动的文件数；系统题TODO为零不表示简单。'})
(C/'scope-annotations.json').write_text(json.dumps(annotations,ensure_ascii=False,indent=2)+'\n')
p=C/'catalogue.json';cat=json.loads(p.read_text());idx={(x['benchmark'],x['instance_id']):x for x in annotations}
for row in cat:
 a=idx.get((row['benchmark'],row['instance_id']))
 if a:row.update(difficulty=a['difficulty'],difficulty_confidence=a['difficulty_confidence'],difficulty_annotation=a)
p.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n')
p=C/'difficulty-policy.json';x=json.loads(p.read_text());x['fallback_annotation']='Missing placeholders remain unclassified until instruction-scope annotation. Systems tiers use explicit cross-component mechanisms/state invariants; evidence, method and low confidence recorded; no model outcomes used.';p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
print('ANNOTATED',len(annotations))
