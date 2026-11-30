/* JAMAICA V130: summarize only rows accepted by the existing publication gate.
 * No synthetic prices, availability, discounts, or cross-party extrapolation. */
(function(root){
"use strict";
const DAY=86400000;
function betterTrip(current, price, row){
 if(!Number.isSafeInteger(price)||price<=0)return current;
 if(current && (current.price<price || (current.price===price &&
    (current.date<row.depart_date || (current.date===row.depart_date && current.nights<=row.nights)))))return current;
 return {price,date:row.depart_date,nights:row.nights};
}
function summary(rows,origin,priceOf,now=Date.now()){
 if(!Array.isArray(rows)||typeof priceOf!=="function"||!Number.isFinite(now))return [];
 const groups=new Map(),seen=new Set();
 const city=String(origin||"").trim().toLocaleLowerCase("ru");
 const today=new Date(now).toISOString().slice(0,10);
 const end=new Date(now+7*DAY).toISOString().slice(0,10);
 for(const r of rows){
  if(!r||typeof r.origin!=="string"||r.origin.trim().toLocaleLowerCase("ru")!==city||
     typeof r.country!=="string"||!r.country.trim()||typeof r.id!=="string"||seen.has(r.id)||
     !/^\d{4}-\d{2}-\d{2}$/.test(r.depart_date||"")||r.depart_date<today||
     !Number.isInteger(r.nights)||r.nights<3||r.nights>180)continue;
  seen.add(r.id);
  let g=groups.get(r.country);
  if(!g){g={country:r.country,count:0,dates:new Set(),nights:new Set(),cheapest:null,nearCount:0,nearCheapest:null};groups.set(r.country,g);}
  g.count++;g.dates.add(r.depart_date);g.nights.add(r.nights);
  const price=priceOf(r);
  g.cheapest=betterTrip(g.cheapest,price,r);
  if(r.depart_date<=end){
   g.nearCount++;
   g.nearCheapest=betterTrip(g.nearCheapest,price,r);
  }
 }
 return [...groups.values()].map(g=>({...g,minPrice:g.cheapest?.price??null,nearMin:g.nearCheapest?.price??null,dates:[...g.dates].sort(),nights:[...g.nights].sort((a,b)=>a-b)}))
  .sort((a,b)=>(a.minPrice??Infinity)-(b.minPrice??Infinity)||b.count-a.count||a.country.localeCompare(b.country,"ru"));
}
function needsPairRetry(rows,proofs,now=Date.now()){
 if(!Array.isArray(rows)||!proofs||typeof proofs.get!=="function"||!Number.isFinite(now))return false;
 const candidates=rows.filter(r=>r&&r.status==="REFERENCE_PRICE_LIST_ONLY");
 // A wholly empty sidecar may be a transient publication race. The caller
 // limits the recovery to two retries of public files, never supplier calls.
 if(!proofs.size)return candidates.length>0;
 return candidates.some(r=>{
  if(r.price_source!=="BG_EXACT_SELECTED_GREEN_BROWSER")return false;
  const receipt=proofs.get(r.id);
  if(receipt)return r.price_observed_at_utc!==receipt.observed_at_utc;
  const age=now-Date.parse(r.price_observed_at_utc||"");
  return Number.isFinite(age)&&age>=-60000&&age<=900000;
 });
}
root.JamaicaMarketplace=Object.freeze({summary,needsPairRetry});
})(typeof window!=="undefined"?window:globalThis);
