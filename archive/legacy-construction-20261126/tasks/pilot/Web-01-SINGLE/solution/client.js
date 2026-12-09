(async () => {
  const data = await (await fetch('/data')).json();
  const $ = id => document.getElementById(id);
  const communities = [...data.neighborhoods].sort((a,b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const months = [...data.months].sort();
  const fields = {人口:['population','人'],经济:['median_income','元'],治安:['crime_count','件']};
  const name = n => `${n.name} (${n.id})`;
  const lower = s => s.replace(/[A-Z]/g,c => c.toLowerCase());
  const fieldsToSave = ['left','right','start','end','swapped'];
  const storageKey = 'community-report-draft';
  const current = await (await fetch('/api/report')).json();
  const savedDraft = JSON.parse(localStorage.getItem(storageKey) || 'null');
  let base = savedDraft?.base ?? current;
  const initial = savedDraft?.draft ?? current;
  const community = id => communities.find(n => n.id === id);
  let left, right, start, end, swapped;
  function apply(report) {
    left = community(report.left);
    right = community(report.right);
    ({start,end,swapped} = report);
  }
  apply(initial);
  const draft = () => ({left:left.id, right:right.id, start, end, swapped});
  const changed = () => fieldsToSave.some(key => base[key] !== draft()[key]);
  let pending = null;
  let busy = false;
  const element = (tag,text,attrs={}) => {const e=document.createElement(tag);if(text!==null)e.textContent=text;for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
  function candidates(side) {
    const list=$(side+'-candidates');list.replaceChildren();
    const query=lower($('search-'+side).value.trim());
    const matches=communities.filter(n=>lower(n.name).includes(query)||lower(n.id).includes(query));
    if(!matches.length)list.append(element('p','无匹配社区'));
    for(const n of matches){
      const button=element('button',name(n));
      button.onclick=()=>{
        if(n.id===(side==='left'?right:left).id){$('community-error').textContent='请选择不同社区';return;}
        if(side==='left')left=n;else right=n;
        $('community-error').textContent='';edited();
      };
      list.append(button);
    }
  }
  for(const side of ['left','right']){$('search-'+side).oninput=()=>candidates(side);candidates(side);}
  for(const id of ['start','end']){
    for(const m of months)$(id).append(element('option',m,{value:m}));
    $(id).value=id==='start'?start:end;
    $(id).onchange=()=>{
      const nextStart=$('start').value,nextEnd=$('end').value;
      if(nextStart>nextEnd){$('range-error').textContent='开始月份不能晚于结束月份';$('start').value=start;$('end').value=end;return;}
      start=nextStart;end=nextEnd;$('range-error').textContent='';edited();
    };
  }
  function edited() {
    if (changed()) localStorage.setItem(storageKey, JSON.stringify({base,draft:draft()}));
    else localStorage.removeItem(storageKey);
    render();
  }
  function updateControls() {
    const locked = busy || pending !== null;
    for (const id of ['start','end','search-left','search-right','swap','save']) $(id).disabled = locked;
    for (const button of document.querySelectorAll('.candidates button')) button.disabled = locked;
  }
  $('swap').onclick=()=>{ swapped=!swapped; edited(); };

  function merge(origin, local, remote) {
    const merged = {};
    const clashes = new Set();
    for (const field of fieldsToSave) {
      merged[field] = local[field] === origin[field] ? remote[field] : local[field];
      if (local[field] !== origin[field] && remote[field] !== origin[field] && local[field] !== remote[field]) {
        clashes.add(field);
      }
    }
    const groups = [];
    if (merged.start > merged.end || clashes.has('start') || clashes.has('end')) {
      groups.push({label:'月份范围冲突', keys:['start','end']});
    }
    if (merged.left === merged.right || clashes.has('left') || clashes.has('right')) {
      groups.push({label:'社区选择冲突', keys:['left','right']});
    }
    return {merged, groups};
  }
  async function put(value, revision) {
    const response = await fetch('/api/report', {method:'PUT', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...value,revision})});
    if (![200,409].includes(response.status)) throw new Error('保存失败');
    return {ok:response.ok, report:await response.json()};
  }
  function saved(report) {
    base = report;
    apply(report);
    pending = null;
    localStorage.removeItem(storageKey);
    $('conflicts').replaceChildren();
    render();
  }
  function showResolution(local, remote, refreshed = false) {
    const {merged,groups} = merge(base,local,remote);
    pending = {local,remote,merged,groups};
    const conflicts = $('conflicts');
    conflicts.replaceChildren();
    if (refreshed) conflicts.append(element('p','服务器已更新，请重新确认'));
    for (const group of groups) {
      const region = element('section',null,{role:'region','aria-label':group.label});
      region.append(element('h2',group.label),
        element('p','我的：'+group.keys.map(key => local[key]).join(' – ')),
        element('p','服务器：'+group.keys.map(key => remote[key]).join(' – ')));
      for (const [label, source] of [['使用我的',local],['使用服务器',remote]]) {
        const button = element('button',label,{'aria-pressed':'false'});
        button.onclick = () => {
          group.selection = source;
          for (const item of region.querySelectorAll('button')) item.setAttribute('aria-pressed',String(item === button));
        };
        region.append(button);
      }
      conflicts.append(region);
    }
    const confirm = element('button','确认解决');
    confirm.onclick = () => execute(async () => {
      if (groups.some(group => !group.selection)) return;
      const resolved = {...merged};
      for (const group of groups) for (const key of group.keys) resolved[key] = group.selection[key];
      const result = await put(resolved,remote.revision);
      if (result.ok) saved(result.report);
      else showResolution(local,result.report,true);
    });
    conflicts.append(confirm);
  }
  async function execute(action) {
    if (busy) return;
    busy = true;
    updateControls();
    try { await action(); }
    catch (error) { $('status').textContent = error.message; }
    finally { busy = false; updateControls(); }
  }
  $('save').onclick=()=>execute(async () => {
    const local = draft();
    let result = await put(local,base.revision);
    while (!result.ok) {
      const {merged,groups} = merge(base,local,result.report);
      if (groups.length) return showResolution(local,result.report);
      result = await put(merged,result.report.revision);
    }
    saved(result.report);
  });
  function render(){
    const order=swapped?['经济','人口','治安']:['人口','经济','治安'];
    const visible=months.filter(m=>m>=start&&m<=end);
    $('panels').replaceChildren();
    for(const title of order){
      const [key,unit]=fields[title];
      const panel=element('section',null,{class:'panel',role:'region','aria-label':title});
      panel.append(element('h2',title),element('p','单位：'+unit));
      const legend=element('div',null,{class:'legend'});
      [left,right].forEach((n,i)=>{const item=element('span',null);const swatch=element('span','',{class:'swatch'});swatch.style.backgroundColor=i?'#4f74b8':'#228b22';item.append(swatch,document.createTextNode(name(n)));legend.append(item);});
      panel.append(legend);
      const value=(n,m)=>n.series.find(row=>row.month===m)?.[key]??null;
      const max=Math.max(0,...visible.flatMap(m=>[value(left,m),value(right,m)]).filter(v=>v!==null));
      const chart=element('div',null,{'aria-label':title+'横条图'});
      if(max===0)chart.append(element('p','无正值'));
      for(const m of visible){
        chart.append(element('div',m,{class:'month'}));
        [left,right].forEach((n,i)=>{
          const v=value(n,m);const row=element('div',null,{class:'bar-row'});row.append(element('span',n.id+': '+(v===null?'—':v)));
          const track=element('div',null,{class:'track'});
          if(v>0){const bar=element('div','',{class:'bar',role:'img','aria-label':`${m} ${n.id} ${v}`});bar.style.width=(100*v/max)+'%';bar.style.backgroundColor=i?'#4f74b8':'#228b22';track.append(bar);}
          row.append(track);chart.append(row);
        });
      }
      panel.append(chart);
      const table=element('table',null,{'aria-label':title+'对比数据'});table.append(element('caption',title+'对比数据'));
      const head=element('thead',null),hr=element('tr',null);['月份',name(left),name(right)].forEach(x=>hr.append(element('th',x,{scope:'col'})));head.append(hr);table.append(head);
      const body=element('tbody',null);for(const m of visible){const tr=element('tr',null);[m,value(left,m),value(right,m)].forEach(v=>tr.append(element('td',v===null?'—':String(v))));body.append(tr);}table.append(body);panel.append(table);$('panels').append(panel);
    }
    $('start').value = start;
    $('end').value = end;
    $('version').textContent = base.revision;
    $('status').textContent = changed() ? '报告未保存' : '报告已保存';
  }
  render();
})();
