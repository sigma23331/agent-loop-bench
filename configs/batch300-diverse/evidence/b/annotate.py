#!/usr/bin/env python3
"""Add function-level taxonomy and final subject screening to this source batch."""
import collections
import importlib.util
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from build import make_pro, read, write, ROOT

NEW = {
  'APP.content.message_timeline':'消息时间线与未读状态',
  'APP.content.message_composer':'消息编辑与引用格式',
  'APP.content.profile_display':'用户资料展示',
  'APP.content.call_interface':'音视频通话界面与状态',
  'APP.content.device_management':'设备记录与展示',
  'APP.content.mail_navigation':'邮件与会话导航',
  'APP.content.user_onboarding':'用户引导清单',
  'APP.content.cloud_file_browser':'云盘文件浏览',
  'APP.desktop.attachments':'桌面文件附件处理',
  'APP.desktop.browser_debugging':'浏览器与 Qt 诊断',
  'APP.desktop.browser_compatibility':'浏览器与运行时兼容性',
  'DATA.storage.browser_storage':'浏览器本地存储',
  'DATA.storage.digital_archives':'数字档案定位与读取',
  'DATA.storage.buffer_pool':'缓冲池与页面替换',
  'DATA.database.btree_indexes':'B+ 树索引',
  'DATA.query.record_normalization':'记录键与标识归一化',
  'DEV.documentation.automation_docs':'自动化工具文档生成',
  'DEV.language.cpp_coursework':'C++ 程序设计练习',
  'DEV.packaging.command_line_types':'命令行参数类型映射',
  'NET.protocol.device_driver':'网络设备驱动',
  'NET.framework.service_observability':'服务测试与可观测性',
  'OPS.automation.execution_state':'自动化执行状态访问',
  'OPS.system_management.system_facts':'主机事实采集',
  'OPS.system_management.link_aggregation':'链路聚合配置',
  'SCI.expressions.statistical_estimators':'统计估计与距离计算',
  'SYS.concurrency.worker_lifecycle':'工作进程生命周期',
  'SYS.utilities.process_tracking':'进程状态跟踪',
  'TEXT.parsing.markdown_outline':'Markdown 大纲与元数据',
  'UTIL.structures.trie':'前缀树数据结构',
}

EXACT={
'61810_fs':'SYS.filesystem.files_links','61810_lock':'SYS.concurrency.locking','61810_mmap':'SYS.memory.mmap',
'61810_net':'NET.protocol.device_driver','ap1400_2_hw26':'DEV.language.cpp_coursework','ap1400_2_hw35':'DEV.language.cpp_coursework',
'cmu15_445_p0':'UTIL.structures.trie','cmu15_445_p1':'DATA.storage.buffer_pool','cmu15_445_p2':'DATA.database.btree_indexes',
'cs61_fa24_cats':'APP.games.typing',
}

def category(item):
    repo=item['repository'];text=item['goal'].casefold()
    if item['instance_id'] in EXACT:return EXACT[item['instance_id']]
    if item['benchmark']=='SWE-EVO':
        return {'psf/requests':'NET.http.url','pydantic/pydantic':'UTIL.validation.model_evolution',
                'scikit-learn/scikit-learn':'SCI.expressions.statistical_estimators'}[repo]
    rules={
      'ansible/ansible':((r'playiterator','OPS.automation.execution_state'),(r'aix','OPS.system_management.system_facts'),
        (r'role documentation','DEV.documentation.automation_docs'),(r'unarchive','UTIL.filesystem.operations'),
        (r'link aggregation','OPS.system_management.link_aggregation'),(r'ini string','UTIL.config.configuration_values'),
        (r'fork|worker processes','SYS.concurrency.worker_lifecycle')),
      'element-hq/element-web':((r'indexeddb','DATA.storage.browser_storage'),(r'avatar','APP.content.profile_display'),
        (r'call|go live|broadcast','APP.content.call_interface'),(r'device sessions','APP.content.device_management'),
        (r'composer','APP.content.message_composer'),(r'room|thread|unread','APP.content.message_timeline')),
      'flipt-io/flipt':((r'validator|cue schema','UTIL.validation.schema'),(r'segment.*feature flags','NET.framework.flag_service'),
        (r'cached|caching','UTIL.structures.function_cache'),(r'tracing|telemetry|log encoding','NET.framework.service_observability')),
      'internetarchive/openlibrary':((r'marc','TEXT.parsing.marc_records'),(r'table of contents|markdown','TEXT.parsing.markdown_outline'),
        (r'query|search','DATA.query.query_normalization'),(r'cover archive','DATA.storage.digital_archives'),
        (r'author identifier|keyerror in make_work','DATA.query.record_normalization'),(r'luqum','DEV.documentation.document_tree'),
        (r'fntocli','DEV.packaging.command_line_types')),
      'navidrome/navidrome':((r'read/write database','DATA.database.async_connectors'),),
      'protonmail/webclients':((r'api error metrics','NET.framework.service_observability'),(r'blockquotes?|quoted section','APP.content.message_composer'),
        (r'address parsing','TEXT.parsing.format_matching'),(r'onboarding|smartbanner','APP.content.user_onboarding'),
        (r'device list|drive','APP.content.cloud_file_browser')),
      'qutebrowser/qutebrowser':((r'qobject','APP.desktop.browser_debugging'),(r'config','UTIL.config.configuration_values'),
        (r'duration','TEXT.parsing.format_matching'),(r'process data','SYS.utilities.process_tracking'),
        (r'warning filtering','DEV.testing.runner'),(r'qt','APP.desktop.browser_compatibility')),
    }
    defaults={'ansible/ansible':'OPS.system_management.ansible','element-hq/element-web':'APP.content.message_timeline',
              'flipt-io/flipt':'UTIL.config.configuration_values','internetarchive/openlibrary':'DATA.query.query_normalization',
              'navidrome/navidrome':'APP.content.music_library','protonmail/webclients':'APP.content.mail_navigation',
              'qutebrowser/qutebrowser':'APP.desktop.browser_compatibility','tutao/tutanota':'APP.desktop.attachments'}
    return next((leaf for pattern,leaf in rules.get(repo,[]) if re.search(pattern,text)),defaults[repo])


def main():
    workspace=HERE.parents[1]
    cache=Path('/private/tmp/diversity-b-cache')
    old_rows=read(HERE/'index.json');omit=set(read(workspace/'diversity-build/omit.json'))
    extra_subjects=re.compile(r'Certificate Error Wrapper|resolve from request host parameter',re.I)
    removed=[row for row in old_rows if row['task_id'] in omit or extra_subjects.search(row['goal'])]
    rows=[row for row in old_rows if row not in removed]
    manual_repair=set(read(workspace/'diversity-build/analysis/pro-repairs.json'))
    selection=read(cache/'selection-input.json');locks=read(cache/'image-locks.json')
    revision=read(HERE/'source-audit.json')['source_revisions']['pro']
    new=[]
    for i in (54,56,57,59,68):
        data=selection['pro'][i]
        if any(row['instance_id']==data['instance_id'] for row in rows):
            continue
        row=make_pro(HERE,data,locks[data['image']],revision)
        if i in (57,59,68):manual_repair.add(row['instance_id'])
        rows.append(row);new.append(row)
    old_tree=read(ROOT/'configs/batch100/taxonomy.json')
    names={}
    def walk(node):
        names[node['id']]=node['label']
        for child in node.get('children',[]):walk(child)
    for root in old_tree['nodes']:walk(root)
    names.update(NEW)
    used=set()
    for row in rows:
        leaf=category(row);first,second,_=leaf.split('.')
        tags=[first,f'{first}.{second}',leaf]
        row['category_ids']=tags;row['category_labels']=[names[k] for k in tags]
        row['classification_basis']='Task objective, mapped to frozen three-level taxonomy with recorded leaf extensions.'
        used.add(leaf)
        if row['benchmark']=='SWE-bench Pro V2':
            if 'base_commit' in row:row['instance_commit_component']=row.pop('base_commit')
            row['task_action']='repair' if row['instance_id'] in manual_repair else 'feature/change'
        write(HERE/'tasks'/row['task_id']/'provenance.json',row)
    write(HERE/'index.json',rows)
    write(HERE/'taxonomy-additions.json',{'taxonomy':'coding-domain-tree-v1',
        'new_nodes':[{'id':k,'parent_id':k.rsplit('.',1)[0],'label':v} for k,v in NEW.items() if k in used]})
    audit=read(HERE/'source-audit.json');audit.update(task_count=len(rows),counts=dict(collections.Counter(r['benchmark'] for r in rows)),
        repositories=dict(collections.Counter(r['repository'] for r in rows)),
        late_removed=[{'id':r['task_id'],'goal':r['goal'],'reason':'manual security-sensitive topic screen'} for r in removed],
        late_replacements=[{'id':r['task_id'],'goal':r['goal'],'task_action':r['task_action']} for r in new])
    write(HERE/'source-audit.json',audit)
    print(audit['late_removed']);print(audit['late_replacements']);print(len(rows))


if __name__=='__main__':main()
