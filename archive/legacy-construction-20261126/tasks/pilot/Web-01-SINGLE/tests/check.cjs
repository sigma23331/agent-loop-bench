'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {data,first,second,third,last,standard,equal,choose,click,selectCommunity,withPage,
  test,runSuite,api,official,snapshot,save,region,select,withApp,migrate,publicSuite} = require('/fixtures/public.cjs');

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
  await publicSuite(base);
  await test('R2_rev_api_migration_and_convergent_edits',()=>apiContract(base));
  await test('R3_stale_confirmation_retains_latest_layout',()=>staleChoices(base));
  await test('R4_community_and_range_pair_conflicts',()=>communityConflict(base));
}).then(code=>process.exitCode=code).catch(e=>{console.error('ERROR verifier_environment: '+e.stack);process.exitCode=2;});
