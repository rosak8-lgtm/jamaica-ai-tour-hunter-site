import assert from "node:assert/strict";
import fs from "node:fs";
import "./application-reference.js";
const A=globalThis.JamaicaApplicationReference;
const now=Date.now(),stamp=new Date(now).toISOString(),day=new Date(now+86400000*7).toISOString().slice(0,10);
const row={id:"pg_"+"a".repeat(24),status:"PEGAS_APPLICATION_PRICE_REFERENCE_ONLY",
 origin:"Иркутск",country:"Турция",hotel:"TEST HOTEL",room:"DBL",resort:"TEST RESORT",
 depart_date:day,nights:7,price_reference_rub:120000,price_reference_party:"TWO_ADULTS",
 price_source:"PEGAS_OPEN_APPLICATION_MANDATORY_FEES_INCLUDED",price_observed_at_utc:stamp,
 evidence:{hotel_filter_verified:true,flight_filter_verified:true,cheapest_eligible_price_clicked:true,
 final_price_observed:true,mandatory_fees_included:true,observed_at_utc:stamp},
 bookable:false,quote_verified:false,availability_verified:false,flight_verified:false};
const feed={schema:"jamaica.pegas-reference-catalog.v1",refreshed_at_utc:stamp,bookable:false,quote_verified:false,previews:[row]};
assert.equal(A.eligible(row,now),true);
assert.equal(A.parse(feed,now).length,1);
for(const patch of [{bookable:true},{quote_verified:true},{price_reference_party:"FAMILY"},{price_reference_rub:0},{id:"p_"+"a".repeat(24)},{depart_date:"2026-02-30"},{country:"Вьетнам",nights:45},{price_observed_at_utc:new Date(now-1000).toISOString()}]){
 assert.equal(A.eligible({...row,...patch},now),false);
}
for(const key of ["hotel_filter_verified","flight_filter_verified","cheapest_eligible_price_clicked","final_price_observed","mandatory_fees_included"]){
 assert.equal(A.eligible({...row,evidence:{...row.evidence,[key]:false}},now),false);
}
assert.equal(A.eligible(row,now+900001),false);
assert.equal(A.parse({...feed,previews:[row,row]},now).length,0);
assert.equal(A.parse({...feed,refreshed_at_utc:new Date(now-31000).toISOString()},now).length,0);
assert.equal(A.parse({...feed,bookable:true},now).length,0);
// Validate the checked-in snapshot at publication time. It can legitimately
// contain offers and will normally be older than 15 minutes on a later CI run.
function checkPublished(snapshot){
 assert.equal(snapshot.schema,feed.schema);
 assert.equal(snapshot.bookable,false);
 assert.equal(snapshot.quote_verified,false);
 assert.ok(Array.isArray(snapshot.previews));
 if(snapshot.refreshed_at_utc===null){
  assert.equal(snapshot.previews.length,0);
  return;
 }
 const generation=Date.parse(snapshot.refreshed_at_utc);
 assert.ok(Number.isFinite(generation));
 assert.match(snapshot.refreshed_at_utc,/(?:Z|[+-]\d{2}:\d{2})$/);
 assert.equal(A.parse(snapshot,generation).length,snapshot.previews.length);
}
checkPublished(feed);
checkPublished({...feed,refreshed_at_utc:null,previews:[]});
assert.throws(()=>checkPublished({...feed,refreshed_at_utc:null}));
assert.throws(()=>checkPublished({...feed,previews:[row,row]}));
checkPublished(JSON.parse(fs.readFileSync("application-reference.json","utf8")));
const page=fs.readFileSync("index.html","utf8");
assert.ok(page.includes("...applicationRows.filter(x=>window.JamaicaApplicationReference.eligible(x,now))"));
assert.ok(page.includes("application-detail.html?id="));
assert.ok(page.includes("APPLICATION_PRICE_AND_FILTERS"));
const detail=fs.readFileSync("application-detail.html","utf8");
assert.ok(detail.includes("T.isTwoAdults(rooms)")&&detail.includes("R.eligible(selected)"));
assert.ok(!detail.includes("/v1/")&&!detail.includes("checkout.html"));
console.log("JAMAICA_V53_COMBINED_REFERENCE_POLICY_PASS");


const an={...row,id:"an_"+"b".repeat(24),status:"ANEX_RECALCULATED_PRICE_REFERENCE_ONLY",price_source:"ANEX_AGENT_RECALCULATION",
 evidence:{evidence_type:"AUTHORIZED_LIVE_OPERATOR_RESPONSE",synthetic:false,observed_at_utc:stamp,
 flight_filter_verified:true,no_stop_sale_filter_verified:true,cheapest_eligible_selected:true,outbound_transfer_confirmed:true,return_transfer_confirmed:true,recalculated_total_observed:true,mandatory_fees_included:true,same_itinerary_verified:true}};
const af={schema:"jamaica.anex-reference-catalog.v1",source_verified:true,publication_approved:true,bookable:false,quote_verified:false,refreshed_at_utc:stamp,previews:[an]};
assert.equal(A.parseAnex(af,now).length,1);
assert.equal(A.parse({...feed,previews:[an]},now).length,0);
assert.equal(A.parseAnex({...af,previews:[row]},now).length,0);
for(const patch of [{source_verified:false},{publication_approved:false},{bookable:true},{previews:[an,an]}])assert.equal(A.parseAnex({...af,...patch},now).length,0);
for(const key of ["flight_filter_verified","no_stop_sale_filter_verified","cheapest_eligible_selected","outbound_transfer_confirmed","return_transfer_confirmed","recalculated_total_observed","mandatory_fees_included","same_itinerary_verified"])assert.equal(A.eligible({...an,evidence:{...an.evidence,[key]:false}},now),false);
assert.equal(A.eligible({...an,evidence:{...an.evidence,synthetic:true}},now),false);
assert.equal(A.eligible({...an,price_reference_party:"FAMILY"},now),false);
assert.equal(A.eligible({...an,country:"Вьетнам",nights:60},now),false);
assert.equal(A.eligible(an,now+900001),false);
const current=JSON.parse(fs.readFileSync("anex-reference.json","utf8"));
assert.equal(current.bookable,false);
assert.equal(current.quote_verified,false);
if(current.publication_approved!==true||current.source_verified!==true)assert.deepEqual(current.previews,[]);
else assert.equal(A.parseAnex(current,Date.parse(current.refreshed_at_utc)).length,current.previews.length);
const originalFetch=globalThis.fetch;
let urls=[];
try{
 globalThis.fetch=async u=>{urls.push(u);return {ok:true,json:async()=>af};};
 assert.equal((await A.load()).length,1);
 assert.deepEqual(urls,["./anex-reference.json"]);
}finally{globalThis.fetch=originalFetch;}
console.log("JAMAICA_S03_ANEX_REFERENCE_POLICY_PASS");
