const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const src=fs.readFileSync(__dirname+'/bg-demand-search.js','utf8');
const html=fs.readFileSync(__dirname+'/../index.html','utf8');
const id='a'.repeat(32);
const wrong=Array.from({length:100},(_,i)=>({id:'wrong'+i,hotel:'Other',valid:true}));
const right={id:'exact',hotel:'Target',valid:true};
function harness(responses,load){
 const map=new Map(),states=[],calls=[];let loads=0;
 const ctx=vm.createContext({AbortSignal,setTimeout:f=>{queueMicrotask(f);return 1},
  fetch:async(url,init)=>{calls.push(init.method);const x=responses.shift();assert(x);return {status:200,json:async()=>x}},
  JamaicaBgApiReference:{eligible:x=>x.valid,load:async()=>{loads++;return load()}}});
 vm.runInContext(src,ctx);
 const count=()=>[...map.values()].filter(r=>r.hotel==='Target'&&r.valid).length;
 const start=()=>ctx.JamaicaDemandSearch.start({origin:'Москва',country:'Вьетнам'},(_,s,n)=>states.push([s,n]),rows=>rows.forEach(r=>map.set(r.id,r)),count);
 return {start,count,states,calls,loads:()=>loads,map,cancel:()=>ctx.JamaicaDemandSearch.cancel()};
}
(async()=>{
 let h=harness([{status:'COMPLETE',count:101,results:wrong}],async()=>[...wrong,right,{id:'stale',hotel:'Target',valid:false}]);
 await h.start();assert.equal(h.count(),1);assert.deepEqual(h.states.at(-1),['COMPLETE',1]);assert.equal(h.loads(),1);assert.deepEqual(h.calls,['POST']);
 h=harness([{status:'RUNNING',count:101,job_id:id,results:wrong},{status:'RUNNING',count:101,job_id:id,results:wrong},{status:'COMPLETE',count:101,results:wrong}],async()=>[right]);
 await h.start();assert.equal(h.loads(),1);assert.equal(h.count(),1);assert.deepEqual(h.calls,['POST','GET','GET']);
 h=harness([{status:'COMPLETE',count:100,results:wrong}],async()=>{throw Error('unexpected')});await h.start();assert.equal(h.loads(),0);assert.deepEqual(h.states.at(-1),['COMPLETE',0]);
 h=harness([{status:'COMPLETE',count:101,results:[right,...wrong.slice(1)]}],async()=>{throw Error('unexpected')});await h.start();assert.equal(h.loads(),0);assert.deepEqual(h.states.at(-1),['COMPLETE',1]);
 h=harness([{status:'COMPLETE',count:101,results:wrong}],async()=>{throw Error('edge unavailable')});await h.start();assert.deepEqual(h.states.at(-1),['COMPLETE',0]);assert.deepEqual(h.calls,['POST']);
 let release,started;const waiting=new Promise(r=>started=r);
 h=harness([{status:'COMPLETE',count:101,results:wrong}],()=>{started();return new Promise(r=>release=r)});
 const work=h.start();await waiting;h.cancel();release([right]);await work;assert.equal(h.count(),0);assert.notEqual(h.states.at(-1)[0],'COMPLETE');

 // Execute the actual grid predicates and exact count extracted from current index, not a separate reimplementation.
 const filter=html.slice(html.indexOf(' let list=verifiedRows().filter(x=>'),html.indexOf(' if(partyTwoAdults&&sortMode!=="date")'));
 const countExpr=html.match(/selectedBgReferenceCount=new Set\(list\.filter\(x=>window\.JamaicaBgApiReference\.eligible\(x\)\)\.map\(x=>x\.id\)\)\.size;/)[0];
 const sample={id:'ref',origin:'Москва',country:'Вьетнам',hotel:'Target',resort:'Фукуок',room:'DBL',depart_date:'2027-01-10',nights:7,price:100000};
 const base={origin:'москва',country:'вьетнам',date:'2027-01-10',dateTo:'2027-01-20',nights:[7],hotel:'target',resortFilter:'фукуок',budget:50000,partyTwoAdults:true};
 function grid(q,rows,only=false){
  const ctx=vm.createContext({...base,...q,verifiedRows:()=>rows,referencePrice:r=>r.price??null,$:()=>({checked:only}),favoriteIds:new Set(),window:{JamaicaBgApiReference:{eligible:r=>r.id==='ref'}},selectedBgReferenceCount:0});
  vm.runInContext(filter+'\n'+countExpr,ctx);return ctx.selectedBgReferenceCount;
 }
 assert.equal(grid({},[sample]),1);
 for(const x of [{hotel:'other'},{resortFilter:'нячанг'},{budget:49999},{nights:[14]},{date:'2027-01-11'},{origin:'иркутск'}])assert.equal(grid(x,[sample]),0);
 assert.equal(grid({},[sample],true),0);
 assert.equal(grid({},[sample,{...sample,id:'other'}]),1);
 console.log('EXACT_CATALOG_TESTS_PASSED: rank 101, progressive load, cancellation, failure, real grid filters');
})().catch(e=>{console.error(e);process.exitCode=1});
