'use strict';
(async()=>{
const {policies}=await (await fetch('/data')).json();
const el=(tag,text,attrs={})=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);return e;};
const lower=s=>s.replace(/[A-Z]/g,c=>c.toLowerCase()),cmp=(a,b)=>a<b?-1:a>b?1:0;
let selected=null,tab='Overview',filters={search:'',type:'All',from:'',to:'',min:0,sort:'Newest'};
const controls={};const host=document.querySelector('#filters'),list=document.querySelector('[aria-label=Policies]'),panel=document.querySelector('[role=tabpanel]'),alert=document.querySelector('[role=alert]');
for(const[key,label,type,options]of [['search','Search policies','text'],['type','Policy type','select',['All','Environment','Finance','Safety']],['from','Published from','date'],['to','Published to','date'],['min','Minimum relevance','number'],['sort','Sort by','select',['Newest','Title','Relevance']]]){
 const input=el(type==='select'?'select':'input',undefined,{'aria-label':label});if(type==='select')for(const o of options)input.append(el('option',o));else input.type=type;
 if(type==='number'){input.min=0;input.max=100;}input.value=filters[key];controls[key]=input;const wrap=el('label',label);wrap.append(input);host.append(wrap);
 input.addEventListener('input',()=>{const old={...filters};filters[key]=key==='min'?Number(input.value):input.value;
 if(filters.from&&filters.to&&filters.from>filters.to){filters=old;controls.from.value=old.from;controls.to.value=old.to;alert.textContent='Invalid date range';return;}
 if(key==='from'||key==='to')alert.textContent='';render();});
}
const tabs=document.querySelector('[role=tablist]');for(const title of ['Overview','Related data','Visualizations']){const b=el('button',title,{role:'tab'});b.onclick=()=>{tab=title;render();};tabs.append(b);}
const rate=(c,a)=>a>0?(Math.floor(c*1000/a+0.5)/10).toFixed(1)+'%':'—';
function render(){
 const q=lower(filters.search.trim());const matched=policies.filter(p=>(!q||lower(p.title).includes(q)||lower(p.summary).includes(q))&&(filters.type==='All'||p.type===filters.type)&&(!filters.from||p.published>=filters.from)&&(!filters.to||p.published<=filters.to)&&p.relevance>=filters.min).sort((a,b)=>(filters.sort==='Newest'?cmp(b.published,a.published):filters.sort==='Title'?cmp(lower(a.title),lower(b.title)):b.relevance-a.relevance)||cmp(a.id,b.id));
 if(!matched.some(p=>p.id===selected))selected=matched[0]?.id??null;
 list.replaceChildren(el('h2',`${matched.length} policies`));if(!matched.length)list.append(el('p','No policies'));
 for(const p of matched){const row=el('div'),b=el('button',`Open ${p.id}`,{'aria-label':`Open ${p.id}`});if(selected===p.id)b.setAttribute('aria-current','true');b.onclick=()=>{selected=p.id;render();};row.append(b,el('span',`${p.title} · ${p.type} · ${p.published} · ${p.relevance}`));list.append(row);}
 for(const b of tabs.children)b.setAttribute('aria-selected',String(b.textContent===tab));panel.setAttribute('aria-label',tab);panel.replaceChildren();
 const p=matched.find(p=>p.id===selected);if(!p){panel.append(el('p','No policy selected'));return;}
 panel.append(el('h2',`${p.id} — ${p.title}`));
 if(tab==='Overview'){panel.append(el('p',`${p.type} · ${p.published} · ${p.relevance}`),el('p',p.summary),el('pre',p.body));return;}
 const rows=[...p.observations].sort((a,b)=>cmp(a.month,b.month));const t=el('table',undefined,{'aria-label':'Policy data'}),head=el('tr');for(const x of ['Month','Assessed','Compliant','Rate'])head.append(el('th',x));t.append(head);
 for(const x of rows){const row=el('tr');for(const v of [x.month,x.assessed??'—',x.compliant??'—',rate(x.compliant,x.assessed)])row.append(el('td',String(v)));t.append(row);}panel.append(t);if(!rows.length)panel.append(el('p','No observations'));
 const A=rows.reduce((s,x)=>s+(x.assessed??0),0),C=rows.reduce((s,x)=>s+(x.compliant??0),0);
 const totalRate=rate(C,A);
 panel.append(el('section',`Assessed: ${A} · Compliant: ${C} · Rate: ${totalRate}`,{role:'region','aria-label':'Totals'}));
 if(tab!=='Visualizations')return;
 const chart=el('section',undefined,{role:'region','aria-label':'Policy chart'});chart.append(el('h3','Assessed / Compliant'));
 const max=Math.max(0,...rows.flatMap(x=>[x.assessed??0,x.compliant??0]));if(max===0)chart.append(el('p','No positive values'));
 for(const x of rows)for(const[field,label]of [['assessed','Assessed'],['compliant','Compliant']])if(x[field]>0){const line=el('div',undefined,{class:'line'}),track=el('div',undefined,{class:'track'}),bar=el('div',undefined,{class:'bar',role:'img','aria-label':`${x.month} ${label} ${x[field]}`});bar.style.width=`${100*x[field]/max}%`;track.append(bar);line.append(el('span',`${x.month} ${label}: ${x[field]}`),track);chart.append(line);}panel.append(chart);
}
render();
})();
