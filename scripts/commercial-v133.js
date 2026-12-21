/* V133 marketplace projection. Inputs must already pass existing publication gates. */
(function(root){
"use strict";
const day=86400000;
function key(r){
 const ns=/^pg_/.test(r.id||"")?"pg":"bg";
 return JSON.stringify([ns,r.country,r.resort||"",String(r.hotel_id||r.hotel).trim().toLocaleLowerCase("ru")]);
}
function group(rows){
 const out=new Map();
 for(const r of rows){const k=key(r);if(!out.has(k))out.set(k,{representative:r,rows:[]});out.get(k).rows.push(r);}
 return [...out.values()];
}
function minimum(rows,priceOf){
 let best=null,amount=null;
 for(const r of rows){const p=priceOf(r);if(Number.isSafeInteger(p)&&p>0&&(amount===null||p<amount)){best=r;amount=p;}}
 return {row:best,amount};
}
function calendar(rows,priceOf){
 const dates=new Map();
 for(const r of rows){if(!/^\d{4}-\d{2}-\d{2}$/.test(r.depart_date||""))continue;
 if(!dates.has(r.depart_date))dates.set(r.depart_date,[]);
 dates.get(r.depart_date).push(r);}
 return [...dates].sort(([a],[b])=>a.localeCompare(b)).map(([date,rs])=>({date,count:rs.length,hotels:group(rs).length,nights:[...new Set(rs.map(r=>r.nights))].sort((a,b)=>a-b),min:minimum(rs,priceOf).amount}));
}
function nightlyCompare(a,b){
 const av=a.amount/a.row.nights,bv=b.amount/b.row.nights;
 return av-bv||b.row.nights-a.row.nights||a.amount-b.amount;
}
function bestNightly(rows,priceOf){
 let best=null;
 for(const row of rows){
  const amount=priceOf(row);
  if(!Number.isSafeInteger(amount)||amount<=0||!Number.isInteger(row.nights)||row.nights<1||row.nights>180)continue;
  const item={row,amount};if(!best||nightlyCompare(item,best)<0)best=item;
 }
 return best||{row:null,amount:null};
}
function shelves(rows,origin,priceOf,now=Date.now()){
 const city=String(origin||"").trim().toLocaleLowerCase("ru");
 const today=new Date(now).toISOString().slice(0,10),end=new Date(now+7*day).toISOString().slice(0,10);
 const local=rows.filter(r=>String(r.origin||"").trim().toLocaleLowerCase("ru")===city&&r.depart_date>=today&&Number.isSafeInteger(priceOf(r))&&priceOf(r)>0);
 const pick=(rs,nightly=false)=>{
  const compare=nightly?nightlyCompare:(a,b)=>a.amount-b.amount;
  const byCountry=new Map();
  for(const g of group(rs)){
   const {row,amount}=nightly?bestNightly(g.rows,priceOf):minimum(g.rows,priceOf);
   if(!row)continue;
   if(!byCountry.has(row.country))byCountry.set(row.country,[]);
   byCountry.get(row.country).push({row,amount});
  }
  for(const list of byCountry.values())list.sort(compare);
  const lists=[...byCountry.values()].sort((a,b)=>compare(a[0],b[0]));
  const chosen=[];for(let i=0;chosen.length<8&&lists.some(l=>l.length>i);i++)for(const l of lists){if(l[i]&&chosen.length<8)chosen.push(l[i]);}
  return chosen;
 };
 return {near:pick(local.filter(r=>r.depart_date<=end)),value:pick(local,true),long:pick(local.filter(r=>r.nights>=10),true)};
}
// Input rows must pass the publication gate before reaching this projection.
function durationCounts(rows,{origin="",country="",from="",to=""}={}){
 const norm=s=>String(s??"").trim().toLocaleLowerCase("ru");
 const city=norm(origin),dest=norm(country),counts=new Map();
 for(const r of rows){
  if(!r||!Number.isInteger(r.nights)||r.nights<3||r.nights>180||
     !/^\d{4}-\d{2}-\d{2}$/.test(r.depart_date||""))continue;
  if((city&&norm(r.origin)!==city)||(dest&&norm(r.country)!==dest)||
     (from&&r.depart_date<from)||(to&&r.depart_date>to))continue;
  counts.set(r.nights,(counts.get(r.nights)||0)+1);
 }
 return counts;
}
function stars(raw){
 if(typeof raw==="number"&&Number.isInteger(raw)&&raw>=1&&raw<=5)return raw;
 if(typeof raw!=="string")return null;
 const m=raw.trim().match(/^([1-5])(?:\s*(?:\*|★|зв[её]зд(?:а|ы)?))?$/i);return m?Number(m[1]):null;
}
function hotelFilter(rows,{country="",resort="",star="",query=""}={}){
 const norm=s=>String(s??"").trim().toLocaleLowerCase("ru");
 return rows.filter(r=>(!country||norm(r.country)===norm(country))&&(!resort||norm(r.resort)===norm(resort))&&(!star||stars(r.stars)===Number(star))&&(!query||norm([r.name,r.country,r.resort].join(" ")).includes(norm(query))));
}
root.JamaicaCommercial=Object.freeze({key,group,minimum,calendar,shelves,durationCounts,stars,hotelFilter});
})(typeof window!=="undefined"?window:globalThis);
