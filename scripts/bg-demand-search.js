/* Asynchronous website search; never talks directly to a tour operator. */
(function(root){"use strict";
const BASE="https://jamaica-api.zordek555-6c3.workers.dev/api/jobs";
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
function cancel(){active++;}
/* A fast, bounded first-result window, then the original slower polling.
   Background tabs and transient failures do not consume the fast window. */
function pollDelay(status,elapsed,failures){
 const hidden=root.document?.visibilityState==="hidden";
 if(hidden||elapsed>=60000)return 15000;
 if(failures)return 5000;
 if(status==="BROAD_RUNNING")return elapsed<15000?2500:5000;
 if(elapsed<15000)return status==="RUNNING"?1250:2000;
 return 5000;
}
async function start(q,notify,onRows){
 const serial=++active;
 if(!q||typeof q.origin!=="string"||typeof q.country!=="string"||!q.origin.trim())return;
 const data={origin:q.origin.trim(),country:q.country.trim(),...(q.date?{dateFrom:q.date}:{}),...(q.dateTo?{dateTo:q.dateTo}:{}),...(Array.isArray(q.nights)&&q.nights.length?{nights:q.nights}:{} )};
 notify("Ищем доступные варианты…","STARTING",0);
 let total=0;
 const seen=new Map();
 const handle=x=>{
  if(serial!==active)return false;
  const r=Array.isArray(x?.results)?x.results.filter(a=>root.JamaicaBgApiReference.eligible(a)):[];
  // The page re-renders and resets pagination on each callback. Unchanged
  // reference rows need no extra render. New price/time always reaches UI.
  const changed=r.filter(a=>{
   const stamp=JSON.stringify(a);
   if(seen.get(a.id)===stamp)return false;
   seen.set(a.id,stamp);return true;
  });
  if(changed.length)onRows(changed);
  if(Number.isInteger(x?.scope_total)&&x.scope_total>0)total=x.scope_total;
  const coverage=Number.isInteger(x?.scope_admitted)?{admitted:x.scope_admitted,total}:undefined;
  view(x?.status,notify,r.length,coverage);
  return ["QUEUED","RUNNING"].includes(x?.status)&&isId(x.job_id)||x?.status==="BROAD_RUNNING"&&!!ids(x);
 };
 try{
  let x=await request(BASE,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  if(!handle(x))return;
  const path=ids(x)?"broad/"+ids(x).join(","):x.job_id,deadline=Date.now()+900000,started=Date.now();
  let failures=0;
  while(serial===active&&Date.now()<deadline){
   await new Promise(resolve=>setTimeout(resolve,pollDelay(x?.status,Date.now()-started,failures)));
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
   if(!handle(x))return;
  }
  if(serial===active)view("EXPIRED",notify);
 }catch{if(serial===active)view("SEARCH_NOT_RUNNING",notify);}
}
root.JamaicaDemandSearch=Object.freeze({start,cancel});
})(globalThis);
