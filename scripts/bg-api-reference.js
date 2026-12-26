/* BG API reference offers. Independent of browser proof and other operators. */
(function(root){"use strict";
const SCHEMA="jamaica.bg-api-reference-catalog.v1";
const label=s=>typeof s==="string"&&s.length>0&&s.length<=200&&s===s.trim()&&!/[<>{}\x00-\x1f]/.test(s);
function fresh(s,now){return typeof s==="string"&&/(?:Z|[+-]\d{2}:\d{2})$/.test(s)&&Number.isFinite(Date.parse(s))&&now-Date.parse(s)>=-30000&&now-Date.parse(s)<=900000;}
function validDate(s){if(typeof s!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(s))return false;const t=Date.parse(s+"T00:00:00Z");return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===s;}
function eligible(r,now=Date.now()){
 if(!r||typeof r!=="object"||!Number.isFinite(now)||!/^bg_[a-f0-9]{24}$/.test(r.id||"")||r.status!=="BG_API_PRICE_REFERENCE_ONLY"||r.price_source!=="BG_OFFICIAL_API_DIRECT_ECONOMY"||r.price_reference_party!=="TWO_ADULTS"||!["origin","country","hotel","room","resort"].every(k=>label(r[k]))||!/^\d{7,20}$/.test(r.hotel_id||"")||!["bookable","quote_verified","availability_verified","flight_verified"].every(k=>r[k]===false)||!validDate(r.depart_date)||r.depart_date<=new Date(now).toISOString().slice(0,10)||!Number.isInteger(r.nights)||r.nights<1||r.nights>180||!Number.isSafeInteger(r.price_reference_rub)||r.price_reference_rub<1000||r.price_reference_rub>20000000)return false;
 const e=r.evidence;
 return !!e&&e.evidence_type==="REPLAYED_OFFICIAL_BG_API"&&e.priority_price_list===true&&e.direct_economy_both_directions===true&&e.hotel_quota_positive===true&&e.visual_proof===false&&e.observed_at_utc===r.price_observed_at_utc&&fresh(e.observed_at_utc,now)&&fresh(e.catalog_observed_at_utc,now)&&Date.parse(e.catalog_observed_at_utc)<=Date.parse(e.observed_at_utc);
}
function parse(feed,now=Date.now()){
 if(!feed||feed.schema!==SCHEMA||feed.bookable!==false||feed.quote_verified!==false||feed.source_verified!==true||!Array.isArray(feed.previews)||feed.previews.length>5000||!fresh(feed.refreshed_at_utc,now))return [];
 const counts=new Map();for(const r of feed.previews)if(r&&typeof r.id==="string")counts.set(r.id,(counts.get(r.id)||0)+1);
 return feed.previews.filter(r=>eligible(r,now)&&counts.get(r.id)===1&&Date.parse(r.price_observed_at_utc)<=Date.parse(feed.refreshed_at_utc)+30000);
}
const EDGE="https://jamaica-api.zordek555-6c3.workers.dev/api/catalog";
const SESSION_KEY="jamaica.bg.reference-session.v1";
// Public reference rows received during an exact search are kept only
// in this tab, independently of the complete published feed. Evidence and
// the original observation timestamps are revalidated on every read.
const QUERY_SESSION_KEY="jamaica.bg.reference-query-session.v1",QUERY_LIMIT=250;
function readQueryRows(now=Date.now()){
 try{
  const raw=root.sessionStorage.getItem(QUERY_SESSION_KEY);
  if(!raw||raw.length>400000)return [];
  const saved=JSON.parse(raw);
  if(saved?.schema!==QUERY_SESSION_KEY||!Number.isFinite(saved.stored_at)||now-saved.stored_at < -30000||now-saved.stored_at>900000||!Array.isArray(saved.rows)||saved.rows.length>QUERY_LIMIT)return [];
  return saved.rows.filter(r=>eligible(r,now));
 }catch{return [];}
}
function latestRows(rows,now=Date.now()){
 const by=new Map();
 for(const r of rows){
  if(!eligible(r,now))continue;
  const old=by.get(r.id);
  if(!old||Date.parse(r.price_observed_at_utc)>Date.parse(old.price_observed_at_utc))by.set(r.id,r);
 }
 return [...by.values()];
}
function rememberRows(rows){
 if(!Array.isArray(rows)||!rows.length)return;
 const now=Date.now();
 try{
  const items=latestRows([...rows,...readQueryRows(now)],now).sort((a,b)=>Date.parse(b.price_observed_at_utc)-Date.parse(a.price_observed_at_utc)).slice(0,QUERY_LIMIT);
  const value=JSON.stringify({schema:QUERY_SESSION_KEY,stored_at:now,rows:items});
  if(value.length<=400000)root.sessionStorage.setItem(QUERY_SESSION_KEY,value);
 }catch{}
}
function cached(){
 const now=Date.now();let full=[];
 try{const raw=root.sessionStorage.getItem(SESSION_KEY);if(raw&&raw.length<=2000000)full=parse(JSON.parse(raw),now);}catch{}
 return latestRows([...full,...readQueryRows(now)],now);
}
function remember(feed){
 const rows=parse(feed);
 try{
  if(rows.length){const value=JSON.stringify({schema:SCHEMA,source_verified:true,bookable:false,quote_verified:false,refreshed_at_utc:feed.refreshed_at_utc,previews:rows});if(value.length<=2000000)root.sessionStorage.setItem(SESSION_KEY,value);}
  else root.sessionStorage.removeItem(SESSION_KEY);
 }catch{}
 return rows;
}
let loading=null;
function load(){
 if(loading)return loading;
 loading=loadOnce().finally(()=>{loading=null;});
 return loading;
}
async function loadOnce(){
 try{
  const res=await fetch(EDGE,{cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(8000)});
  if(res.ok){const feed=await res.json();if(feed&&feed.schema===SCHEMA&&Array.isArray(feed.previews))return remember(feed);}
 }catch{}
 try{const res=await fetch("./bg-api-reference.json",{cache:"no-store",signal:AbortSignal.timeout(3000)});return res.ok?remember(await res.json()):[];}catch{return [];}
}
root.JamaicaBgApiReference=Object.freeze({eligible,parse,load,cached,rememberRows});
})(globalThis);
