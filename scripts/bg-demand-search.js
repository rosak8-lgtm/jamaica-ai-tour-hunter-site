/* Asynchronous website search; never talks directly to a tour operator. */
(function(root){"use strict";
const BASE="https://jamaica-api.zordek555-6c3.workers.dev/api/jobs";
const QUICK_CACHE=BASE.replace(/jobs$/,"search");
let active=0;
const isId=s=>typeof s==="string"&&/^[a-f0-9]{32}$/.test(s);
const text={BROAD_RUNNING:"Идёт поиск по нескольким направлениям. Результаты добавляются по мере проверки.",BROAD_COMPLETE:"Проверка выбранных направлений завершилась. Это не полный каталог оператора.",QUEUED:"Запрос в очереди. Проверяем цены по выбранному направлению.",RUNNING:"Туроператор обрабатывает запрос. Подходящие варианты появятся по мере проверки.",COMPLETE:"Проверка выбранных прайс-листов завершилась. Показанные цены справочные, наличие требует уточнения.",REFERENCE_CACHE:"Показаны справочные цены из каталога. Подтверждение наличия ещё не получено.",COMPLETE_CACHE:"Показаны справочные цены из каталога. Подтверждение наличия ещё не получено.",HOLD:"Проверка временно остановлена. Справочные цены не подтверждают наличие.",EXPIRED:"Время поиска истекло. Можно повторить поиск.",QUEUE_FULL:"Поисковая очередь занята. Повторите позже.",SEARCH_NOT_RUNNING:"Фоновая проверка сейчас недоступна. Вы можете изменить параметры или обратиться к менеджеру.",SCOPE_NOT_REGISTERED:"Направление пока не подключено к автоматической проверке.",SCOPES_NOT_CURRENT:"Обновляется справочник направлений."};
const view=(status,notify,count=0,coverage)=>notify(text[status]||"Не удалось запустить проверку. Подходящие туры у оператора могут быть.",status,count,coverage);
const ids=x=>Array.isArray(x?.job_ids)&&x.job_ids.length>=1&&x.job_ids.length<=24&&new Set(x.job_ids).size===x.job_ids.length&&x.job_ids.every(isId)?x.job_ids:null;
async function request(url,init){
 const r=await fetch(url,{...init,cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(8000)});
 if(init.method==="GET"&&(r.status===408||r.status>=500&&r.status<=599))throw new Error("STATUS_TEMPORARY");
 return await r.json();
}
let wakePending=null;
function cancel(){active++;if(wakePending)wakePending();}
/* Keep the foreground single-job fast window through the typical 30-40s
   search. Hidden tabs, errors and multi-scope searches remain bounded.
   A visibility wake checks the same existing job ID, never creates a job. */
function pollDelay(status,elapsed,failures){
 const hidden=root.document?.visibilityState==="hidden";
 if(hidden||elapsed>=60000)return 15000;
 if(failures)return 5000;
 if(status==="BROAD_RUNNING")return elapsed<15000?2500:5000;
 if(elapsed<45000)return status==="RUNNING"?1250:2000;
 return 5000;
}
function waitForPoll(delay,allowResume){
 return new Promise(resolve=>{
  const doc=root.document;
  let timer,done=false,wasHidden=doc?.visibilityState==="hidden";
  const finish=()=>{
   if(done)return;
   done=true;
   if(timer!==undefined)root.clearTimeout?.(timer);
   doc?.removeEventListener?.("visibilitychange",onVisibility);
   if(wakePending===finish)wakePending=null;
   resolve();
  };
  const onVisibility=()=>{
   if(doc.visibilityState==="hidden"){wasHidden=true;return;}
   if(wasHidden&&doc.visibilityState==="visible"&&allowResume)finish();
  };
  wakePending=finish;
  doc?.addEventListener?.("visibilitychange",onVisibility);
  timer=setTimeout(finish,delay);
 });
}
async function start(q,notify,onRows,getExactCount){
 cancel();const serial=active;
 if(!q||typeof q.origin!=="string"||typeof q.country!=="string"||!q.origin.trim())return;
 const data={origin:q.origin.trim(),country:q.country.trim(),...(q.date?{dateFrom:q.date}:{}),...(q.dateTo?{dateTo:q.dateTo}:{}),...(Array.isArray(q.nights)&&q.nights.length?{nights:q.nights}:{} )};
 notify("Ищем доступные варианты…","STARTING",0);
 let total=0,fullCatalog=null;
 const seen=new Map();
 const exactCount=fallback=>typeof getExactCount==="function"?Math.max(0,Number(getExactCount())||0):fallback;
 const mergeRows=r=>{
  // The page re-renders and resets pagination on each callback. Unchanged
  // reference rows need no extra render. New price/time always reaches UI.
  const changed=r.filter(a=>{
   const stamp=JSON.stringify(a);
   if(seen.get(a.id)===stamp)return false;
   seen.set(a.id,stamp);return true;
  });
  if(changed.length){
   onRows(changed);
   // Persist only the just-displayed public reference rows, without blocking
   // their callback on storage. The live job protocol stays unchanged.
   if(typeof root.JamaicaBgApiReference.rememberRows==="function")root.setTimeout(()=>root.JamaicaBgApiReference.rememberRows(changed),0);
  }
 };
 const handle=async x=>{
  if(serial!==active)return false;
  const raw=Array.isArray(x?.results)?x.results:[];
  const r=raw.filter(a=>root.JamaicaBgApiReference.eligible(a));
  mergeRows(r);
  const running=["QUEUED","RUNNING"].includes(x?.status)&&isId(x.job_id)||x?.status==="BROAD_RUNNING"&&!!ids(x);
  // The gateway returns only the cheapest 100 for the basic route. Hotel,
  // resort and budget filters belong to the grid. If the basic result was
  // truncated and the actual grid is empty, fetch the existing public
  // catalog once, without another job or supplier request.
  if(!fullCatalog&&typeof getExactCount==="function"&&exactCount(0)===0&&Number.isInteger(x?.count)&&x.count>raw.length&&typeof root.JamaicaBgApiReference.load==="function"){
   fullCatalog=Promise.resolve().then(()=>root.JamaicaBgApiReference.load()).then(rows=>{
    if(serial===active&&Array.isArray(rows))mergeRows(rows.filter(a=>root.JamaicaBgApiReference.eligible(a)));
   }).catch(()=>{});
  }
  if(!running&&fullCatalog){
   if(exactCount(0)===0)notify("Проверяем полный актуальный каталог…","CATALOG_CHECK",0);
   await fullCatalog;
   if(serial!==active)return false;
  }
  if(Number.isInteger(x?.scope_total)&&x.scope_total>0)total=x.scope_total;
  const coverage=Number.isInteger(x?.scope_admitted)?{admitted:x.scope_admitted,total}:undefined;
  view(x?.status,notify,exactCount(r.length),coverage);
  return running;
 };
 // Give a fresh exact cache hit a fast path independent of the POST's
 // CORS preflight, registry/lease validation and job admission. Only one
 // read-only D1 lookup, only when the visible exact grid is still empty.
 // The original POST/poll protocol remains the authority for live status.
 let admissionPending=true;
 if(data.country&&typeof getExactCount==="function"&&exactCount(0)===0){
  const params=new URLSearchParams({origin:data.origin,country:data.country,
   ...(data.dateFrom?{dateFrom:data.dateFrom}:{}),...(data.dateTo?{dateTo:data.dateTo}:{}),
   ...(data.nights?{nights:data.nights.join(",")}:{}),limit:"200"});
  void request(QUICK_CACHE+"?"+params.toString(),{method:"GET"}).then(x=>{
   if(serial!==active||x?.status!=="CACHE_HIT"||x.provider_requests!==0||x.results_are_reference_only!==true||x.booking_allowed!==false||x.verified_count!==0||!Array.isArray(x.results)||x.results.length>200)return;
   const fold=s=>String(s||"").trim().toLocaleLowerCase("ru");
   const rows=x.results.filter(a=>root.JamaicaBgApiReference.eligible(a)&&fold(a.origin)===fold(data.origin)&&fold(a.country)===fold(data.country)&&(!data.dateFrom||a.depart_date>=data.dateFrom)&&(!data.dateTo||a.depart_date<=data.dateTo)&&(!data.nights||data.nights.includes(a.nights)));
   if(!rows.length)return;
   mergeRows(rows);
   if(admissionPending&&exactCount(0)>0)view("REFERENCE_CACHE",notify,exactCount(0));
  }).catch(()=>{});
 }
 try{
  let x=await request(BASE,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  admissionPending=false;
  if(!await handle(x))return;
  const path=ids(x)?"broad/"+ids(x).join(","):x.job_id,deadline=Date.now()+900000,started=Date.now();
  let failures=0;
  while(serial===active&&Date.now()<deadline){
   await waitForPoll(pollDelay(x?.status,Date.now()-started,failures),failures===0);
   if(serial!==active||Date.now()>=deadline)break;
   try{x=await request(BASE+"/"+path,{method:"GET"});}
   catch{
    if(serial!==active)return;
    if(Date.now()>=deadline)break;
    if(++failures>=3){notify("Не удалось обновить статус поиска. Уже показанные варианты сохранены; поиск мог продолжиться.","STATUS_UNAVAILABLE",0);return;}
    notify("Временно не удалось обновить статус. Проверим этот же поиск снова.","STATUS_RETRY",0);
    continue;
   }
   if(serial!==active)return;
   if(Date.now()>=deadline)break;
   failures=0;
   if(!await handle(x))return;
  }
  if(serial===active)view("EXPIRED",notify);
 }catch{admissionPending=false;if(serial===active)view("SEARCH_NOT_RUNNING",notify);}
}
root.JamaicaDemandSearch=Object.freeze({start,cancel});
})(globalThis);

