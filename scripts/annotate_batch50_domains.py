"""Task-functional domain tree labels and source provenance; no solver outcomes used."""
import json,re
from pathlib import Path
R=Path(__file__).resolve().parents[1];C=R/'configs/batch50'
NL={
'python-slugify':('TEXT','normalization','slug','Slug生成'),
'markdownify':('TEXT','conversion','html_markdown','HTML转Markdown'),
'unidecode':('TEXT','normalization','transliteration','字符转写'),
'justext':('TEXT','extraction','boilerplate','网页正文提取'),
'markupsafe':('TEXT','encoding','markup_escape','标记文本转义'),
'parse':('TEXT','parsing','format_matching','格式模板解析'),
'schema':('UTIL','validation','schema','结构校验'),
'cerberus':('UTIL','validation','schema','结构校验'),
'voluptuous':('UTIL','validation','schema','结构校验'),
'tinydb':('DATA','database','document','文档数据库'),
'records':('DATA','database','sql_client','SQL访问工具'),
'freezegun':('DEV','testing','time_mock','时间模拟'),
'frontmatter':('TEXT','parsing','front_matter','文档元数据解析'),
'python-dotenv':('UTIL','config','environment','环境变量文件'),
'python-pathspec':('DEV','language','path_matching','路径匹配规则'),
'box':('UTIL','structures','mapping','映射数据结构'),
'schedule-master':('OPS','automation','scheduling','任务调度'),
'python-fsutil':('UTIL','filesystem','operations','文件操作'),
'aiofiles':('UTIL','filesystem','async_io','异步文件操作'),
'fuzzywuzzy':('TEXT','parsing','fuzzy_matching','模糊字符串匹配'),
'funcy':('UTIL','structures','functional','函数式工具'),
'asteval':('SCI','expressions','interpreter','表达式解释器'),
'sqlparse':('DATA','query','sql_parser','SQL解析与格式化'),
'math-verify':('ML','evaluation','math_answers','数学答案验证'),
'humanize':('TEXT','normalization','human_format','可读文本格式化'),
'tenacity':('UTIL','structures','retry','重试控制'),
'six':('DEV','language','compatibility','Python兼容接口')}
LONG={
'cs61_fa24_hog':('APP','games','dice','骰子游戏规则'),
'cs61_fa24_ants':('APP','games','tower_defense','塔防游戏逻辑'),
'cs61_fa24_scheme':('DEV','language','interpreter','Scheme解释器'),
'cs61_fa24_hw08':('UTIL','structures','linked_list','链表与结构操作'),
'cs61_fa24_cats':('APP','games','typing','打字游戏逻辑'),
'61810_util':('SYS','utilities','unix','Unix用户态工具'),
'61810_syscall':('SYS','kernel','syscalls','系统调用'),
'61810_pgtbl':('SYS','memory','page_tables','页表机制'),
'61810_cow':('SYS','memory','copy_on_write','写时复制'),
'61810_traps':('SYS','kernel','traps','陷阱与上下文恢复'),
'61810_lock':('SYS','concurrency','locking','多核锁与共享状态'),
'61810_fs':('SYS','filesystem','files_links','文件映射与链接'),
'61810_mmap':('SYS','memory','mmap','文件内存映射')}
def label(p):
 b=p['benchmark'];i=p['instance_id'];repo=p.get('repository','')
 if b=='NL2RepoBench':return NL.get(i)
 if b=='LongCLI-Bench':return LONG.get(i)
 if b=='FeatureBench V1.1':
  if 'puiseux' in i:return ('SCI','symbolic','series','有理指数级数')
  if 'runtests_pytest' in i:return ('DEV','testing','runner','测试运行器')
  if 'sphinx' in i:
   if 'domain_c' in i:return ('DEV','language','c_references','C语言文档引用')
   if 'util_nodes' in i:return ('DEV','documentation','document_tree','文档节点处理')
   if 'napoleon' in i:return ('DEV','documentation','docstrings','文档字符串解析')
   return ('DEV','documentation','cli','文档构建命令')
  if 'pydantic' in i:
   if 'deprecated' in i:return ('UTIL','validation','deprecated_fields','弃用字段行为')
   if 'pipeline' in i:return ('UTIL','validation','pipeline','数据校验流水线')
   if 'titles' in i:return ('UTIL','validation','schema_titles','Schema标题生成')
   if 'types_self' in i:return ('UTIL','validation','self_types','递归Self类型')
  if 'hatch' in i:return ('DEV','packaging','configuration' if 'config' in i else 'formatting','项目配置' if 'config' in i else '格式化工具集成')
 if b=='SWE-EVO':
  if 'requests' in i:return ('NET','http','url','URL处理')
  if 'pydantic' in i:return ('UTIL','validation','model_evolution','模型与类型校验演进')
  if 'dask' in i:return ('SCI','dataframe','distributed_processing','数据处理系统演进')
 if b=='SWE-bench Pro V2':
  if 'a20a5270' in i:return ('OPS','security','archive_traversal','归档路径穿越修复')
  if '40ade1f8' in i:return ('OPS','system_management','mount_facts','挂载信息采集')
  if 'c616e54a' in i:return ('DEV','language','dependency_discovery','模块依赖分析')
  if '3889ddeb' in i:return ('OPS','system_management','firewall_chains','防火墙规则链管理')
  if 'ansible' in i:return ('OPS','system_management','ansible','系统自动化功能')
  if 'qutebrowser' in i:return ('APP','desktop','browser_flags','浏览器启动参数')
  if 'd109cc7e' in i:return ('APP','content','list_model','书单数据模型')
  if 'e8084193' in i:return ('TEXT','parsing','marc_records','书目记录解析')
  if '7f6b722a' in i:return ('DATA','query','query_normalization','搜索查询规范化')
  if 'openlibrary' in i:return ('DATA','query','search_index','搜索索引更新')
  if 'flipt' in i:return ('NET','framework','flag_evaluation','功能开关评估接口')
 return None
if __name__=='__main__':
 tax=json.loads((C/'taxonomy.json').read_text());top={x['id']:x for x in tax['nodes']};rows=[]
 for p in sorted((R/'tasks/batch50').glob('*/provenance.json')):
  prov=json.loads(p.read_text());v=label(prov)
  if not v:print('UNCLASSIFIED_DOMAIN',p.parent.name);continue
  a,b,c,title=v;node=next(x for x in top[a]['children'] if x['id']==a+'.'+b);node.setdefault('children',[]);leafid=a+'.'+b+'.'+c
  if not any(x['id']==leafid for x in node['children']):node['children'].append({'id':leafid,'label':title})
  family=prov.get('repository') or prov.get('instance_id')
  if prov['benchmark']=='LongCLI-Bench' and prov['instance_id'].startswith('61810_'):family='mit-pdos/xv6-riscv-course-family'
  rows.append({'task_id':p.parent.name,'benchmark':prov['benchmark'],'instance_id':prov['instance_id'],'category_ids':[a,a+'.'+b,leafid],'category_labels':[top[a]['label'],node['label'],title],'auxiliary_tags':['coding',prov['benchmark']],'repository_family':family,'classification_basis':'按原题要求实现的功能分类；证据为instruction.md及来源记录，不使用模型成绩。'})
 (C/'domain-annotations.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n');(C/'taxonomy.json').write_text(json.dumps(tax,ensure_ascii=False,indent=2)+'\n');print('DOMAIN_ANNOTATIONS',len(rows))
