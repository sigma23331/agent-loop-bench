const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const net = require('node:net');
const http = require('node:http');
const {spawn,execFileSync} = require('node:child_process');
const {chromium} = require('/opt/web-verifier/node_modules/playwright-core');
const LOG=process.env.WEB_CHECK_LOG || '/tmp/web-public', APP='/app/neighborhood-web';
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
async function status(page,text){await eventually(async()=>requireThat(await page.getByRole('status').filter({hasText:text}).isVisible(),`save status must be visible: ${text}`));}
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
async function reload(page){events.push({kind:'action',action:'reload',url:page.url()});await page.reload({waitUntil:'domcontentloaded',timeout:5000});await page.getByRole('button',{name:'保存报告',exact:true}).waitFor({timeout:5000});}
async function freePort(){const server=net.createServer();await new Promise((r,j)=>server.once('error',j).listen(0,'127.0.0.1',r));const port=server.address().port;await new Promise(r=>server.close(r));return port;}
async function request(url,timeout=2000){return new Promise((resolve,reject)=>{const req=http.get(url,res=>{res.resume();res.on('end',()=>resolve(res.statusCode));});const timer=setTimeout(()=>req.destroy(new Error('HTTP deadline exceeded')),timeout);req.on('error',reject);req.on('close',()=>clearTimeout(timer));});}
async function startApp(data,base,label,state,publicInput=false){
  const dir=path.join(base,label+' cwd 中文');fs.mkdirSync(dir);
  const input=publicInput?'/fixtures/neighborhoods.json':path.join(dir,'社区 input.json');if(!publicInput)fs.writeFileSync(input,JSON.stringify(data));
  const before=fs.readFileSync(input),port=await freePort();
  const out=fs.openSync(path.join(LOG,label+'-app-stdout.txt'),'w'),err=fs.openSync(path.join(LOG,label+'-app-stderr.txt'),'w');
  const command=[APP,'--host','127.0.0.1','--port',String(port),'--data',input,'--state',state];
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
  try{await page.goto(app.url,{waitUntil:'domcontentloaded',timeout:5000});await Promise.all([page.getByRole('button',{name:'保存报告',exact:true}),page.getByRole('button',{name:'交换人口与经济',exact:true}),...['人口','经济','治安'].map(t=>page.getByRole('table',{name:t+'对比数据',exact:true})),...['开始月份','结束月份'].map(name=>page.getByRole('combobox',{name,exact:true})),...['搜索左侧社区','搜索右侧社区'].map(name=>page.getByRole('textbox',{name,exact:true}))].map(locator=>locator.waitFor({timeout:5000})));await fn(page,ctx);}
  catch(e){try{await page.screenshot({path:path.join(LOG,`failure-${serial}.png`),fullPage:true,timeout:3000});}catch{}throw e;}
  finally{activePage=null;await page.close();if(!existingContext)await ctx.close();}
}
async function test(id,fn){serial++;events.push({kind:'test',id});try{await fn();results.push({id,passed:true});console.log('PASS '+id);}catch(e){if(e instanceof EnvironmentError)throw e;if(!(e instanceof Failure)&&e.name!=='TimeoutError'&&!/locator\.|page\.|strict mode violation|Target page/.test(e.message))throw new EnvironmentError('checker failure at '+id+': '+e.stack);results.push({id,passed:false,message:e.message});console.log('FAIL '+id+': '+e.message);}}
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

const data = JSON.parse(fs.readFileSync('/fixtures/neighborhoods.json','utf8'));
const demo = {left:'cedar',right:'summit',start:'2026-02',end:'2026-03',swapped:true};
function fromReport(data, report) {
  return {...report,left:data.neighborhoods.find(n=>n.id===report.left),
    right:data.neighborhoods.find(n=>n.id===report.right)};
}
async function runSuite(body) {
  let base;
  try {
    await preflight();
    base=fs.mkdtempSync(path.join(os.tmpdir(),'Web-01 verifier 中文 '));
    if(!fs.existsSync(APP)||!(fs.statSync(APP).mode&0o111)){
      console.log('FAIL app_missing: requires executable '+APP);
      return 1;
    }
    await body(base);
    return results.length&&results.every(x=>x.passed)?0:1;
  }catch(e){console.error('ERROR verifier_environment: '+e.stack);return 2;}
  finally{
    if(browser) await browser.close();
    if(base) fs.rmSync(base,{recursive:true,force:true});
    fs.mkdirSync(LOG,{recursive:true});
    fs.writeFileSync(path.join(LOG,'checks.json'),JSON.stringify({total:results.length,passed:results.filter(x=>x.passed).length,checks:results},null,2));
    fs.writeFileSync(path.join(LOG,'browser-events.json'),JSON.stringify(events,null,2));
  }
}
const first = '2026-01', second = '2026-02', third = '2026-03', last = '2026-04';
const standard = {left:'cedar',right:'river',start:first,end:last,swapped:false};

async function api(app, body) {
  const options = body === undefined ? {} : {
    method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body),
  };
  let response, result;
  try {
    response = await fetch(app.url+'api/report',{...options,signal:AbortSignal.timeout(2000)});
    result = await response.json();
  } catch (error) { requireThat(false,'GET/PUT /api/report must respond with JSON: '+error.message); }
  return [response.status,result];
}
async function official(app, expected) {
  const [code,report] = await api(app);
  equal(code,200,'GET official report HTTP status');
  equal(Object.keys(report).sort(),Object.keys(expected).sort(),'official response fields');
  equal(Object.fromEntries(Object.keys(expected).map(k=>[k,report[k]])),expected,'official report');
}
async function snapshot(page, app, report, baseline = report.revision) {
  await view(page,app.data,fromReport(app.data,report));
  await eventually(async () => equal((await page.getByRole('status',{name:'报告版本',exact:true}).innerText()).trim(),
    String(baseline),'displayed baseline revision'));
}
async function save(page, version) {
  await click(page,'保存报告');
  await status(page,'报告已保存');
  await eventually(async () => equal((await page.getByRole('status',{name:'报告版本',exact:true}).innerText()).trim(),
    String(version),'save completion revision'));
}
async function region(page,name,pairs) {
  const box = page.getByRole('region',{name,exact:true});
  await box.waitFor();
  await eventually(async () => {
    const visible = await box.innerText();
    for (const value of pairs) requireThat(visible.includes(value), name+' missing value '+value);
  });
  return box;
}
async function select(box, name) { await box.getByRole('button',{name,exact:true}).click(); }
async function withApp(base,name,state,body,fixture=data) {
  const app=await startApp(fixture,base,name,state,fixture===data);
  try { return await body(app); }
  finally { await app.stop(); }
}
async function publicShared(base) {
  const state=path.join(base,'shared state.json');
  const initial={...standard,revision:1};
  const folded={...initial,start:second,swapped:true,revision:3};
  const narrowed={...folded,start:last,revision:4};
  const changed={...narrowed,start:third,revision:5};
  const final={...changed,end:third,revision:6};
  await withApp(base,'public-shared',state,async app=>{
    await withPage(app,async a=>withPage(app,async b=>withPage(app,async c=>{
      await save(a,1);
      await click(b,'交换人口与经济');
      await reload(b);
      await snapshot(b,app,{...initial,swapped:true});
      await choose(a,'开始月份',second);
      await save(a,2);
      await save(b,3);
      await reload(c);
      await snapshot(c,app,folded);
      await reload(a);
      await reload(b);
      await choose(a,'开始月份',last);
      await choose(b,'结束月份',third);
      await save(a,4);
      await click(b,'保存报告');
      const conflict=await region(b,'月份范围冲突',[second,third,last]);
      await reload(c);
      await snapshot(c,app,narrowed);
      await select(conflict,'使用我的');
      await choose(c,'开始月份',third);
      await save(c,5);
      await click(b,'确认解决');
      await b.getByText('服务器已更新，请重新确认',{exact:true}).waitFor();
      await official(app,changed);
      await click(b,'确认解决');
      await snapshot(b,app,final);
      await reload(c);
      await snapshot(c,app,final);
    })));
  });
  await withApp(base,'public-shared-restart',state,app=>official(app,final));
}

async function migrate(base, source, expected, name, dataset=data) {
  const state=path.join(base,name+' report.json');
  fs.copyFileSync(source,state);
  const oldReport={...expected,revision:1};
  const newReport={...oldReport,swapped:!oldReport.swapped,revision:2};
  await withApp(base,name,state,async app=>{
    await official(app,oldReport);
    await withPage(app,async page=>{
      await snapshot(page,app,oldReport);
      await click(page,'交换人口与经济');
      await save(page,2);
    });
  },dataset);
  await withApp(base,name+'-restart',state,app=>official(app,newReport),dataset);
}


async function publicDashboard(base) {
  const state = path.join(base, 'dashboard report.json');
  const result = {...demo,revision:2};
  await withApp(base,'public-dashboard',state,async app=>{
    await withPage(app,async page=>{
      await snapshot(page,app,{...standard,revision:1});
      await search(page,'right','SUM',data);
      const candidates = page.getByRole('region',{name:'右侧社区候选',exact:true});
      await candidates.getByRole('button',{name:'Summit Park (summit)',exact:true}).click();
      await choose(page,'结束月份',third);
      await choose(page,'开始月份',second);
      await click(page,'交换人口与经济');
      await view(page,data,fromReport(data,result));
      await save(page,2);
      await reload(page);
      await snapshot(page,app,result);
      for (const side of ['左侧','右侧']) {
        equal(await page.getByRole('textbox',{name:'搜索'+side+'社区'}).inputValue(),'','search reset');
      }
    });
  });
  await withApp(base,'public-dashboard-restart',state,app=>withPage(app,page=>snapshot(page,app,result)));
}
async function publicSuite(base) {
  await test('PUBLIC_dashboard',()=>publicDashboard(base));
  await test('PUBLIC_v1_migration',()=>migrate(base,'/fixtures/legacy-report.json',demo,'public-v1'));
  await test('PUBLIC_shared',()=>publicShared(base));
}

module.exports = {data,first,second,third,last,standard,requireThat,equal,choose,click,reload,
  selectCommunity,withPage,test,runSuite,api,official,snapshot,save,region,select,withApp,migrate,publicSuite};
if (require.main === module) runSuite(publicSuite).then(code=>process.exitCode=code);
