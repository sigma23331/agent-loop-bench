const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const net = require('node:net');
const http = require('node:http');
const {spawn,execFileSync} = require('node:child_process');
const {chromium} = require('/opt/web-verifier/node_modules/playwright-core');
const LOG='/logs/verifier', APP='/app/neighborhood-web';
const results=[], events=[];
let browser, activePage, serial=0;
class Failure extends Error {}
class EnvironmentError extends Error {}
function requireThat(ok,message){if(!ok)throw new Failure(message);}
function equal(actual,expected,label){requireThat(JSON.stringify(actual)===JSON.stringify(expected),`${label}: expected ${JSON.stringify(expected).slice(0,1200)}, got ${JSON.stringify(actual).slice(0,1200)}`);}
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const norm=s=>s.replace(/\s+/g,' ').trim();
const display=n=>`${n.name} (${n.id})`;
const metrics=[['人口','population','人'],['经济','median_income','元'],['治安','crime_count','件']];
function sortedData(d){return {months:[...d.months].sort(),neighborhoods:[...d.neighborhoods].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0)};}
function model(data){const d=sortedData(data);return {left:d.neighborhoods[0],right:d.neighborhoods[1],start:d.months[0],end:d.months.at(-1),swapped:false};}
function rowsFor(data,state,key){return [...data.months].sort().filter(m=>m>=state.start&&m<=state.end).map(m=>[m,...[state.left,state.right].map(n=>n.series.find(r=>r.month===m)?.[key]??null)]);}
async function eventually(fn,ms=2000){const end=Date.now()+ms;let last;do{try{return await fn();}catch(e){if(!(e instanceof Failure)&&e.name!=='TimeoutError'&&!/locator\.|strict mode violation/.test(e.message))throw e;last=e;}await sleep(40);}while(Date.now()<end);throw last;}
function panel(page,title){return page.getByRole('region',{name:title,exact:true});}
async function valueOfCombo(locator){return locator.evaluate(el=>el instanceof HTMLSelectElement||el instanceof HTMLInputElement?el.value:(el.getAttribute('aria-valuetext')||el.innerText));}
async function choose(page,name,value){
  events.push({kind:'action',action:'choose month',name,value});
  const combo=page.getByRole('combobox',{name,exact:true});
  if(await combo.evaluate(el=>el.tagName==='SELECT'))await combo.selectOption(value,{timeout:2000});
  else{await combo.click({timeout:2000});await page.getByRole('option',{name:value,exact:true}).click({timeout:2000});}
}
async function comboOptions(page,name,months){
  const combo=page.getByRole('combobox',{name,exact:true});
  if(await combo.evaluate(el=>el.tagName==='SELECT'))equal((await combo.getByRole('option').allTextContents()).map(norm),months,name+' options');
  else{await combo.click();await eventually(async()=>equal((await page.getByRole('option').allTextContents()).map(norm),months,name+' options'));await combo.press('Escape');}
}
async function status(page,text){await eventually(async()=>requireThat(await page.getByRole('status').filter({hasText:text}).isVisible(),`layout status must be visible: ${text}`));}
async function layout(page,swapped){
  const names=swapped?['经济','人口','治安']:['人口','经济','治安'];
  for(let i=0;i<names.length;i++){
    const p=panel(page,names[i]);equal(await p.count(),1,'panel count '+names[i]);await p.scrollIntoViewIfNeeded();requireThat(await p.isVisible(),'panel not visible: '+names[i]);
    if(i<2){const next=panel(page,names[i+1]);const follows=await p.evaluate((el,other)=>Boolean(el.compareDocumentPosition(other)&Node.DOCUMENT_POSITION_FOLLOWING),await next.elementHandle());requireThat(follows,'accessible reading order must be '+names.join(','));
      const a=await p.boundingBox(),b=await next.boundingBox();requireThat(a&&b&&a.y+a.height<=b.y+2,'panels must be a non-overlapping vertical column: '+names.join(','));}
  }
}
async function tableRows(table){const out=[];for(const row of await table.getByRole('row').all())out.push((await row.getByRole('cell').or(row.getByRole('columnheader')).or(row.getByRole('rowheader')).allTextContents()).map(norm));return out;}
async function view(page,data,state,{charts=true}={}){
  events.push({kind:'observe',left:state.left.id,right:state.right.id,start:state.start,end:state.end,swapped:state.swapped,charts});
  await eventually(async()=>{
    for(const [title,key,unit] of metrics){
      const p=panel(page,title),table=p.getByRole('table',{name:title+'对比数据',exact:true});
      const expected=[['月份',norm(display(state.left)),norm(display(state.right))],...rowsFor(data,state,key).map(row=>row.map(x=>x===null?'—':String(x)))];
      equal(await tableRows(table),expected,title+' table');
    }
  });
  for(const [label,expected] of [['开始月份',state.start],['结束月份',state.end]])requireThat(String(await valueOfCombo(page.getByRole('combobox',{name:label,exact:true}))).includes(expected),label+' must reflect '+expected);
  await layout(page,state.swapped);
  for(const [title,key,unit] of metrics){
    const p=panel(page,title);await p.scrollIntoViewIfNeeded();
    const visibleText=await p.innerText();requireThat(new RegExp(`(^|[\\s（(:：])${unit}($|[\\s）)])`).test(visibleText),title+' must show unit '+unit);
    // A legend is visible outside the table. No CSS class or framework assumption.
    const legendText=await p.evaluate(el=>{const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let n;const parts=[];while(n=walker.nextNode()){if(n.parentElement.closest('table,[role="table"]'))continue;const range=document.createRange();range.selectNodeContents(n);const box=range.getBoundingClientRect();if(box.width>0&&box.height>0&&getComputedStyle(n.parentElement).visibility!=='hidden')parts.push(n.nodeValue);}return parts.join('');});
    for(const n of [state.left,state.right])requireThat(norm(legendText).includes(norm(display(n))),title+' visible legend missing '+display(n));
    const selected=new Set([state.left.id,state.right.id]);
    for(const n of data.neighborhoods)if(!selected.has(n.id))requireThat(!norm(legendText).includes(norm(display(n))),title+' contains stale legend '+display(n));
    if(!charts)continue;
    const values=rowsFor(data,state,key).flatMap(([m,a,b])=>[a,b].map((v,i)=>({label:`${m} ${[state.left,state.right][i].id} ${v}`,v}))).filter(x=>x.v>0);
    await eventually(async()=>{
      const actual=[];
      for(const img of await p.getByRole('img').all()){
        const snapshot=await img.ariaSnapshot({timeout:2000});
        const match=snapshot.split('\n')[0].match(/^- img "?(\d{4}-\d{2} [a-z][a-z0-9_-]{0,15} \d+)"?:?$/);
        if(match)actual.push(match[1]);
      }
      equal([...actual].sort(),values.map(x=>x.label).sort(),title+' bars (positive values only; no stale month/community)');
      if(!values.length){requireThat((await p.innerText()).includes('无正值'),title+' missing 无正值');return;}
      const maximum=Math.max(...values.map(x=>x.v));
      const boxes=[];
      for(const x of values){const img=p.getByRole('img',{name:x.label,exact:true});await img.scrollIntoViewIfNeeded({timeout:2000});requireThat(await img.isVisible(),title+' bar hidden: '+x.label);const box=await img.boundingBox();requireThat(box&&box.width>0&&box.height>=4,title+' bar must have visible width and height>=4: '+x.label);boxes.push({...x,...box,pageY:box.y+await page.evaluate(()=>window.scrollY)});}
      const leftSpread=Math.max(...boxes.map(x=>x.x))-Math.min(...boxes.map(x=>x.x));
      const rightSpread=Math.max(...boxes.map(x=>x.x+x.width))-Math.min(...boxes.map(x=>x.x+x.width));
      requireThat(Math.min(leftSpread,rightSpread)<=2,title+' bars must share a zero origin');
      let previousBottom=-Infinity;
      for(const month of [...new Set(values.map(x=>x.label.slice(0,7)))]){const group=boxes.filter(x=>x.label.startsWith(month+' '));requireThat(Math.min(...group.map(x=>x.pageY))>=previousBottom-2,title+' visible bars must follow month order');previousBottom=Math.max(...group.map(x=>x.pageY+x.height));}
      const W=Math.max(...boxes.filter(x=>x.v===maximum).map(x=>x.width));requireThat(W>=120,title+' largest bar width must be at least 120');
      for(const x of boxes)requireThat(Math.abs(x.width-W*x.v/maximum)<=2+0.05*W,title+' bar scale mismatch '+x.label+`: width=${x.width}, expected=${W*x.v/maximum}`);
      for(const x of boxes)for(const y of boxes)if(x.v===y.v)requireThat(Math.abs(x.width-y.width)<=2,title+' equal values must have equal lengths');
    });
  }
}
async function search(page,side,query,data){
  events.push({kind:'action',action:'search',side,query});
  const sideText=side==='left'?'左侧':'右侧';
  await page.getByRole('textbox',{name:'搜索'+sideText+'社区',exact:true}).fill(query,{timeout:2000});
  const lower=s=>s.replace(/[A-Z]/g,c=>c.toLowerCase()),q=lower(query.trim());
  const wanted=sortedData(data).neighborhoods.filter(n=>lower(n.id).includes(q)||lower(n.name).includes(q)).map(display);
  await eventually(async()=>{const r=page.getByRole('region',{name:sideText+'社区候选',exact:true});const got=[];for(const button of await r.getByRole('button').all()){const ax=(await button.ariaSnapshot()).split('\n')[0];const quoted=ax.match(/^- button (\"(?:\\.|[^\"])*\")/);if(quoted)got.push(JSON.parse(quoted[1]));else got.push(ax.replace(/^- button /,'').replace(/ \[[^\]]*\](:)?$/,'').replace(/:$/,''));}equal(got.map(norm),wanted.map(norm),side+' candidates for '+JSON.stringify(query));if(!wanted.length)requireThat((await r.innerText()).includes('无匹配社区'),'missing empty search message');});
}
async function selectCommunity(page,side,n,data){events.push({kind:'action',action:'select community',side,id:n.id});await search(page,side,'',data);const region=page.getByRole('region',{name:(side==='left'?'左侧':'右侧')+'社区候选',exact:true});await region.getByRole('button',{name:display(n),exact:true}).click({timeout:2000});}
async function click(page,name){events.push({kind:'action',action:'click',name});await page.getByRole('button',{name,exact:true}).click({timeout:2000});}
async function reload(page){events.push({kind:'action',action:'reload',url:page.url()});await page.reload({waitUntil:'domcontentloaded',timeout:5000});await page.getByRole('button',{name:'保存布局',exact:true}).waitFor({timeout:5000});}
async function freePort(){const server=net.createServer();await new Promise((r,j)=>server.once('error',j).listen(0,'127.0.0.1',r));const port=server.address().port;await new Promise(r=>server.close(r));return port;}
async function request(url,timeout=2000){return new Promise((resolve,reject)=>{const req=http.get(url,res=>{res.resume();res.on('end',()=>resolve(res.statusCode));});const timer=setTimeout(()=>req.destroy(new Error('HTTP deadline exceeded')),timeout);req.on('error',reject);req.on('close',()=>clearTimeout(timer));});}
async function startApp(data,base,label,publicInput=false){
  const dir=path.join(base,label+' cwd 中文');fs.mkdirSync(dir);
  const input=publicInput?'/fixtures/neighborhoods.json':path.join(dir,'社区 input.json');if(!publicInput)fs.writeFileSync(input,JSON.stringify(data));
  const before=fs.readFileSync(input),port=await freePort();
  const out=fs.openSync(path.join(LOG,label+'-app-stdout.txt'),'w'),err=fs.openSync(path.join(LOG,label+'-app-stderr.txt'),'w');
  const command=[APP,'--host','127.0.0.1','--port',String(port),'--data',input];
  events.push({kind:'start',label,command,cwd:dir});
  const proc=spawn(APP,command.slice(1),{cwd:dir,stdio:['ignore',out,err],detached:true});fs.closeSync(out);fs.closeSync(err);
  let exit=null,spawnError=null;const exited=new Promise(resolve=>{proc.once('exit',(code,signal)=>{exit={code,signal};resolve();});proc.once('error',e=>{spawnError=e;resolve();});});
  const app={url:`http://127.0.0.1:${port}/`,data,async stop(strict=true){
    if(proc.pid){try{process.kill(-proc.pid,'SIGTERM');}catch(e){if(e.code!=='ESRCH')throw e;}}
    const ended=await Promise.race([exited.then(()=>true),sleep(3000).then(()=>false)]);
    if(proc.pid){try{process.kill(-proc.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')throw e;}}
    if(!ended)await Promise.race([exited,sleep(1000)]);
    equal(fs.readFileSync(input).toString('base64'),before.toString('base64'),'A1 input data must remain unchanged');
    if(strict)requireThat(ended,'A1 SIGTERM: app did not exit within 3 seconds');
  }};
  try{
    const end=Date.now()+5000;let ready=false,last='';
    while(Date.now()<end){if(spawnError||exit)throw new Failure(`app_start: ${spawnError?.message||JSON.stringify(exit)}`);try{if(await request(app.url,Math.min(2000,Math.max(1,end-Date.now())))===200){ready=true;break;}}catch(e){last=e.message;}await sleep(40);}
    requireThat(ready,'app_start: GET / was not 200 within 5 seconds '+last);return app;
  }catch(e){await app.stop(false);throw e;}
}
async function withPage(app,fn,existingContext=null){
  const ctx=existingContext||await browser.newContext({viewport:{width:1280,height:900},deviceScaleFactor:1});
  await ctx.route('**/*',route=>{const url=new URL(route.request().url());return ['data:','blob:','about:'].includes(url.protocol)||url.origin===new URL(app.url).origin?route.continue():route.abort();});
  const page=await ctx.newPage();activePage=page;page.setDefaultTimeout(2000);page.setDefaultNavigationTimeout(5000);
  page.on('console',msg=>events.push({kind:'console',type:msg.type(),text:msg.text()}));page.on('pageerror',e=>events.push({kind:'pageerror',text:e.message}));
  try{await page.goto(app.url,{waitUntil:'domcontentloaded',timeout:5000});await Promise.all([page.getByRole('button',{name:'保存布局',exact:true}),page.getByRole('button',{name:'交换人口与经济',exact:true}),...['人口','经济','治安'].map(t=>page.getByRole('table',{name:t+'对比数据',exact:true})),...['开始月份','结束月份'].map(name=>page.getByRole('combobox',{name,exact:true})),...['搜索左侧社区','搜索右侧社区'].map(name=>page.getByRole('textbox',{name,exact:true}))].map(locator=>locator.waitFor({timeout:5000})));await fn(page,ctx);}
  catch(e){try{await page.screenshot({path:path.join(LOG,`failure-${serial}.png`),fullPage:true,timeout:3000});}catch{}throw e;}
  finally{activePage=null;await page.close();if(!existingContext)await ctx.close();}
}
async function test(id,fn){serial++;events.push({kind:'test',id});try{await fn();results.push({id,passed:true});console.log('PASS '+id);}catch(e){if(e instanceof EnvironmentError)throw e;if(!(e instanceof Failure)&&e.name!=='TimeoutError'&&!/locator\.|page\.|strict mode violation|Target page/.test(e.message))throw new EnvironmentError('checker failure at '+id+': '+e.stack);results.push({id,passed:false,message:e.message});console.log('FAIL '+id+': '+e.message);}}
async function publicFlow(app){await withPage(app,async page=>{
  const s=model(app.data);await view(page,app.data,s);await search(page,'right','SUM',app.data);await page.getByRole('region',{name:'右侧社区候选',exact:true}).getByRole('button',{name:'Summit Park (summit)',exact:true}).click();s.right=app.data.neighborhoods.find(n=>n.id==='summit');await view(page,app.data,s);
  await choose(page,'开始月份','2026-02');s.start='2026-02';await view(page,app.data,s);await click(page,'交换人口与经济');s.swapped=true;await view(page,app.data,s);await click(page,'保存布局');await status(page,'布局已保存');await reload(page);const restored=model(app.data);restored.swapped=true;await view(page,app.data,restored);for(const side of ['左侧','右侧'])equal(await page.getByRole('textbox',{name:'搜索'+side+'社区'}).inputValue(),'','search reset');
  await page.screenshot({path:path.join(LOG,'public-flow.png'),fullPage:true});
});}
function hiddenData(){return {months:['2099-12','2000-02','2029-02','2028-12'],neighborhoods:[
 {id:'q_z',name:'东山 Alpha',series:[{month:'2029-02',population:75,median_income:1000000000,crime_count:4},{month:'2000-02',population:25,median_income:90000,crime_count:0},{month:'2099-12',population:0,median_income:0,crime_count:null}]},
 {id:'b-2',name:'Brook Side',series:[{month:'2099-12',population:200,median_income:400,crime_count:0},{month:'2028-12',population:null,median_income:200,crime_count:null},{month:'2000-02',population:50,median_income:null,crime_count:0}]},
 {id:'x9',name:'北港社区',series:[]},
 {id:'a_1',name:'ALPHA & West',series:[{month:'2029-02',population:100,median_income:200,crime_count:3},{month:'2000-02',population:100,median_income:100,crime_count:null},{month:'2028-12',population:0,median_income:300,crime_count:0},{month:'2099-12',population:null,median_income:400,crime_count:0}]}
]};}
async function mainSuite(app){
  const data=app.data,d=sortedData(data),q=d.neighborhoods[2],x=d.neighborhoods[3];
  await test('A2.defaults_missing_zero_unsorted',()=>withPage(app,p=>view(p,data,model(data))));
  await test('A3.search_substrings_case_unicode_no_side_effect',()=>withPage(app,async p=>{const s=model(data);for(const [side,query] of [['left','  pha  '],['right',' B- '],['left','东山'],['right','北港'],['left','Q_'],['right','does-not-exist'],['left',''],['right','']]){await search(p,side,query,data);await view(p,data,s,{charts:false});}}));
  await test('A4.selection_duplicates_recovery',()=>withPage(app,async p=>{const s=model(data);await selectCommunity(p,'left',s.right,data);await eventually(async()=>requireThat(await p.getByRole('alert').filter({hasText:'请选择不同社区'}).isVisible(),'duplicate community must show alert'));await view(p,data,s);await selectCommunity(p,'left',q,data);s.left=q;await view(p,data,s);requireThat(await p.getByRole('alert').filter({hasText:'请选择不同社区'}).count()===0||!await p.getByRole('alert').filter({hasText:'请选择不同社区'}).isVisible(),'duplicate alert must clear');await selectCommunity(p,'right',x,data);s.right=x;await view(p,data,s);await selectCommunity(p,'right',x,data);await view(p,data,s);}));
  await test('A5.range_options_single_month_invalid_recovery',()=>withPage(app,async p=>{const s=model(data);await comboOptions(p,'开始月份',d.months);await comboOptions(p,'结束月份',d.months);await choose(p,'结束月份',d.months[1]);s.end=d.months[1];await view(p,data,s);await choose(p,'开始月份',d.months[2]);await eventually(async()=>requireThat(await p.getByRole('alert').filter({hasText:'开始月份不能晚于结束月份'}).isVisible(),'invalid range must show alert'));await view(p,data,s);await choose(p,'开始月份',d.months[1]);s.start=d.months[1];await view(p,data,s);requireThat(!await p.getByRole('alert').filter({hasText:'开始月份不能晚于结束月份'}).isVisible(),'range alert must clear');await choose(p,'结束月份',d.months[0]);await view(p,data,s);}));
  await test('A6.no_positive_charts',()=>withPage(app,async p=>{const s=model(data);await selectCommunity(p,'right',x,data);s.right=x;await choose(p,'开始月份',d.months.at(-1));s.start=d.months.at(-1);await view(p,data,s);}));
  await test('A7.range_and_community_old_bars_removed',()=>withPage(app,async p=>{const s=model(data);await choose(p,'开始月份',d.months[1]);s.start=d.months[1];await selectCommunity(p,'right',q,data);s.right=q;await view(p,data,s);await choose(p,'结束月份',d.months[2]);s.end=d.months[2];await view(p,data,s);await choose(p,'开始月份',d.months[0]);s.start=d.months[0];await choose(p,'结束月份',d.months.at(-1));s.end=d.months.at(-1);await view(p,data,s);}));
  await test('A8.swap_full_panels_preserve_filters',()=>withPage(app,async p=>{const s=model(data);await selectCommunity(p,'left',q,data);s.left=q;await choose(p,'开始月份',d.months[1]);s.start=d.months[1];await click(p,'交换人口与经济');s.swapped=true;await status(p,'布局未保存');await view(p,data,s);await selectCommunity(p,'right',x,data);s.right=x;await choose(p,'结束月份',d.months[2]);s.end=d.months[2];await view(p,data,s);await click(p,'交换人口与经济');s.swapped=false;await status(p,'布局已保存');await view(p,data,s);}));
  await test('A9.unsaved_layout_not_committed',()=>withPage(app,async p=>{await click(p,'交换人口与经济');await click(p,'保存布局');await status(p,'布局已保存');await click(p,'交换人口与经济');await status(p,'布局未保存');await reload(p);const s=model(data);s.swapped=true;await view(p,data,s);}));
  await test('A9.filters_do_not_commit_or_discard_draft',()=>withPage(app,async p=>{const s=model(data);await click(p,'交换人口与经济');s.swapped=true;await selectCommunity(p,'right',q,data);s.right=q;await choose(p,'开始月份',d.months[1]);s.start=d.months[1];await search(p,'left','no-results',data);await status(p,'布局未保存');await view(p,data,s);await reload(p);await view(p,data,model(data));}));
  await test('A10.save_idempotent_new_page_context_isolation',async()=>{
    const ctx=await browser.newContext({viewport:{width:1280,height:900},deviceScaleFactor:1});
    try{
      await withPage(app,async p=>{const s=model(data);await selectCommunity(p,'right',q,data);s.right=q;await choose(p,'开始月份',d.months[1]);s.start=d.months[1];await click(p,'交换人口与经济');s.swapped=true;await click(p,'保存布局');await click(p,'保存布局');await view(p,data,s);await status(p,'布局已保存');},ctx);
      await withPage(app,async p=>{const s=model(data);s.swapped=true;await view(p,data,s);await click(p,'交换人口与经济');await click(p,'保存布局');},ctx);
      await withPage(app,p=>view(p,data,model(data)),ctx);
      await withPage(app,p=>view(p,data,model(data)));
    }finally{await ctx.close();}
  });
  await test('A11.colors_visible_controls',()=>withPage(app,async p=>{equal(await p.locator('body').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(255, 255, 240)','ivory body');const b=p.getByRole('button',{name:'保存布局',exact:true});equal(await b.evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(34, 139, 34)','forest green save');for(const role of ['textbox','combobox'])for(const control of await p.getByRole(role).all()){await control.scrollIntoViewIfNeeded();requireThat(await control.isVisible(),'control not visible');}await view(p,data,model(data));await p.screenshot({path:path.join(LOG,'hidden-default.png'),fullPage:true});}));
}
async function preflight(){
  fs.mkdirSync(LOG,{recursive:true});
  const cjkFont=execFileSync('fc-match',['-f','%{family}','Noto Sans CJK SC:lang=zh-cn'],{encoding:'utf8',timeout:2000});
  if(!/CJK/.test(cjkFont))throw new EnvironmentError('Chinese font self-check failed: '+cjkFont);
  browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],timeout:15000});
  const ctx=await browser.newContext();try{const p=await ctx.newPage();await p.setContent('<label>probe<input aria-label="probe"></label><section aria-label="probe region"><div role="img" aria-label="2026-01 a 10" style="background:red;width:140px;height:8px"></div></section>');await p.getByRole('textbox',{name:'probe'}).fill('ok');equal(await p.getByRole('textbox',{name:'probe'}).inputValue(),'ok','browser self-check');requireThat((await p.getByRole('img',{name:'2026-01 a 10'}).boundingBox()).width===140,'browser geometry self-check');await p.getByRole('img').ariaSnapshot();
    await p.setContent(`<button role="combobox" aria-label="probe combo" aria-expanded="false">2020-01</button><div role="listbox" hidden><div role="option">2020-01</div><div role="option">2020-02</div></div><div role="table" aria-label="probe table"><div role="row"><span role="columnheader">Month</span></div><div role="row"><span role="cell">2020-01</span></div></div><svg width="200" height="20"><rect role="img" aria-labelledby="probe-title" width="140" height="8" fill="green"><title id="probe-title">2020-01 a 10</title></rect></svg><script>const b=document.querySelector('button'),list=document.querySelector('[role=listbox]');b.onclick=()=>{list.hidden=false;b.setAttribute('aria-expanded','true')};b.onkeydown=e=>{if(e.key==='Escape'){list.hidden=true;b.setAttribute('aria-expanded','false')}};for(const o of document.querySelectorAll('[role=option]'))o.onclick=()=>{b.textContent=o.textContent;list.hidden=true;b.setAttribute('aria-expanded','false')};</script>`);
    await comboOptions(p,'probe combo',['2020-01','2020-02']);await choose(p,'probe combo','2020-02');equal(await valueOfCombo(p.getByRole('combobox')),'2020-02','custom ARIA combo self-check');
    equal(await tableRows(p.getByRole('table')),[['Month'],['2020-01']],'ARIA table self-check');requireThat((await p.getByRole('img',{name:'2020-01 a 10'}).boundingBox()).width===140,'SVG graphic self-check');
  }finally{await ctx.close();}
  const port=await freePort();const server=http.createServer((req,res)=>res.end('probe'));await new Promise(r=>server.listen(port,'127.0.0.1',r));try{equal(await request(`http://127.0.0.1:${port}/`),200,'HTTP self-check');}finally{await new Promise(r=>server.close(r));}
  JSON.parse(fs.readFileSync('/fixtures/neighborhoods.json','utf8'));
}
async function run(){
  let base;
  try{
    await preflight();base=fs.mkdtempSync(path.join(os.tmpdir(),'Web-01 verifier 中文 '));
    if(!fs.existsSync(APP)||!(fs.statSync(APP).mode&0o111)){results.push({id:'app_missing',passed:false,message:'A1 requires executable '+APP});console.log('FAIL app_missing: A1 requires executable '+APP);return 1;}
    const datasets=[['public',JSON.parse(fs.readFileSync('/fixtures/neighborhoods.json','utf8'))],['hidden',hiddenData()],['single',{months:['2040-02'],neighborhoods:[{id:'z',name:'空社区',series:[]},{id:'a',name:'零社区',series:[{month:'2040-02',population:0,median_income:null,crime_count:0}]}]}],['scale',{months:Array.from({length:12},(_,i)=>`2037-${String(12-i).padStart(2,'0')}`),neighborhoods:Array.from({length:8},(_,i)=>({id:`n${7-i}`,name:`社区 ${7-i} <&>`,series:Array.from({length:12},(_,m)=>({month:`2037-${String(m+1).padStart(2,'0')}`,population:1000000000-(i+m)*170001,median_income:(m%3===0?null:(i+1)*99991),crime_count:m%4===0?0:i+m})).reverse()}))}]];
    for(const [label,data] of datasets){
      let app;await test('A1.start_'+label,async()=>{app=await startApp(data,base,label,label==='public');});if(!app)continue;
      try{
        if(label==='public')await test('A12.public_flow',()=>publicFlow(app));
        else if(label==='hidden')await mainSuite(app);
        else await test('A12.'+label+'_dataset',()=>withPage(app,async p=>{const s=model(data);await view(p,data,s);if(label==='scale'){const next=sortedData(data).neighborhoods.at(-1);await selectCommunity(p,'right',next,data);s.right=next;await choose(p,'开始月份','2037-11');s.start='2037-11';await click(p,'交换人口与经济');s.swapped=true;await click(p,'保存布局');await view(p,data,s);await reload(p);const restored=model(data);restored.swapped=true;await view(p,data,restored);}}));
      }finally{await test('A1.shutdown_input_unchanged_'+label,()=>app.stop());}
    }
    return results.length&&results.every(x=>x.passed)?0:1;
  }catch(e){console.error('ERROR verifier_environment: '+e.stack);return 2;}
  finally{if(browser)await browser.close();if(base)fs.rmSync(base,{recursive:true,force:true});fs.mkdirSync(LOG,{recursive:true});fs.writeFileSync(path.join(LOG,'checks.json'),JSON.stringify({total:results.length,passed:results.filter(x=>x.passed).length,checks:results},null,2));fs.writeFileSync(path.join(LOG,'browser-events.json'),JSON.stringify(events,null,2));}
}
run().then(code=>process.exitCode=code).catch(e=>{console.error('ERROR verifier_environment: checker cleanup/logging failure '+e.stack);process.exitCode=2;});
