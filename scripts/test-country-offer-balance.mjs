import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";

const src=fs.readFileSync("scripts/country-offer-balance.js","utf8");
new vm.Script(src,{filename:"country-offer-balance.js"});
const context={window:{}};
vm.runInNewContext(src,context);
const {countryCounts,compareCountries,interleaveCountries}
  =context.window.JamaicaCountryOffers;
const make=(country,i,origin="Иркутск")=>({country,id:i,origin,
  depart_date:"2027-01-01",price_reference_rub:70000+i});
const countries=["Албания","Азербайджан","Болгария","Греция","Япония",
 "Филиппины","Камбоджа","Индонезия","Мальдивы","Куба","Египет",
 "Абхазия","Австрия","Бразилия","Индия","Италия","Мексика",
 "Оман","ОАЭ","Россия","Сейшелы","Турция","Узбекистан","Сингапур",
 "Испания","Шри-Ланка","Малайзия","Катар","Сербия","Тунис",
 "Таиланд","Китай","Вьетнам","Фиджи"];
const source=countries.flatMap((country,index)=>[
 make(country,index*10),make(country,index*10+1)]);
// Neither 200 very cheap Thai rows nor alphabetic country names may bury
// real Vietnam, China, or other destinations in the first 30 cards.
source.unshift(...Array.from({length:200},(_,i)=>make("Таиланд",1000+i)));
const before=source.map(x=>x.id);
const result=interleaveCountries(source);
assert.equal(result.length,source.length);
assert.deepEqual(Array.from(result.slice(0,3),x=>x.country),
 ["Таиланд","Китай","Вьетнам"]);
assert.equal(new Set(result.slice(0,30).map(x=>x.country)).size,30,
 "First 30 displayed tours must include 30 different source-backed countries");
assert.equal(new Set(result.slice(0,countries.length).map(x=>x.country)).size,
 countries.length,
 "All verified countries must appear before a country repeats");
assert.deepEqual(source.map(x=>x.id),before,"Never mutate supplier catalog");
assert.deepEqual(new Set(result.map(x=>x.id)),new Set(before),
 "Never lose or invent supplier rows");
assert.equal(result.filter(x=>x.country==="Таиланд").length,202);
const counts=countryCounts(source," иркутск ");
assert.equal(counts.get("Таиланд"),202);
assert.equal(counts.get("Китай"),2);
assert.equal(counts.size,countries.length);
const mixed=[...source,make("Китай",9999,"Москва")];
assert.equal(countryCounts(mixed,"Иркутск").get("Китай"),2,
 "Don't advertise another departure city in current filters");
assert.equal(countryCounts(mixed,"МОСКВА").size,1);
assert.equal(countryCounts(mixed,"Москва").get("Китай"),1);
assert.equal(countryCounts(mixed,"Нет такого города").size,0);
assert.equal(compareCountries("Таиланд","Китай")<0,true);
assert.equal(compareCountries("Китай","Вьетнам")<0,true);
assert.equal(compareCountries("Вьетнам","Абхазия")<0,true);
assert.equal(interleaveCountries([]).length,0);
assert.equal(countryCounts(null,"Иркутск").size,0);
console.log("JAMAICA_COUNTRY_BALANCED_RESULTS_ALL_COUNTRIES_PASS");

vm.runInNewContext(fs.readFileSync("scripts/marketplace-v130.js","utf8"),context);
const trips = countries.map((country,i)=>({
  id:String(i),country,origin:"Иркутск",depart_date:"2026-12-05",nights:7,price:120000
}));
trips.push({...trips[0],id:"later",depart_date:"2026-12-19",nights:11,price:93000},
           {...trips[0],id:"earlier",depart_date:"2026-12-17",nights:8,price:93000},
           {...trips[0],id:"othercity",origin:"Москва",price:50000});
const now=Date.parse("2026-12-01T10:00:00Z");
const groups=context.window.JamaicaMarketplace.summary(trips,"Иркутск",r=>r.price,now);
assert.equal(groups.length,countries.length);
assert.deepEqual({...groups[0].cheapest},{price:93000,date:"2026-12-17",nights:8});
assert.deepEqual({...groups[0].nearCheapest},{price:120000,date:"2026-12-05",nights:7});
const blank=context.window.JamaicaMarketplace.summary(trips,"Иркутск",()=>null,now);
assert.ok(blank.every(g=>g.cheapest===null && g.nearCheapest===null));
const page=fs.readFileSync("index.html","utf8");
const render=page.slice(page.indexOf("function renderMarketplace()"),page.indexOf("function renderTourPreviews("));
function element(){return {children:[],append(...nodes){this.children.push(...nodes);},
 replaceChildren(...nodes){this.children=nodes;},addEventListener(){}};}
const nodes=new Map();
const get=id=>{if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);};
get("departure").value="Иркутск";
vm.runInNewContext(render+"\nrenderMarketplace()",{
 window:context.window,Date:class extends Date{static now(){return now;}},
 $:get,Travelers:{isTwoAdults:()=>true},travelerUI:{current:()=>({})},verifiedRows:()=>trips,
 referencePrice:r=>r.price,renderCommercialShelves(){},el:(tag,cls,text)=>({...element(),text}),
 document:{createDocumentFragment:element}, previewsLoaded:true
});
for(const id of ["marketCountries","marketNearCountries"]){
 const tiles=get(id).children[0].children;
 assert.equal(tiles.length,countries.length);
 const first=tiles.find(x=>x.children[0].text===countries[0]);
 const phrase=id==="marketCountries"?"Вылет 17.12.2026 · 8 ноч.":"Вылет 05.12.2026 · 7 ноч.";
 assert.ok(first.children.some(x=>x.text===phrase));
}
console.log("JAMAICA_COUNTRY_TILE_EXACT_TRIP_AND_ALL_DESTINATIONS_PASS");
