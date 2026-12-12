import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";
const ctx={};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("scripts/source-coverage.js","utf8"),ctx);
const parse=ctx.JamaicaSourceCoverage.parse;
const old={schema:"jamaica.tour-previews.v1",previews:[],
 countries_status:[
  {country:"Вьетнам",previews:33,sampled_departure_months:["2026-12","2027-01"]},
  {country:"Таиланд",previews:18,sampled_departure_months:["2026-12","bogus"]},
  {country:"Китай",previews:0},
  {country:"Мальдивы",previews:3}
 ]};
assert.deepEqual(Array.from(parse(old),x=>x.country),
 ["Таиланд","Вьетнам","Мальдивы"]);
assert.equal(parse(old)[0].source_rows_observed,18);
assert.deepEqual(Array.from(parse(old)[1].sampled_departure_months),
 ["2026-12","2027-01"]);
const strict={schema:"jamaica.tour-previews.v1",previews:[],
 publication_rule:"BG_ROUTE_FIRST_BEST_PRICE_BOTH_GREEN_V1",
 search_coverage:{classification:"SOURCE_SCAN_ONLY_NOT_OFFERS",countries:[
 {country:"Таиланд",source_rows_observed:500,sampled_departure_months:["2026-12","2027-01"]},
 {country:"Китай",source_rows_observed:300,sampled_departure_months:["2027-02"]}
 ]},
 countries_status:[{country:"Таиланд",previews:0},{country:"Китай",previews:0}]};
assert.deepEqual(Array.from(parse(strict),x=>x.country),["Таиланд","Китай"],
 "Strict zero-card publication must retain actual search geography");
assert.equal(parse(strict)[0].source_rows_observed,500);
for(const bad of [
 null,{}, {...old,countries_status:new Array(121).fill({country:"Китай",previews:1})},
 {...old,countries_status:[{country:"<script>",previews:4}]},
 {...old,countries_status:[{country:"Таиланд",previews:1},{country:"Таиланд",previews:1}]},
])assert.equal(parse(bad).length,0);
const index=fs.readFileSync("index.html","utf8");
const css=fs.readFileSync("assets/jamaica-search-ui.css","utf8");
assert.ok(index.includes('id="sourceSearchCoverage"')&&
 index.includes("JamaicaSourceCoverage.parse(data)")&&
 index.includes('renderSourceScanCoverage();')&&
 index.includes('checked disabled aria-label="Обязательное условие'),
 "Actual source geography should appear only as non-commercial metadata, never a tour");
assert.ok(index.includes('id="sourceSearchCountryChips"')&&
 index.includes('class="offerCards" id="previewCards"')&&
 index.includes('let list=verifiedRows().filter(x=>')&&
 !index.includes('let list=previewRecords.filter(x=>'),
 "Preview cards must remain protected by visual policy");
assert.ok(css.includes(".sourceSearchCoverage")&&
 css.includes(".sourceSearchChip")&&
 css.includes("@media(max-width:580px)"),
 "Scanning geography must have an accessible mobile experience");
assert.ok(index.includes('const counts=window.JamaicaCountryOffers.countryCounts(verifiedRows(),$("departure").value.trim())')&&
 index.includes('counts.get(item.country)||0')&&index.includes('"в поиске"'),
 "Coverage chips must distinguish actual city-specific verified tours from source-only search directions");
console.log("JAMAICA_NONCOMMERCIAL_SEARCH_COVERAGE_WITH_ZERO_VERIFIED_TOURS_PASS");

const now=new Date();
const future=new Date(Date.now()+86400000*8).toISOString().slice(0,10);
const hinted={...strict,source_calendar_hints:{classification:"SOURCE_CALENDAR_ONLY_NOT_OFFERS",origin:"Иркутск",countries:[{country:"Индия",observed_at_utc:now.toISOString(),dates:[{date:future,nights:[5,7]}]}]}};
const india=parse(hinted).find(x=>x.country==="Индия");
assert.equal(india.calendar_only,true);assert.equal(india.source_rows_observed,0);
assert.equal(india.calendar_dates[0].nights[0],5);
hinted.source_calendar_hints.countries[0].observed_at_utc=new Date(Date.now()-3*3600000).toISOString();
assert.ok(!parse(hinted).some(x=>x.country==="Индия"));
console.log("JAMAICA_S15_CALENDAR_ONLY_PASS");

assert.ok(index.includes('for(const d of dates)')&&index.includes('Дата вылета по календарю источника')&&!index.includes('(entry?.calendar_dates||[]).slice(0,12)'),"All admitted source dates must be selectable");
assert.ok(index.includes('selectedNights.clear();for(const n of d.nights)selectedNights.add(n);'),"Source calendar selection must apply admitted durations");
console.log("JAMAICA_S16_CALENDAR_SELECTION_PASS");

const clock=Date.parse("2026-12-07T16:30:00Z"); // Dec 8 in Irkutsk
const calendarOnly={schema:"jamaica.tour-previews.v1",source_calendar_hints:{
 classification:"SOURCE_CALENDAR_ONLY_NOT_OFFERS",origin:"Иркутск",countries:[
 {country:"Индия",observed_at_utc:new Date(clock).toISOString(),dates:[
  {date:"2026-12-08",nights:[5]},{date:"2026-12-09",nights:[7]},
  {date:"2027-02-30",nights:[8]}]}]}};
assert.deepEqual(Array.from(parse(calendarOnly,clock)[0].calendar_dates,r=>r.date),["2026-12-09"]);
assert.equal(parse(calendarOnly,clock+7200001).length,0);
const mixed={...calendarOnly,search_coverage:{countries:[{country:"Индия",source_rows_observed:8,sampled_departure_months:["2026-12"]}]}};
assert.equal(parse(mixed,clock)[0].calendar_dates.length,1);
assert.equal(parse(mixed,clock+7200001)[0].calendar_dates,undefined);
assert.ok(index.includes("let changed=refreshSourceCoverage(now)")&&index.includes("item.calendar_dates?.length?"),"Open tabs expire calendars and distinguish calendar-only metadata from current offers");
console.log("JAMAICA_S21_BG_CALENDAR_FRESHNESS_PASS");

vm.runInContext(fs.readFileSync("scripts/public-visual-policy.js","utf8"),ctx);
const policy=ctx.JamaicaPublicVisualPolicy;
const id="p_"+"a".repeat(24),time=Date.parse("2026-12-07T18:00:00Z");
let testClock=time,reads=0;
const row={id,status:"REFERENCE_PRICE_LIST_ONLY",bookable:false,quote_verified:false,
 availability_verified:false,flight_verified:false,depart_date:"2027-01-04"};
const proofs=new Map([[id,{preview_id:id,route_best_price_seen:true,both_green_planes_seen:true,
 bookable:false,quote_verified:false,observed_at_utc:new Date(time).toISOString()}]]);
const scoped=policy.createRenderSnapshot(()=>{reads++;return policy.filter([row],proofs,testClock);});
scoped.run(()=>{
 for(let i=0;i<20;i++)assert.equal(scoped.rows().length,1);
 scoped.rows().pop();assert.equal(scoped.rows().length,1);
 scoped.run(()=>assert.equal(scoped.rows().length,1));
});
assert.equal(reads,1);
testClock=time+900001;
assert.equal(scoped.rows().length,0);
assert.equal(reads,2);
assert.throws(()=>scoped.run(()=>{throw Error("render failed");}),/render failed/);
testClock=time;proofs.clear();
assert.equal(scoped.rows().length,0);
assert.equal(reads,4);
assert.ok(index.includes("renderSnapshot.run(()=>renderTourPreviewsBody(reset))"));
console.log("JAMAICA_S23_RENDER_SNAPSHOT_PASS");
