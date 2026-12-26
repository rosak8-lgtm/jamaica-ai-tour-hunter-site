const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const ref=fs.readFileSync(__dirname+'/bg-api-reference.js','utf8'),orig=fs.readFileSync(__dirname+'/bg-demand-search.js','utf8');
const stamp=new Date().toISOString(),id='a'.repeat(32),date=new Date(Date.now()+30*86400000).toISOString().slice(0,10),otherDate=new Date(Date.now()+31*86400000).toISOString().slice(0,10);
const card={id:'bg_'+'1'.repeat(24),hotel_id:'100000000000',hotel:'Hotel',origin:'Иркутск',country:'Вьетнам',resort:'Нячанг',room:'DBL',depart_date:date,nights:9,status:'BG_API_PRICE_REFERENCE_ONLY',price_source:'BG_OFFICIAL_API_DIRECT_ECONOMY',price_reference_party:'TWO_ADULTS',price_reference_rub:150000,price_observed_at_utc:stamp,bookable:false,quote_verified:false,availability_verified:false,flight_verified:false,evidence:{evidence_type:'REPLAYED_OFFICIAL_BG_API',priority_price_list:true,direct_economy_both_directions:true,hotel_quota_positive:true,visual_proof:false,observed_at_utc:stamp,catalog_observed_at_utc:stamp}};
const query={origin:card.origin,country:card.country,date,dateTo:date,nights:[9]};
const response=results=>({status:'CACHE_HIT',provider_requests:0,results_are_reference_only:true,booking_allowed:false,verified_count:0,results,count:results.length});
function defer(){let resolve;return {p:new Promise(r=>resolve=r),resolve}}
function harness({cache=response([card]),cached=0,post={status:'COMPLETE',results:[]},late=false}={}){
 const calls=[],rows=[],states=[],gate=defer(),cacheGate=defer();
 const ctx=vm.createContext({AbortSignal,URLSearchParams,fetch:async(url,init)=>{
  calls.push([url,init.method]);
  if(url.includes('/api/search?')){
   if(cache instanceof Error)throw cache;
   if(late)await cacheGate.p;
   return {status:200,json:async()=>cache}
  }
  if(init.method==='POST'){await gate.p;return {status:200,json:async()=>post}}
  return {status:200,json:async()=>({status:'COMPLETE',results:[card]})}
 },setTimeout:f=>{queueMicrotask(f);return 1}});
 vm.runInContext(ref,ctx);vm.runInContext(orig,ctx);
 const count=()=>cached+new Set(rows.map(r=>r.id)).size;
 return {calls,rows,states,gate,cacheGate,start:q=>ctx.JamaicaDemandSearch.start(q||query,(_,status,n)=>states.push([status,n]),r=>rows.push(...r),count),cancel:()=>ctx.JamaicaDemandSearch.cancel()};
}
const tick=()=>new Promise(r=>setImmediate(r));
module.exports=(async()=>{
 let h=harness(),pending=h.start();await tick();
 assert.equal(h.rows.length,1);assert.equal(h.states.at(-1)[0],'REFERENCE_CACHE');assert.deepEqual(h.calls.map(x=>x[1]),['GET','POST']);
 const search=new URL(h.calls[0][0]);assert.equal(search.searchParams.get('nights'),'9');assert.equal(search.searchParams.get('dateFrom'),date);assert.equal(search.searchParams.get('limit'),'200');
 h.gate.resolve();await pending;assert.equal(h.states.at(-1)[0],'COMPLETE');
 for(const cache of [response([]),new Error('network'),{...response([card]),booking_allowed:true},{...response([card]),provider_requests:1},response([{...card,origin:'Москва'},{...card,nights:7},{...card,depart_date:otherDate},{...card,bookable:true},{...card,price_observed_at_utc:new Date(Date.now()-901000).toISOString()}])]){
  h=harness({cache});pending=h.start();await tick();assert.equal(h.rows.length,0);h.gate.resolve();await pending;assert.equal(h.states.at(-1)[0],'COMPLETE');
 }
 h=harness({cached:1});pending=h.start();await tick();assert.deepEqual(h.calls.map(x=>x[1]),['POST']);h.gate.resolve();await pending;
 h=harness();pending=h.start({...query,country:''});await tick();assert.deepEqual(h.calls.map(x=>x[1]),['POST']);h.gate.resolve();await pending;
 h=harness({late:true});pending=h.start();await tick();h.cancel();h.cacheGate.resolve();h.gate.resolve();await pending;await tick();assert.equal(h.rows.length,0);
 h=harness({late:true});pending=h.start();h.gate.resolve();await pending;h.cacheGate.resolve();await tick();assert.equal(h.rows.length,1);assert.equal(h.states.at(-1)[0],'COMPLETE');
 h=harness({post:{status:'QUEUED',results:[card],job_id:id}});pending=h.start();await tick();h.gate.resolve();await pending;assert.equal(h.rows.length,1);assert.equal(h.calls.filter(x=>x[1]==='POST').length,1);
 console.log('QUICK_CACHE_TESTS_PASSED: 11 scenarios; first result before POST completion, no extra supplier requests, cancel and stale/wrong party guards');
})().catch(e=>{console.error(e);process.exitCode=1});
