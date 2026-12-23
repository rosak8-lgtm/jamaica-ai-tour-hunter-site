import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";
const src=fs.readFileSync("scripts/month-offer-filters.js","utf8");
new vm.Script(src);
const ctx={window:{}};vm.runInNewContext(src,ctx);
const {range,activeMonth,monthsFor,observedMonthsFor}=ctx.window.JamaicaMonths;
assert.equal(range("2026-12").from,"2026-12-01");
assert.equal(range("2026-12").to,"2026-12-31");
assert.equal(range("2027-02").to,"2027-02-28");
assert.equal(range("2028-02").to,"2028-02-29");
assert.equal(range("2099-12").to,"2099-12-31");
for(const x of ["1999-12","2027-13","2027-00","2027-2","2077-04-x",null]){
 assert.equal(range(x),null);
}
assert.equal(activeMonth("2026-12-01","2026-12-31"),"2026-12");
assert.equal(activeMonth("2027-02-01","2027-02-28"),"2027-02");
assert.equal(activeMonth("2027-01-10","2027-01-31"),null,
 "Custom date windows are not whole-month filters");
assert.equal(activeMonth("2027-01-01","2027-02-28"),null);
const row=(country,date,origin="Иркутск")=>({
 country,origin,depart_date:date,bookable:false});
const data=[
 row("Таиланд","2026-12-01"),
 row("Таиланд","2026-12-24"),
 row("Таиланд","2027-01-05"),
 row("Китай","2027-01-20"),
 row("Вьетнам","2027-02-12"),
 row("Вьетнам","2027-03-14"),
 row("Вьетнам","2027-03-22","Москва"),
 row("Китай","2026-11-10"),
 row("Таиланд","2027-02-30"),
 row("Филиппины","2027-12-99"),
];
const all=monthsFor(data,{origin:"иркутск",today:"2026-11-23"});
assert.deepEqual(Array.from(all.keys()),
 ["2026-12","2027-01","2027-02","2027-03"]);
assert.equal(all.get("2026-12"),2);
assert.equal(all.get("2027-01"),2);
assert.equal(all.get("2027-02"),1);
assert.equal(all.get("2027-03"),1);
const filtered=monthsFor(data,{
 origin:"ИРКУТСК",country:"таиланд",today:"2026-11-23"});
assert.deepEqual(Array.from(filtered,([month,count])=>[month,count]),
 [["2026-12",2],["2027-01",1]]);
assert.equal(monthsFor(data,{
 origin:"Новосибирск",today:"2026-11-23"}).size,0);
assert.equal(monthsFor(data,{origin:"Москва",today:"2026-11-23"}).get("2027-03"),1);
assert.equal(monthsFor(data,{origin:"Иркутск",country:"Япония"}).size,0);
assert.equal(monthsFor(null,{origin:"Иркутск"}).size,0);
// V101: no supplier claims from source metadata; never transfer another city's calendar.
const coverage=[{country:"Таиланд",sampled_departure_months:["2026-10","2026-12","2027-01","2027-13","2027-01"]},
 {country:"Китай",sampled_departure_months:["2027-02"]},{country:"Вьетнам",sampled_departure_months:null}];
const observed=(q)=>Array.from(observedMonthsFor(coverage,q));
assert.deepEqual(observed({origin:"Иркутск",today:"2026-11-27"}),["2026-12","2027-01","2027-02"]);
assert.deepEqual(observed({origin:"ИРКУТСК",country:"таиланд",today:"2026-11-27"}),["2026-12","2027-01"]);
assert.deepEqual(observed({origin:"Новосибирск",today:"2026-11-27"}),[]);
assert.deepEqual(observed({origin:"Иркутск",country:"Египет",today:"2026-11-27"}),[]);
assert.deepEqual(observed({origin:"Иркутск",country:"Вьетнам",today:"2026-11-27"}),[]);
assert.deepEqual(Array.from(observedMonthsFor(null,{origin:"Иркутск"})),[]);
assert.deepEqual(observed({origin:"Иркутск",today:"2027-01-31"}),["2027-01","2027-02"]);
assert.equal(coverage[0].sampled_departure_months.length,5);
const page=fs.readFileSync("index.html","utf8");
const css=fs.readFileSync("assets/jamaica-search-ui.css","utf8");
assert.ok(page.includes('id="quickMonths"')&&
 page.includes('./scripts/month-offer-filters.js')&&
 page.includes('renderMonthShortcuts()')&&
 page.includes('const dates=month?futureMonthRange(month):null')&&
 page.includes('if(month&&!dates)return;')&&
 page.includes('form.requestSubmit()'),
 "Month choices must be wired to the real search");
assert.ok(css.includes('.quickMonthChip[aria-pressed="true"]')&&
 css.includes('.quickMonthChips{display:flex'),
 "Month chips must be accessible and mobile scrollable");
assert.ok(page.includes('id="observedMonthChoices"')&&page.includes('months.filter(month=>!fresh.has(month))')&&
 page.includes('Это фильтр каталога, не заявка оператору')&&page.includes('dateOptions.length.toLocaleString("ru-RU")'));
console.log("JAMAICA_REAL_PUBLISHED_MONTH_SHORTCUTS_PASS");
console.log("JAMAICA_V101_OBSERVED_CALENDAR_PASS");

 // Reproduce a customer selecting dates earlier than today's UTC date.
 const start=page.indexOf("// Keep the date inputs aligned"),end=page.indexOf("const directHotelSearch=",start);
 assert.ok(start>=0&&end>start);
 let clock="2026-12-23T13:58:18Z";
 class FixedDate extends Date{constructor(...args){super(...(args.length?args:[clock]))}}
 const inputs={dateFrom:{value:"",min:"",addEventListener(){}},dateTo:{value:"",min:"",addEventListener(){}},searchDateNotice:{textContent:""}};
 const datesCtx=vm.createContext({window:ctx.window,Date:FixedDate,$:id=>inputs[id]});
 vm.runInContext(page.slice(start,end),datesCtx);
 const evaluate=source=>vm.runInContext(source,datesCtx);
 assert.equal(inputs.dateFrom.min,"2026-12-23");
 assert.equal(inputs.dateTo.min,"2026-12-23");
 inputs.dateFrom.value="2026-12-11";inputs.dateTo.value="2026-12-23";
 assert.equal(evaluate("refreshDateBounds()"),false);
 assert.match(inputs.searchDateNotice.textContent,/Прошедшие даты/);
 assert.equal(evaluate('JSON.stringify(futureMonthRange("2026-12"))'),'{"from":"2026-12-23","to":"2026-12-31"}');
 assert.equal(evaluate('activeSearchMonth("2026-12-23","2026-12-31")'),"2026-12");
 assert.equal(evaluate('futureMonthRange("2026-11")'),null);
 assert.equal(evaluate('JSON.stringify(futureMonthRange("2027-01"))'),'{"from":"2027-01-01","to":"2027-01-31"}');
 inputs.dateFrom.value="2027-01-20";inputs.dateTo.value="2027-01-10";assert.equal(evaluate("refreshDateBounds()"),false);
 inputs.dateFrom.value="2027-01-10";inputs.dateTo.value="2027-01-20";assert.equal(evaluate("refreshDateBounds()"),true);assert.equal(inputs.dateTo.min,"2027-01-10");
 inputs.dateFrom.value="";inputs.dateTo.value="";assert.equal(evaluate("refreshDateBounds()"),true);
 clock="2026-12-24T00:00:01Z";inputs.dateFrom.value="2026-12-23";assert.equal(evaluate("refreshDateBounds()"),false);
 assert.match(page,/const datesValid=refreshDateBounds\(\);\s*if\(!datesValid\|\|!travelerUI.commit\(\)\|\|!form.reportValidity\(\)\)/);
 console.log("JAMAICA_EXPIRED_DATE_ADMISSION_GUARD_PASS");
