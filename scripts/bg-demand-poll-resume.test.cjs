const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const id='a'.repeat(32);
const candidate=fs.readFileSync(__dirname+'/bg-demand-search.js','utf8');
const flush=async()=>{for(let i=0;i<25;i++)await Promise.resolve()};
function fixture(src,{readyAt=32100,firstAt=17500,hidden=false,broad=false,failAt=-1}={}){
 let now=0,serial=0,polls=0;const timers=new Map(),listeners=new Set(),calls=[],states=[],rows=[];
 const doc={visibilityState:hidden?'hidden':'visible',addEventListener:(name,fn)=>{assert.equal(name,'visibilitychange');listeners.add(fn)},removeEventListener:(name,fn)=>listeners.delete(fn)};
 class Clock extends Date{static now(){return now}}
 const ctx=vm.createContext({Date:Clock,document:doc,AbortSignal,
 setTimeout:(fn,ms)=>{const key=++serial;timers.set(key,{fn,at:now+ms});return key},
 clearTimeout:key=>timers.delete(key),
 fetch:async(url,init)=>{calls.push({at:now,method:init.method,url});if(init.method==='GET'&&++polls===failAt)throw Error('transient');
 const status=now>=readyAt?(broad?'BROAD_COMPLETE':'COMPLETE'):(broad?'BROAD_RUNNING':init.method==='POST'?'QUEUED':'RUNNING');
 return {status:200,json:async()=>({status,job_id:id,...(broad?{job_ids:[id,'b'.repeat(32)]}:{}),results:now>=firstAt?[{id:'p',price_reference_rub:1234}]:[]})}},
 JamaicaBgApiReference:{eligible:()=>true}});
 vm.runInContext(src,ctx);
 const start=()=>ctx.JamaicaDemandSearch.start({origin:'Иркутск',country:broad?'':'Вьетнам'},(_,status)=>states.push({at:now,status}),v=>rows.push({at:now,rows:v}));
 async function advance(to){
  for(;;){await flush();const t=[...timers].sort((a,b)=>a[1].at-b[1].at)[0];if(!t||t[1].at>to){now=to;await flush();return}
   assert(t[1].at>=now);now=t[1].at;timers.delete(t[0]);t[1].fn();
  }
 }
 function visibility(v){doc.visibilityState=v;for(const fn of [...listeners])fn();}
 return {start,advance,visibility,calls,states,rows,timers,listeners,api:ctx.JamaicaDemandSearch};
}
(async()=>{
 const b=fixture(candidate);
 const pb=b.start();await b.advance(45000);await pb;
assert.equal(b.calls.filter(c=>c.method==='POST').length,1);
 assert(b.rows[0].at<=17500+1250);assert(b.states.at(-1).at<=32100+1250);assert.equal(b.states.at(-1).status,'COMPLETE');
 assert.equal(b.listeners.size,0);assert.equal(b.timers.size,0);
 const h=fixture(candidate,{hidden:true,firstAt:4000,readyAt:4000});const ph=h.start();await h.advance(6000);assert.equal(h.calls.length,1);h.visibility('visible');await flush();await ph;assert.equal(h.calls[1].at,6000);assert.equal(h.states.at(-1).status,'COMPLETE');assert.equal(h.timers.size,0);assert.equal(h.listeners.size,0);
 const c=fixture(candidate,{hidden:true});const pc=c.start();await c.advance(1000);c.api.cancel();await flush();await pc;assert.equal(c.calls.length,1);assert.equal(c.listeners.size,0);assert.equal(c.timers.size,0);
 const d=fixture(candidate,{failAt:1,readyAt:3500,firstAt:3500});const pd=d.start();await d.advance(2500);assert.equal(d.calls[1].at,2000);d.visibility('hidden');d.visibility('visible');await d.advance(6999);assert.equal(d.calls.length,2);await d.advance(7000);await pd;assert.equal(d.calls[2].at,7000);
 const e=fixture(candidate,{broad:true,readyAt:32000});const pe=e.start();await e.advance(60000);await pe;assert(e.calls.length<=12);
 const l=fixture(candidate,{readyAt:100000,firstAt:100000});const pl=l.start();await l.advance(120000);await pl;assert(l.calls.length<=50);assert.equal(l.listeners.size,0);
 const n=fixture(candidate,{hidden:true,readyAt:0,firstAt:0});const pn=n.start();await n.advance(100);await pn;assert.equal(n.calls.length,1);
 const restart=fixture(candidate,{hidden:true,readyAt:9000,firstAt:9000});const oldP=restart.start();await restart.advance(3000);const newP=restart.start();await flush();await oldP;assert.equal(restart.calls.filter(x=>x.method==='POST').length,2);assert.equal(restart.timers.size,1);await restart.advance(10000);restart.visibility('visible');await flush();await newP;assert.equal(restart.calls.filter(x=>x.method==='GET').length,1);assert.equal(restart.listeners.size,0);assert.equal(restart.timers.size,0);
 console.log(JSON.stringify({status:'PASS',scenarios:8,first_ms:b.rows[0].at,complete_ms:b.states.at(-1).at,resume_ms:h.calls[1].at,long_poll_count:l.calls.length-1,provider_requests:0}));
})().catch(e=>{console.error(e);process.exitCode=1});
