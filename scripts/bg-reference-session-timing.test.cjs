const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const src=fs.readFileSync(__dirname+'/bg-api-reference.js','utf8'),html=fs.readFileSync(__dirname+'/../index.html','utf8');
let now=Date.now(),iso=t=>new Date(t).toISOString(),date=new Date(now+30*86400000).toISOString().slice(0,10);
const card={id:'bg_'+'1'.repeat(24),hotel_id:'100000000000',hotel:'Hotel',origin:'Иркутск',country:'Вьетнам',resort:'Нячанг',room:'DBL',depart_date:date,nights:9,status:'BG_API_PRICE_REFERENCE_ONLY',price_source:'BG_OFFICIAL_API_DIRECT_ECONOMY',price_reference_party:'TWO_ADULTS',price_reference_rub:150000,price_observed_at_utc:iso(now),bookable:false,quote_verified:false,availability_verified:false,flight_verified:false,evidence:{evidence_type:'REPLAYED_OFFICIAL_BG_API',priority_price_list:true,direct_economy_both_directions:true,hotel_quota_positive:true,visual_proof:false,observed_at_utc:iso(now),catalog_observed_at_utc:iso(now)}};
const data=new Map(),storage={getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};
let fetches=0,complete;
const make=()=>{const c=vm.createContext({sessionStorage:storage,AbortSignal,fetch:async()=>{fetches++;await new Promise(r=>complete=r);return {ok:true,json:async()=>({schema:'jamaica.bg-api-reference-catalog.v1',source_verified:true,bookable:false,quote_verified:false,refreshed_at_utc:iso(now),previews:[card]})}}});vm.runInContext(src,c);return c.JamaicaBgApiReference};
function plain(x){return JSON.parse(JSON.stringify(x))}
module.exports=(async()=>{
 let a=make();
 a.rememberRows([card,{...card,id:'bg_'+'2'.repeat(24),bookable:true}]);
 assert.deepEqual(plain(make().cached()),[card]); // independent new page
 const warm=make();const p=warm.load(),q=warm.load();assert.strictEqual(p,q);assert.equal(fetches,1);complete();await p;
 assert.equal(warm.cached().length,1);
 // A stale/forged query session cannot rehydrate.
 const key='jamaica.bg.reference-query-session.v1',old=data.get(key);
 data.delete('jamaica.bg.reference-session.v1');
 const obj=JSON.parse(old);obj.stored_at=Date.now()-901000;data.set(key,JSON.stringify(obj));assert.equal(make().cached().length,0);
 obj.stored_at=Date.now();obj.rows[0].evidence.observed_at_utc=iso(now-901000);data.set(key,JSON.stringify(obj));assert.equal(make().cached().length,0);
 data.set(key,old);
 // Untrusted storage failures must not affect searching.
 const bad=vm.createContext({sessionStorage:{getItem(){throw Error('unavailable')},setItem(){throw Error('unavailable')}},AbortSignal});vm.runInContext(src,bad);bad.JamaicaBgApiReference.rememberRows([card]);assert.equal(bad.JamaicaBgApiReference.cached().length,0);
 // Actual page timing helpers; no fake "first result" on an empty grid or
 // a previous search. First render waits two animation frames.
 const code='let searchTiming=null;'+html.slice(html.indexOf('let demandNoticeBase=null;'),html.indexOf('form.addEventListener("submit"'));
 assert(code.includes('noteFirstRenderedCard'));
 let tick=100,frames=[],cards=false;
 const nodes={demandSearchStatus:{classList:{contains:()=>false}},demandSearchMessage:{textContent:''},demandFirstCardLink:{hidden:true,classList:{toggle:()=>{}}}};
 const c=vm.createContext({document:{visibilityState:'visible'},performance:{now:()=>tick},requestAnimationFrame:f=>frames.push(f),$:k=>nodes[k],selectedBgReferenceCount:1,selectedMatchCount:1,target:{querySelector:()=>cards?{}:null}});
 vm.runInContext(code,c);vm.runInContext('searchTiming={started:100,first:null,complete:null,scheduled:false};demandNoticeBase={message:"Проверяем",coverage:null};noteFirstRenderedCard(target)',c);assert.equal(frames.length,0);
 cards=true;vm.runInContext('noteFirstRenderedCard(target);noteFirstRenderedCard(target)',c);assert.equal(frames.length,1);tick=200;frames.shift()();assert.equal(frames.length,1);tick=300;frames.shift()();
 assert.match(nodes.demandSearchMessage.textContent,/Первые карточки отрисованы за 0,2 с/);assert.equal(nodes.demandFirstCardLink.hidden,false);
 vm.runInContext('searchTiming.complete=11000;refreshDemandNotice()',c);assert.match(nodes.demandSearchMessage.textContent,/Проверка завершена за 11,0 с/);
 vm.runInContext('searchTiming={started:300,first:null,complete:null,scheduled:false};noteFirstRenderedCard(target);searchTiming=null',c);frames.shift()();frames.shift()();assert.equal(vm.runInContext('searchTiming',c),null);
 assert(html.includes('noteFirstRenderedCard(target);\n previewVisible'));
 console.log('SESSION_TIMING_TESTS_PASSED: reload, in-flight dedupe, expiry, storage loss, real DOM timing helpers, cancellation');
})().catch(e=>{console.error(e);process.exitCode=1});
