'use strict';
const fs=require('node:fs');const R=require('./runtime.cjs');const {equal,ok,until,table,names,select,fill,click,shot,png}=R;
const pub=R.fixture('/fixtures/policies.json');
const policy=(id,title,type,published,relevance,observations,summary='Inspection rules')=>({id,title,type,published,relevance,summary,body:'Body only: secret-body <literal> & details.\nSecond line.',observations});
const hidden={policies:[policy('z-last','alpha','Safety','2025-04-01',80,[{month:'2099-12',assessed:9,compliant:0},{month:'2000-01',assessed:1,compliant:1},{month:'2025-02',assessed:null,compliant:null}]),policy('a-tie','ALPHA','Finance','2025-04-01',80,[{month:'2024-12',assessed:16,compliant:1},{month:'2025-01',assessed:0,compliant:0},{month:'2025-03',assessed:null,compliant:null}]),policy('b-old','Beta <&>','Environment','2000-01-01',0,[],'Emissions report'),policy('c-zero','Zeta','Environment','2099-12-31',100,[{month:'2026-01',assessed:0,compliant:0},{month:'2026-02',assessed:null,compliant:null}])]};
const scale={policies:Array.from({length:30},(_,i)=>policy('p'+String(29-i).padStart(2,'0'),'Policy '+String(i).padStart(2,'0'),['Finance','Safety','Environment'][i%3],'2028-02-29',i%2?100:0,Array.from({length:12},(_,j)=>({month:'2037-'+String(12-j).padStart(2,'0'),assessed:1000000,compliant:(i+j)*13}))))};
const rate=(c,a)=>a>0?(Math.floor(c*1000/a+0.5)/10).toFixed(1)+'%':'—';
async function tab(p,t){await p.getByRole('tab',{name:t,exact:true}).click();await until(async()=>equal(await p.getByRole('tab',{name:t,exact:true}).getAttribute('aria-selected'),'true','active tab'));}
const panel=p=>p.getByRole('tabpanel').filter({visible:true});
const policiesRegion = p => p.getByRole('region', {name: 'Policies', exact: true});
async function order(p, ids) {
  const region = policiesRegion(p);
  await until(async () => {
    equal(await names(region.getByRole('button')), ids.map(id => 'Open ' + id), 'policy order');
    const count = ids.length ? `${ids.length} policies` : 'No policies';
    ok(await region.getByText(count, {exact: true}).first().isVisible(), 'policy count or empty message: ' + count);
  });
}
async function selected(p, item) {
  await until(async () => {
    const text = await panel(p).innerText();
    const region = policiesRegion(p);
    const marked = region.locator('[aria-current="true"]:visible');
    const current = region.getByRole('button').and(
      region.locator('[aria-current="true"]:visible, [aria-current="true"]:visible *'));
    equal(await marked.count(), item ? 1 : 0, 'current policy marker count');
    if (!item) {
      equal(await current.count(), 0, 'empty selection has no current policy');
      ok(text.includes('No policy selected'), 'empty detail');
      equal(await panel(p).getByRole('table').count(), 0, 'no stale table');
      equal(await panel(p).getByRole('img').count(), 0, 'no stale bars');
      return;
    }
    ok(text.includes(item.id) && text.includes(item.title), 'selected identity');
    equal(await current.count(), 1, 'one current policy button');
    equal(await current.and(region.getByRole('button', {name: 'Open ' + item.id, exact: true})).count(), 1, 'current selection');
  });
}
async function dataView(p,item,totals=true,chart=false){await selected(p,item);const rows=[...item.observations].sort((a,b)=>a.month<b.month?-1:1);await until(async()=>equal(await table(p,'Policy data'),[['Month','Assessed','Compliant','Rate'],...rows.map(x=>[x.month,String(x.assessed??'—'),String(x.compliant??'—'),rate(x.compliant,x.assessed)])],'policy data'));
 if(totals){const A=rows.reduce((s,x)=>s+(x.assessed??0),0),C=rows.reduce((s,x)=>s+(x.compliant??0),0),text=await p.getByRole('region',{name:'Totals',exact:true}).innerText();for(const x of [`Assessed: ${A}`,`Compliant: ${C}`,`Rate: ${rate(C,A)}`])ok(text.includes(x),'totals expected '+x+' actual '+text);}
 if(!rows.length)ok((await panel(p).innerText()).includes('No observations'),'no observations message');
 if(chart){const region=p.getByRole('region',{name:'Policy chart',exact:true}),bars=[];for(const x of rows)for(const[f,s]of [['assessed','Assessed'],['compliant','Compliant']])if(x[f]>0)bars.push({name:`${x.month} ${s} ${x[f]}`,value:x[f]});equal((await names(region.getByRole('img'))).sort(),bars.map(x=>x.name).sort(),'chart positive bars');if(!bars.length){ok((await region.innerText()).includes('No positive values'),'no-positive message');return;}
 const boxes=[];for(const b of bars){const el=region.getByRole('img',{name:b.name,exact:true});await el.scrollIntoViewIfNeeded();const box=await el.boundingBox();ok(box&&box.width>0&&box.height>=4,'visible actual bar '+b.name);boxes.push({...b,...box});}
 const max=Math.max(...boxes.map(b=>b.value)),W=Math.max(...boxes.filter(b=>b.value===max).map(b=>b.width));ok(W>=120,'largest bar >=120px');for(const b of boxes)ok(Math.abs(b.width-W*b.value/max)<=2+W*.05,'bar scale '+b.name);const left=boxes[0].x,right=left+boxes[0].width;ok(boxes.every(b=>Math.abs(b.x-left)<=2)||boxes.every(b=>Math.abs(b.x+b.width-right)<=2),'shared zero origin');
 // Independent screenshot evidence: an advertised positive bar must paint at its center.
 await region.scrollIntoViewIfNeeded();const b=region.getByRole('img',{name:bars[0].name,exact:true});await b.scrollIntoViewIfNeeded();const box=await b.boundingBox(),snap=png(await p.screenshot());const pixels=[.3,.5,.7].map(f=>snap.pixel(box.x+box.width*f,box.y+box.height/2));ok(pixels.some(c=>Math.max(...c)-Math.min(...c)>12||Math.max(...c)<220),'bar paints visible pixels');
 }}
R.execute('/app/policy-web',async({start,pageFor,test})=>{
 for(const [tag,input]of [['public',pub],['hidden',hidden],['scale',scale],['single',{policies:[policy('one','One policy','Finance','2020-02-29',50,[])]}]]){
  const app=await start(input,tag);if(!app)continue;let currentPage;const fresh=async()=>{const c=await pageFor(app.base);currentPage=c.page;await currentPage.getByRole('tab',{name:'Overview',exact:true}).waitFor({timeout:5000});return c;};
  try{
   if(tag==='public'){const {page:p,context}=await fresh();await test('W0-W4.public_examples',p,async()=>{await order(p,['bank','air','site']);await selected(p,input.policies[1]);await tab(p,'Related data');await dataView(p,input.policies[1]);await tab(p,'Visualizations');await dataView(p,input.policies[1],true,true);await fill(p,'Search policies',' INSPECTION ');await order(p,['air','site']);await dataView(p,input.policies[0],true,true);await fill(p,'Search policies','');await select(p,'Policy type','Environment');await fill(p,'Published from','2025-01-10');await fill(p,'Published to','2025-01-10');await fill(p,'Minimum relevance','80');await select(p,'Sort by','Title');await order(p,['air']);await tab(p,'Overview');ok((await panel(p).innerText()).includes(input.policies[0].body),'full body');await select(p,'Policy type','All');await fill(p,'Published from','');await fill(p,'Published to','');await fill(p,'Minimum relevance','0');await order(p,['air','bank','site']);await selected(p,input.policies[0]);await shot(p,'public-flow');});await context.close();}
   if(tag==='hidden'){
    const cases=[
     ['W1.sort_ties',async p=>{await order(p,['c-zero','a-tie','z-last','b-old']);await select(p,'Sort by','Title');await order(p,['a-tie','z-last','b-old','c-zero']);await select(p,'Sort by','Relevance');await order(p,['c-zero','a-tie','z-last','b-old']);}],
     ['W1.search_and_filters',async p=>{await fill(p,'Search policies',' InSpEcTiOn ');await order(p,['c-zero','a-tie','z-last']);await select(p,'Policy type','Safety');await fill(p,'Minimum relevance','80');await fill(p,'Published from','2025-04-01');await fill(p,'Published to','2025-04-01');await order(p,['z-last']);await fill(p,'Minimum relevance','81');await order(p,[]);await selected(p,null);await fill(p,'Minimum relevance','80');await order(p,['z-last']);await fill(p,'Search policies','secret-body');await order(p,[]);}],
     ['W1.invalid_date_atomic',async p=>{await fill(p,'Published from','2025-04-01');await fill(p,'Published to','2025-04-01');await order(p,['a-tie','z-last']);await fill(p,'Published from','2025-05-01');await until(async()=>{equal(await p.getByLabel('Published from',{exact:true}).inputValue(),'2025-04-01','rollback start');equal(await p.getByLabel('Published to',{exact:true}).inputValue(),'2025-04-01','rollback end');ok((await p.getByRole('alert').innerText()).includes('Invalid date range'),'date alert');});await order(p,['a-tie','z-last']);await fill(p,'Published to','2025-05-01');ok(!(await p.getByRole('alert').allTextContents()).join('').includes('Invalid date range'),'clear date error');}],
     ['W2.selection_tabs_empty',async p=>{await click(p,'Open z-last');await tab(p,'Visualizations');await select(p,'Sort by','Title');await selected(p,hidden.policies[0]);await select(p,'Policy type','Finance');await selected(p,hidden.policies[1]);equal(await p.getByRole('tab',{name:'Visualizations',exact:true}).getAttribute('aria-selected'),'true');await fill(p,'Search policies','no-match');await selected(p,null);await fill(p,'Search policies','');await selected(p,hidden.policies[1]);await tab(p,'Overview');const text=await panel(p).innerText();for(const x of [hidden.policies[1].summary,...hidden.policies[1].body.split('\n'),'Finance','2025-04-01','80'])ok(text.includes(x),'overview exact plaintext '+x);await p.reload();await order(p,['c-zero','a-tie','z-last','b-old']);await selected(p,hidden.policies[3]);}],
     ['W3.weighted_total',async p=>{await click(p,'Open z-last');await tab(p,'Related data');await dataView(p,hidden.policies[0]);}],
     ['W3.missing_zero_rounding_empty',async p=>{await click(p,'Open a-tie');await tab(p,'Related data');await dataView(p,hidden.policies[1]);await click(p,'Open b-old');await dataView(p,hidden.policies[2]);await click(p,'Open c-zero');await dataView(p,hidden.policies[3]);}],
     ['W4.chart_switch_scales',async p=>{await tab(p,'Visualizations');for(const item of hidden.policies){await click(p,'Open '+item.id);await dataView(p,item,false,true);}await shot(p,'hidden-charts');}],
     ['W4.colors_controls',async p=>{equal(await p.locator('body').evaluate(e=>getComputedStyle(e).backgroundColor),'rgb(230, 230, 250)');const colors=await p.getByRole('textbox',{name:'Search policies',exact:true}).evaluate(e=>[getComputedStyle(e).backgroundColor,e.parentElement?getComputedStyle(e.parentElement).backgroundColor:'']);ok(colors.includes('rgb(75, 0, 130)'),'visible search indigo');}]
    ];for(const[id,fn]of cases){const {page,context}=await fresh();await test(id,page,()=>fn(page));await context.close();}
   }
   if(tag==='scale'){const {page,context}=await fresh();await test('W1-W4.max_catalog_months_values',page,async()=>{await order(page,scale.policies.map(x=>x.id).sort());await tab(page,'Visualizations');await dataView(page,scale.policies[29],true,true);await select(page,'Sort by','Title');await order(page,scale.policies.map(x=>x.id));await click(page,'Open '+scale.policies[0].id);await dataView(page,scale.policies[0],true,true);});await context.close();}
   if(tag==='single'){const {page,context}=await fresh();await test('W2-W3.single_empty_dataset',page,async()=>{await order(page,['one']);await tab(page,'Visualizations');await dataView(page,input.policies[0],true,true);});await context.close();}
  }finally{await test('W0.shutdown_input.'+tag,currentPage,async()=>{ok(await app.stop(),'SIGTERM exits within 3s');app.unchanged();});}
 }
});
