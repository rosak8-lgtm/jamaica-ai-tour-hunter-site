/* Non-commercial read-only source scanning coverage, NEVER an offer.
 * Supports old source-feed country stats and strict-public feed metadata.
 * Does not create preview IDs, prices, flight statuses or tour cards. */
(function(root){
"use strict";
const maxCountries=120,maxMonths=24;
function parse(feed,now=Date.now()){
 if(!Number.isFinite(now)||!feed||typeof feed!=="object"||feed.schema!=="jamaica.tour-previews.v1")
  return [];
 const irkutskToday=new Date(now+8*3600000).toISOString().slice(0,10);
 const list=feed.search_coverage&&Array.isArray(feed.search_coverage.countries)
   ?feed.search_coverage.countries:feed.countries_status;
 if(Array.isArray(list)&&list.length>maxCountries)return [];
 const unique=new Map();
 for(const item of (Array.isArray(list)?list:[])){
  if(!item||typeof item!=="object"||
     typeof item.country!=="string"||
     item.country.length<2||item.country.length>80||/[<>{}\x00-\x1f]/.test(item.country))
   continue;
  const count=item.source_rows_observed??item.previews;
  if(!Number.isSafeInteger(count)||count<=0||count>60000)continue;
  const months=(Array.isArray(item.sampled_departure_months)?
     item.sampled_departure_months:[]).filter(x=>
        typeof x==="string"&&/^20\d{2}-(0[1-9]|1[0-2])$/.test(x))
      .slice(0,maxMonths);
  if(unique.has(item.country))return [];
  unique.set(item.country,{
   country:item.country,source_rows_observed:count,
   sampled_departure_months:[...new Set(months)].sort()
  });
 }
 const hints=feed.source_calendar_hints;
 if(hints?.classification==="SOURCE_CALENDAR_ONLY_NOT_OFFERS"&&hints.origin==="Иркутск"&&Array.isArray(hints.countries)&&hints.countries.length<=30){
  for(const item of hints.countries){
   const age=now-Date.parse(item?.observed_at_utc);
   if(typeof item?.country!=="string"||item.country.length<2||item.country.length>80||/[<>{}\x00-\x1f]/.test(item.country)||!Number.isFinite(age)||age<0||age>7200000||!Array.isArray(item.dates)||item.dates.length>367)continue;
   const dates=item.dates.filter(r=>r&&typeof r.date==="string"&&/^20\d{2}-\d{2}-\d{2}$/.test(r.date)&&r.date>irkutskToday&&Number.isFinite(Date.parse(r.date+"T00:00:00Z"))&&new Date(r.date+"T00:00:00Z").toISOString().slice(0,10)===r.date&&Array.isArray(r.nights)&&r.nights.length>0&&r.nights.every(n=>Number.isInteger(n)&&n>=3&&n<=180));
   if(!dates.length)continue;
   const prev=unique.get(item.country);
   unique.set(item.country,{country:item.country,source_rows_observed:prev?.source_rows_observed||0,sampled_departure_months:[...new Set([...(prev?.sampled_departure_months||[]),...dates.map(d=>d.date.slice(0,7))])].sort(),calendar_dates:dates,calendar_only:!prev,calendar_observed_at_utc:item.observed_at_utc});
  }
 }
 const priority=new Map([["Таиланд",0],["Китай",1],["Вьетнам",2]]);
 return [...unique.values()].sort((a,b)=>
  (priority.get(a.country)??99)-(priority.get(b.country)??99)||
  a.country.localeCompare(b.country,"ru"));
}
root.JamaicaSourceCoverage=Object.freeze({parse});
})(typeof window!=="undefined"?window:globalThis);
