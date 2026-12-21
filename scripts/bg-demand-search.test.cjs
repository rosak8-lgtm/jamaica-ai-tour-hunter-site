const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const source=fs.readFileSync(__dirname+'/bg-demand-search.js','utf8');
const id='a'.repeat(32), fresh={id:'valid'}, stale={id:'stale'};
function harness(responses){
 const calls=[],states=[],rows=[];
 const ctx=vm.createContext({fetch:async(url,init)=>{
   calls.push({url,method:init.method,body:init.body});
   const x=responses.shift();if(!x)throw Error('unexpected call');
   return {json:async()=>x};
 },AbortSignal,setTimeout:(fn)=>{queueMicrotask(fn);return 1},JamaicaBgApiReference:{eligible:r=>r.id==='valid'}});
 vm.runInContext(source,ctx);
 return {api:ctx.JamaicaDemandSearch,calls,states,rows,notify:(_,status,n)=>states.push([status,n]),onRows:x=>rows.push(...x)};
}
(async()=>{
 let h=harness([{status:'QUEUED',job_id:id,results:[fresh,stale]},{status:'RUNNING',job_id:id,results:[]},{status:'COMPLETE',job_id:id,results:[fresh]}]);
 await h.api.start({origin:'Иркутск',country:'Таиланд',date:'2027-01-10',dateTo:'2027-02-10',nights:[7,10]},h.notify,h.onRows);
 assert.deepEqual(h.states,[['STARTING',0],['QUEUED',1],['RUNNING',0],['COMPLETE',1]]);
 assert.equal(h.calls.length,3);assert.equal(h.calls[0].method,'POST');assert.deepEqual(JSON.parse(h.calls[0].body),{origin:'Иркутск',country:'Таиланд',dateFrom:'2027-01-10',dateTo:'2027-02-10',nights:[7,10]});assert(h.calls[1].url.endsWith(id));assert.equal(h.rows.length,2);
 h=harness([{status:'SEARCH_NOT_RUNNING',results:[]}]);await h.api.start({origin:'Москва',country:'Вьетнам'},h.notify,h.onRows);assert.equal(h.calls.length,1);assert.equal(h.states.at(-1)[0],'SEARCH_NOT_RUNNING');
 h=harness([{status:'QUEUED',job_id:'bad'}]);await h.api.start({origin:'Москва',country:'Вьетнам'},h.notify,h.onRows);assert.equal(h.calls.length,1);
 h=harness([{status:'QUEUED',job_id:id,results:[fresh]}]);const p=h.api.start({origin:'Москва',country:'Вьетнам'},h.notify,h.onRows);h.api.cancel();await p;assert.equal(h.calls.length,1);assert.equal(h.rows.length,0);
 h=harness([{status:'BROAD_RUNNING',job_ids:[id,'b'.repeat(32),'c'.repeat(32),'d'.repeat(32),'e'.repeat(32)],scope_total:13,scope_admitted:5,results:[fresh]},{status:'BROAD_COMPLETE',job_ids:[id,'b'.repeat(32),'c'.repeat(32),'d'.repeat(32),'e'.repeat(32)],scope_admitted:5,results:[fresh]}]);
 await h.api.start({origin:'Москва',country:''},h.notify,h.onRows);
 assert.equal(h.calls.length,2);assert(h.calls[1].url.endsWith('/broad/'+[id,'b'.repeat(32),'c'.repeat(32),'d'.repeat(32),'e'.repeat(32)].join(',')));assert.equal(JSON.parse(h.calls[0].body).country,'');assert.equal(h.states.at(-1)[0],'BROAD_COMPLETE');
 h=harness([]);await h.api.start({origin:'',country:''},h.notify,h.onRows);assert.equal(h.calls.length,0);
 console.log('Demand front-end: 6 scenarios passed');
})().catch(e=>{console.error(e);process.exitCode=1});
