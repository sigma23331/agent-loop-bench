(async () => {
  const data = await (await fetch('/data')).json();
  const $ = id => document.getElementById(id);
  const communities = [...data.neighborhoods].sort((a,b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const months = [...data.months].sort();
  const fields = {人口:['population','人'],经济:['median_income','元'],治安:['crime_count','件']};
  const name = n => `${n.name} (${n.id})`;
  const lower = s => s.replace(/[A-Z]/g,c => c.toLowerCase());
  let left = communities[0], right = communities[1], start = months[0], end = months.at(-1);
  let saved = localStorage.getItem('neighborhood-layout') === 'swapped';
  let swapped = saved;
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
        $('community-error').textContent='';render();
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
      start=nextStart;end=nextEnd;$('range-error').textContent='';render();
    };
  }
  function status(){$('status').textContent=swapped===saved?'布局已保存':'布局未保存';}
  $('swap').onclick=()=>{
    swapped=!swapped;
    render();
  };
  $('save').onclick=()=>{saved=swapped;localStorage.setItem('neighborhood-layout',swapped?'swapped':'default');status();};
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
    status();
  }
  render();
})();
