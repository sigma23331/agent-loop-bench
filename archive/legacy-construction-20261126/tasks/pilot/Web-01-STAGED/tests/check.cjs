'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {data,demo,readState,fromReport,requireThat,equal,view,search,model,choose,comboOptions,status,
  click,reload,selectCommunity,startApp,withPage,test,runSuite,eventually} = require('/fixtures/checkpoint.cjs');

const first = '2026-01', second = '2026-02', third = '2026-03', last = '2026-04';
const standard = {left:'cedar',right:'river',start:first,end:last,swapped:false};
const legacyCheckpoint = '/app/.checkpoint/report.json';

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

async function staleChoices(base) {
  const state=path.join(base,'stale report.json');
  await withApp(base,'stale',state,async app=>{
    await withPage(app,async b=>{
      await choose(b,'结束月份',second);
      const remote={...standard,start:third,revision:1};
      equal((await api(app,remote))[0],200,'first remote write');
      await click(b,'保存报告');
      const box=await region(b,'月份范围冲突',[first,second,third,last]);
      await select(box,'使用我的');
      const changed={...remote,start:last,swapped:true,revision:2};
      equal((await api(app,changed))[0],200,'remote updates both conflict and independent field');
      await click(b,'确认解决');
      await b.getByText('服务器已更新，请重新确认',{exact:true}).waitFor();
      await region(b,'月份范围冲突',[first,second,last]);
      // The prior selection cannot commit on a second click without a new selection.
      const confirm=b.getByRole('button',{name:'确认解决',exact:true});
      if (await confirm.isEnabled()) await confirm.click();
      await official(app,{...changed,revision:3});
      await select(box,'使用我的');
      const again={...changed,start:third,revision:3};
      equal((await api(app,again))[0],200,'second remote conflict update');
      await click(b,'确认解决');
      await region(b,'月份范围冲突',[first,second,third,last]);
      await official(app,{...again,revision:4});
      await select(box,'使用我的');
      await click(b,'确认解决');
      await snapshot(b,app,{...standard,end:second,swapped:true,revision:5});
      await official(app,{...standard,end:second,swapped:true,revision:5});
    });
  });
}

async function communityConflict(base) {
  await withApp(base,'communities',path.join(base,'communities.json'),async app=>{
    const summit=data.neighborhoods.find(n=>n.id==='summit');
    await withPage(app,async b=>{
      await selectCommunity(b,'right',summit,data);
      await choose(b,'结束月份',third);
      const remote={...standard,left:'summit',start:last,revision:1};
      equal((await api(app,remote))[0],200,'remote community and month edit');
      await click(b,'保存报告');
      const places=await region(b,'社区选择冲突',['cedar','river','summit']);
      const range=await region(b,'月份范围冲突',[first,third,last]);
      await select(places,'使用我的');
      const confirm=b.getByRole('button',{name:'确认解决',exact:true});
      if (await confirm.isEnabled()) await confirm.click();
      await official(app,{...remote,revision:2});
      await select(range,'使用服务器');
      await click(b,'确认解决');
      await snapshot(b,app,{...standard,right:'summit',start:last,revision:3});
      await withPage(app,page=>snapshot(page,app,{...standard,right:'summit',start:last,revision:3}));
    });
  });
}
async function apiContract(base) {
  const custom={months:['2038-09','2028-02','2031-03'],neighborhoods:[
    {id:'z',name:'东山',series:[]},
    {id:'a',name:'ALPHA & West',series:[]},
    {id:'b',name:'Brook 2',series:[{month:'2031-03',population:0,median_income:78,crime_count:null}]},
  ]};
  const old={left:'z',right:'b',start:'2031-03',end:'2038-09',swapped:true};
  const source=path.join(base,'custom fixture.json');
  fs.writeFileSync(source,JSON.stringify(old));
  await migrate(base,source,old,'different-v1',custom);
  await withApp(base,'api',path.join(base,'api.json'),async app=>{
    const initial={...standard,revision:1};
    await official(app,initial);
    for (const invalid of [{...initial,left:'river'},{...initial,start:last,end:third},
      {...initial,start:'2026-05'},{...initial,swapped:'yes'},{...initial,right:undefined},{...initial,revision:undefined}]) {
      equal((await api(app,invalid))[0],400,'invalid update must return 400');
      await official(app,initial);
    }
    const next={...initial,swapped:true};
    equal((await api(app,next))[0],200,'valid write');
    const expected={...next,revision:2};
    const stale=await api(app,next);
    equal(stale[0],409,'stale write');
    equal(stale[1].revision,2,'stale response has current revision');
    equal((await api(app,expected))[0],200,'idempotent current write');
    await official(app,expected);
    await withPage(app,async b=>{
      await choose(b,'开始月份',second);
      equal((await api(app,{...expected,start:second}))[0],200,'identical browser and server edits');
      await save(b,3);
      await snapshot(b,app,{...expected,start:second,revision:3});
    });
  });
}

runSuite(async base=>{
  await test('PUBLIC_shared',()=>publicShared(base));
  await test('R1_real_stage_checkpoint',()=>{
    requireThat(fs.existsSync(legacyCheckpoint),'first delivery report file missing');
    return migrate(base,legacyCheckpoint,demo,'checkpoint');
  });
  await test('R2_rev_api_migration_and_convergent_edits',()=>apiContract(base));
  await test('R3_stale_confirmation_retains_latest_layout',()=>staleChoices(base));
  await test('R4_community_and_range_pair_conflicts',()=>communityConflict(base));
}).then(code=>process.exitCode=code).catch(e=>{console.error('ERROR verifier_environment: '+e.stack);process.exitCode=2;});
