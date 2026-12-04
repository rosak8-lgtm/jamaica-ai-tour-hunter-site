/* Offline JS acceptance: no passwords/DOBs sent from static site, no checkout. */
import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";

const html=fs.readFileSync("quote.html","utf8");
const inline=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]).at(-1);
assert.ok(inline?.includes("/v1/party-price-checks"));
const previewId="p_"+"a".repeat(24);
const depart=new Date(Date.now()+21*86400000).toISOString().slice(0,10);

function element(){
 const flags=new Set(["hide"]);
 return {
  disabled:true, checked:false,textContent:"",value:"",focus(){},select(){},
  listeners:{},
  classList:{
   add:c=>flags.add(c),
   remove:c=>flags.delete(c),
   contains:c=>flags.has(c),
  },
  addEventListener(name,fn){this.listeners[name]=fn;},
 };
}
function setup(rooms,config,priceReply,proofOK=true){
 const els=Object.fromEntries([
  "quoteNotice","hotelTitle","tripSummary","checkQuote","quoteResult",
  "catalogPricePanel","catalogPrice","catalogPriceStatus","refreshCatalogPrice","onRequestTerms",
  "quotedPrice","quotedTerms","contractButton","onRequestAccept",
  "priceOnlyResult","priceOnlyValue","priceOnlyTerms",
  "saveSelectionPanel","selectionText","copySelection","selectionCopyStatus",
 ].map(x=>[x,element()]));
 const requests=[],copied=[];
 const T={
  fromQuery:()=>rooms,
  totals:()=>({adults:rooms.reduce((n,r)=>n+r.adults,0),
               children:rooms.reduce((n,r)=>n+r.child_ages.length,0)}),
  isTwoAdults:rs=>rs.length===1&&rs[0].adults===2&&rs[0].child_ages.length===0,
  label:()=>rooms.length+" номеров",
  description:()=>rooms.map(r=>r.adults+"+"+r.child_ages.join(",")).join("|"),
 };
 const observed=new Date().toISOString();
 const preview={status:"REFERENCE_PRICE_LIST_ONLY",flight_verified:false,price_observed_at_utc:observed,
  price_reference_rub:100707,price_reference_party:"TWO_ADULTS",price_source:"BG_EXACT_SELECTED_GREEN_BROWSER",id:previewId,bookable:false,quote_verified:false,
  availability_verified:false,hotel:"TEST HOTEL",country:"Вьетнам",
  origin:"Иркутск",room:"STANDARD",nights:7,depart_date:depart};
 async function fetchMock(url,opts){
  requests.push({url:String(url),opts});
  if(String(url)==="./tour-previews.json")
   return {ok:true,json:async()=>({schema:"jamaica.tour-previews.v1",
                                    bookable:false,previews:[preview]})};
  if(String(url)==="./checkout-config.json")
   return {ok:true,json:async()=>config};
  return {ok:true,json:async()=>priceReply};
 }
 let currentPreview=preview;
 const location={search:"?preview="+previewId,assign:()=>{throw Error("Checkout not allowed");}};
 const proofMap=proofOK?new Map([[previewId,{
   preview_id:previewId,observed_at_utc:observed,bookable:false,quote_verified:false,route_best_price_seen:true,both_green_planes_seen:true
 }]]):new Map();
 const timers=new Map(),docListeners={};
 const ctx={window:{JamaicaTravelers:T,JamaicaCatalog:{findPreview:async()=>currentPreview},
   JamaicaVisualSelection:{TTL:900000}},
  document:{getElementById:id=>els[id],addEventListener:(k,fn)=>{docListeners[k]=fn;}},location,URL,URLSearchParams,AbortSignal,
  clearTimeout:key=>timers.delete(key),setTimeout:(fn,delay)=>{const key=Symbol();timers.set(key,{fn,delay});return key;},
  sessionStorage:{getItem:()=>("x".repeat(48))},navigator:{clipboard:{writeText:async text=>copied.push(text)}},fetch:fetchMock,Intl};
 vm.runInNewContext(fs.readFileSync("scripts/public-visual-policy.js","utf8"),ctx);
 ctx.window.JamaicaPublicVisualPolicy={...ctx.window.JamaicaPublicVisualPolicy,load:async()=>proofMap};
 vm.runInNewContext(inline,ctx,{filename:"quote.html"});
 return {els,requests,copied,preview,proofMap,timers,setCurrent:row=>{currentPreview=row;}};
}
const config={schema:"jamaica.checkout-config.v1",price_checks_enabled:true,
 private_price_api_enabled:true,auth_api_enabled:true,
 live_booking_enabled:false,payments_enabled:false,
 contract_first_enabled:false,api_base_url:"https://price.jamaica.test/api"};
const rooms=[{adults:2,child_ages:[6,12]},{adults:1,child_ages:[4]}];
function supplierReply(override={}){
 return {
  status:"PRICE_ONLY_NOT_BOOKABLE",
  source_preview_id:previewId,
  total_rub:185000,currency:"RUB",groups_requested:2,
  supplier_total_scope:"WHOLE_TOUR",supplier_price_readonly:true,
  expires_at:new Date(Date.now()+180000).toISOString(),
  quote_verified:false,availability_verified:false,flight_verified:false,
  best_price_verified:false,bookable:false,booked:false,payment_enabled:false,
  ...override,
 };
}
async function tick(){await new Promise(r=>setImmediate(r));}
{
 const notApproved=setup(
   [{adults:2,child_ages:[]}],
   {schema:"jamaica.checkout-config.v1",
    price_checks_enabled:true,private_price_api_enabled:true,
    auth_api_enabled:true,api_base_url:"https://price.jamaica.test/api"},
   {status:"PRICE_ONLY_NOT_BOOKABLE"},false);
 await tick();
 assert.equal(notApproved.els.checkQuote.disabled,true,
  "Even an enabled private pricing API must NOT unlock an unverified tour");
 assert.equal(notApproved.requests.length,0,
  "Missing route-first badge/two green flights must block raw catalog API loads");
}


{
 const v=setup(rooms,config,supplierReply());
 await tick();
 assert.equal(v.els.checkQuote.disabled,false,
   "Multiroom parties should be able to request price-only when private API is configured");
 await v.els.checkQuote.listeners.click();
 assert.equal(v.requests.length,4);
 assert.equal(v.requests[2].url,"./tour-previews.json");
 assert.equal(v.requests[3].url,"https://price.jamaica.test/api/v1/party-price-checks");
 assert.equal(v.requests[3].opts.method,"POST");
 assert.equal(v.requests[3].opts.credentials,"omit");
 const body=JSON.parse(v.requests[3].opts.body);
 assert.equal(body.preview_id,previewId);
 assert.equal(JSON.stringify(body.rooms),JSON.stringify(rooms));
 assert.deepEqual(Object.keys(body).sort(),["preview_id","rooms"]);
 assert.equal(v.els.priceOnlyResult.classList.contains("hide"),false);
 assert.match(v.els.priceOnlyValue.textContent,/185.000\s*₽ за весь состав/u);
 assert.equal(v.els.quoteResult.classList.contains("hide"),true);
 assert.equal(v.els.contractButton.disabled,true);
 assert.match(v.els.quoteNotice.textContent,/Бронь, договор и оплата не созданы/);
}
{
 const bads=[
  supplierReply({bookable:true}),
  supplierReply({quote_verified:true}),
  supplierReply({flight_verified:true}),
  supplierReply({groups_requested:1}),
  supplierReply({status:"QUOTE_READY"}),
  supplierReply({expires_at:new Date(Date.now()-1000).toISOString()}),
  supplierReply({total_rub:0}),
 ];
 for(const bad of bads){
  const v=setup(rooms,config,bad);
  await tick();
  await v.els.checkQuote.listeners.click();
  assert.equal(v.els.priceOnlyResult.classList.contains("hide"),true,
   "Never display untrusted or purchase-marked response");
  assert.equal(v.els.quoteResult.classList.contains("hide"),true);
  assert.match(v.els.quoteNotice.textContent,/Точная цена всего состава пока недоступна/);
 }
}
{
 for(const flag of ["price_checks_enabled","private_price_api_enabled","auth_api_enabled"]){
  const v=setup(rooms,{...config,[flag]:false},supplierReply());
  await tick();
  assert.equal(v.els.checkQuote.disabled,true,
   "An unconfigured private service must not get a working price button");
  assert.equal(v.requests.length,2);
 }
}
{
 const adults=[{adults:2,child_ages:[]}];
 const v=setup(adults,config,supplierReply({groups_requested:1}));
 await tick();
 assert.equal(v.els.checkQuote.disabled,false,
  "Price-only must also support two adults before live booking readiness");
 await v.els.checkQuote.listeners.click();
 assert.equal(v.els.quoteResult.classList.contains("hide"),true);
 assert.equal(v.els.priceOnlyResult.classList.contains("hide"),false);
}
console.log("JAMAICA private-only all-party price quote page: PASS");

{
 const v=setup(rooms,{schema:"jamaica.checkout-config.v1"},supplierReply());
 await tick();
 assert.equal(v.els.checkQuote.disabled,true);
 assert.equal(v.els.saveSelectionPanel.classList.contains("hide"),false);
 assert.match(v.els.selectionText.value,/Иркутск/);
 assert.match(v.els.selectionText.value,/Заявка не отправлена/);
 await v.els.copySelection.listeners.click();
 assert.equal(v.copied.length,1);
 assert.equal(v.requests.length,2);
 const invalid=setup(rooms,config,supplierReply(),false);
 await tick();
 assert.equal(invalid.els.saveSelectionPanel.classList.contains("hide"),true);
}
console.log("JAMAICA_NO_SEND_SELECTION_COPY_PASS");

{
 const v=setup([{adults:2,child_ages:[]}],{},null);
 await tick();
 assert.match(v.els.catalogPrice.textContent,/100.707 ₽ за 2 взрослых/u);
 assert.equal(v.els.checkQuote.disabled,true);
 assert.equal(v.timers.size,1);
 const changed=new Date(Date.now()-1000).toISOString();
 v.preview.price_reference_rub=110000;
 v.preview.price_observed_at_utc=changed;
 await v.els.refreshCatalogPrice.listeners.click();
 assert.equal(v.els.catalogPrice.textContent,"");
 v.proofMap.get(previewId).observed_at_utc=changed;
 await v.els.refreshCatalogPrice.listeners.click();
 assert.match(v.els.catalogPrice.textContent,/110.000 ₽ за 2 взрослых/u);
 [...v.timers.values()][0].fn();
 assert.equal(v.els.catalogPrice.textContent,"");
 v.proofMap.delete(previewId);
 await v.els.refreshCatalogPrice.listeners.click();
 assert.equal(v.els.catalogPrice.textContent,"");
 assert.equal(v.els.checkQuote.disabled,true);
 assert.ok(v.requests.every(({url,opts})=>url.startsWith("./")&&!opts.method));
}
{
 const family=setup(rooms,{},null);
 await tick();
 assert.equal(family.els.catalogPricePanel.hidden,true);
 assert.equal(family.els.catalogPrice.textContent,"");
 await family.els.refreshCatalogPrice.listeners.click();
 assert.equal(family.requests.length,2);
}
console.log("JAMAICA exact catalog price, refresh, expiry and party isolation: PASS");

{
 const adults=[{adults:2,child_ages:[]}];
 const onlyQuote={...config,price_checks_enabled:false,private_price_api_enabled:false,authoritative_quote_checks_enabled:true};
 const reply={status:"QUOTE_READY",source_preview_id:previewId,offer_id:"tour_test_12345",currency:"RUB",total_rub:123456,hotel_status:"IN_STOCK",expires_at:new Date(Date.now()+180000).toISOString(),booked:false,contract_required:true};
 const v=setup(adults,onlyQuote,reply);
 await tick();
 assert.equal(v.els.checkQuote.disabled,false);
 await Promise.all([v.els.checkQuote.listeners.click(),v.els.checkQuote.listeners.click()]);
 assert.equal(v.requests.filter(x=>x.url.endsWith("/v1/preview-quotes")).length,1);
 assert.equal(v.els.quoteResult.classList.contains("hide"),false);
 assert.equal(v.els.contractButton.disabled,true);
 assert.equal(v.els.contractButton.hidden,true);
 assert.equal(v.els.priceOnlyResult.classList.contains("hide"),true);
 [...v.timers.values()].find(x=>x.delay<200000).fn();
 assert.equal(v.els.quoteResult.classList.contains("hide"),true);
 for(const bad of [{booked:true},{contract_required:false},{hotel_status:"ON_REQUEST"},{expires_at:"bad"},{expires_at:new Date(Date.now()+700000).toISOString()}]){
  const w=setup(adults,onlyQuote,{...reply,...bad});await tick();await w.els.checkQuote.listeners.click();assert.equal(w.els.quoteResult.classList.contains("hide"),true);
 }
}
console.log("JAMAICA_S07_AUTHORITATIVE_QUOTE_WITHOUT_PAYMENT_PASS");

{
 const adults=[{adults:2,child_ages:[]}];
 const onlyQuote={...config,price_checks_enabled:false,private_price_api_enabled:false,authoritative_quote_checks_enabled:true};
 const reply={status:"QUOTE_READY",source_preview_id:previewId,offer_id:"tour_test_12345",currency:"RUB",total_rub:123456,hotel_status:"IN_STOCK",expires_at:new Date(Date.now()+180000).toISOString(),booked:false,contract_required:true};
 const v=setup(adults,onlyQuote,reply);await tick();
 const fresh=new Date(Date.now()-1000).toISOString();
 const changed={...v.preview,price_observed_at_utc:fresh,price_reference_rub:111000};
 v.setCurrent(changed);
 v.proofMap.get(previewId).observed_at_utc=fresh;
 await v.els.checkQuote.listeners.click();
 assert.equal(v.requests.filter(x=>x.url.endsWith("/v1/preview-quotes")).length,1);
 assert.match(v.els.catalogPrice.textContent,/111.000 ₽/u);
 const bad=setup(adults,onlyQuote,reply);await tick();
 bad.setCurrent({...bad.preview,hotel:"OTHER"});
 await bad.els.checkQuote.listeners.click();
 assert.equal(bad.requests.filter(x=>x.url.endsWith("/v1/preview-quotes")).length,0);
 assert.equal(bad.els.checkQuote.disabled,false);
 bad.setCurrent(bad.preview);
 await bad.els.checkQuote.listeners.click();
 assert.equal(bad.requests.filter(x=>x.url.endsWith("/v1/preview-quotes")).length,1);
 const stale=setup(adults,onlyQuote,reply);await tick();
 stale.proofMap.clear();
 await stale.els.checkQuote.listeners.click();
 assert.equal(stale.requests.filter(x=>x.url.endsWith("/v1/preview-quotes")).length,0);
 assert.equal(stale.els.checkQuote.disabled,false);
}
console.log("JAMAICA_S14_FRESH_SELECTED_QUOTE_PASS");
