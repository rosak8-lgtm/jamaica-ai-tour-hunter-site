/* Official calendar metadata only. Never pass these rows to the offer gate. */
(function(root){
"use strict";
const dayMs=86400000,ttl=7200000;
const exact=(o,keys)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
const name=s=>typeof s==="string"&&s.length>=2&&s.length<=100&&s===s.trim()&&!/[<>{}|\x00-\x1f\x7f]/.test(s);
function parse(feed,now=Date.now()){
 if(!exact(feed,["schema","classification","routes"])||feed.schema!=="jamaica.source-calendar-directory.v1"||
    feed.classification!=="SOURCE_CALENDAR_ONLY_NOT_OFFERS"||!Array.isArray(feed.routes)||feed.routes.length>120||!Number.isFinite(now))return [];
 const today=new Date(now+8*3600000).toISOString().slice(0,10),end=new Date(now+8*3600000+366*dayMs).toISOString().slice(0,10);
 const routes=[],seen=new Set();
 for(const r of feed.routes){
  if(!exact(r,["origin","country","observed_at_utc","dates"])||r.origin!=="Иркутск"||!name(r.country)||typeof r.observed_at_utc!=="string"||
     !/(Z|[+-]\d{2}:\d{2})$/.test(r.observed_at_utc)||!Array.isArray(r.dates)||r.dates.length>367)continue;
  const age=now-Date.parse(r.observed_at_utc);
  if(!Number.isFinite(age)||age< -60000||age>ttl)continue;
  const k=r.country.toLocaleLowerCase("ru");
  if(seen.has(k))return [];
  const dates=new Map();
  for(const d of r.dates){
   if(!exact(d,["date","nights"])||typeof d.date!=="string"||!/^20\d{2}-\d{2}-\d{2}$/.test(d.date)||
      d.date<today||d.date>end||!Array.isArray(d.nights)||!d.nights.length||d.nights.length>180||d.nights.some(n=>!Number.isInteger(n)||n<1||n>180))continue;
   const t=Date.parse(d.date+"T00:00:00Z");
   if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==d.date)continue;
   const ns=dates.get(d.date)||new Set();for(const n of d.nights)ns.add(n);dates.set(d.date,ns);
  }
  if(!dates.size)continue;
  seen.add(k);
  routes.push({origin:r.origin,country:r.country,observed_at_utc:r.observed_at_utc,dates:[...dates].sort(([a],[b])=>a.localeCompare(b)).map(([date,ns])=>({date,nights:[...ns].sort((a,b)=>a-b)}))});
 }
 return routes.sort((a,b)=>a.country.localeCompare(b.country,"ru"));
}
function forOrigin(feed,origin,now=Date.now()){return parse(feed,now).filter(r=>r.origin===origin);}
root.JamaicaSourceCalendar=Object.freeze({parse,forOrigin});
})(typeof window!=="undefined"?window:globalThis);
