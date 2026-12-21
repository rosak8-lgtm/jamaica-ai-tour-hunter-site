const assert=require("node:assert/strict");require("../scripts/bg-api-reference.js");const p=globalThis.JamaicaBgApiReference,now=Date.parse("2026-12-20T04:45:00Z"),t="2026-12-20T04:44:00Z";const row={id:"bg_"+"1".repeat(24),status:"BG_API_PRICE_REFERENCE_ONLY",price_source:"BG_OFFICIAL_API_DIRECT_ECONOMY",price_reference_party:"TWO_ADULTS",origin:"Москва",country:"Вьетнам",hotel:"Hotel",hotel_id:"102610231354",room:"Номер",resort:"Фукуок",depart_date:"2027-01-24",nights:4,price_reference_rub:218493,price_observed_at_utc:t,bookable:false,quote_verified:false,availability_verified:false,flight_verified:false,evidence:{evidence_type:"REPLAYED_OFFICIAL_BG_API",priority_price_list:true,direct_economy_both_directions:true,hotel_quota_positive:true,visual_proof:false,observed_at_utc:t,catalog_observed_at_utc:t}};const feed={schema:"jamaica.bg-api-reference-catalog.v1",source_verified:true,bookable:false,quote_verified:false,refreshed_at_utc:t,previews:[row]};assert.equal(p.parse(feed,now).length,1);assert.equal(p.parse(feed,now+900001).length,0);assert.equal(p.parse({...feed,previews:[row,row]},now).length,0);for(const key of ["priority_price_list","direct_economy_both_directions","hotel_quota_positive"]){assert.equal(p.eligible({...row,evidence:{...row.evidence,[key]:false}},now),false);}assert.equal(p.eligible({...row,bookable:true},now),false);assert.equal(p.eligible({...row,evidence:{...row.evidence,visual_proof:true}},now),false);assert.equal(p.eligible({...row,evidence:{...row.evidence,catalog_observed_at_utc:"2026-12-20T04:00:00Z"}},now),false);console.log("BG API reference: 9 checks passed");
(async()=>{
const calls=[];const oldNow=Date.now;Date.now=()=>now;
try{
 global.fetch=async(url,opts)=>{calls.push(url);assert.equal(opts.credentials,"omit");assert.equal(opts.redirect,"error");return {ok:true,json:async()=>feed}};
 assert.equal((await p.load()).length,1);assert.equal(calls.length,1);assert.equal(calls[0],"https://jamaica-api.zordek555-6c3.workers.dev/api/catalog");
 calls.length=0;global.fetch=async(url)=>{calls.push(url);return {ok:true,json:async()=>({...feed,previews:[],source_verified:false})}};
 assert.equal((await p.load()).length,0);assert.equal(calls.length,1);
 calls.length=0;global.fetch=async(url)=>{calls.push(url);if(url.startsWith("https:"))throw Error("offline");return {ok:true,json:async()=>feed}};
 assert.equal((await p.load()).length,1);assert.deepEqual(calls,["https://jamaica-api.zordek555-6c3.workers.dev/api/catalog","./bg-api-reference.json"]);
 calls.length=0;global.fetch=async(url)=>({ok:true,json:async()=>({...feed,refreshed_at_utc:"2020-01-01T00:00:00Z"})});
 assert.equal((await p.load()).length,0);
 console.log("Edge feed: 8 checks passed");
 const storage=new Map();global.sessionStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
 global.fetch=async()=>({ok:true,json:async()=>feed});
 assert.equal(p.cached().length,0);assert.equal((await p.load()).length,1);assert.equal(p.cached().length,1);
 Date.now=()=>now+900001;assert.equal(p.cached().length,0);Date.now=()=>now;
 global.fetch=async()=>({ok:true,json:async()=>({...feed,source_verified:false,previews:[]})});await p.load();assert.equal(p.cached().length,0);
 global.sessionStorage={getItem(){throw Error("denied")}};assert.equal(p.cached().length,0);
 console.log("Session cache: 6 checks passed");
}finally{Date.now=oldNow;}
})().catch(e=>{console.error(e);process.exitCode=1});
