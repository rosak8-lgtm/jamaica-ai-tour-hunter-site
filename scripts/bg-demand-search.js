/* Asynchronous website search; never talks directly to a tour operator. */
(function(root){"use strict";
const BASE="https://jamaica-api.zordek555-6c3.workers.dev/api/jobs";
let active=0;
const isId=s=>typeof s==="string"&&/^[a-f0-9]{32}$/.test(s);
const text={QUEUED:"Запрос в очереди. Проверяем цены по выбранному направлению.",RUNNING:"Туроператор обрабатывает запрос. Подходящие варианты появятся по мере проверки.",COMPLETE:"Проверка выбранных прайс-листов завершилась. Показанные цены справочные, наличие требует уточнения.",REFERENCE_CACHE:"Показаны справочные цены из каталога. Подтверждение наличия ещё не получено.",COMPLETE_CACHE:"Показаны справочные цены из каталога. Подтверждение наличия ещё не получено.",HOLD:"Проверка временно остановлена. Справочные цены не подтверждают наличие.",EXPIRED:"Время поиска истекло. Можно повторить поиск.",QUEUE_FULL:"Поисковая очередь занята. Повторите позже.",SEARCH_NOT_RUNNING:"Фоновая проверка сейчас недоступна. Вы можете изменить параметры или обратиться к менеджеру.",SCOPE_NOT_REGISTERED:"Направление пока не подключено к автоматической проверке.",SCOPES_NOT_CURRENT:"Обновляется справочник направлений."};
const view=(status,notify,count=0)=>notify(text[status]||"Не удалось запустить проверку. Подходящие туры у оператора могут быть.",status,count);
async function request(url,init){const r=await fetch(url,{...init,cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(8000)});return await r.json();}
function cancel(){active++;}
async function start(q,notify,onRows){
 const serial=++active;
 if(!q||typeof q.origin!=="string"||typeof q.country!=="string"||!q.origin.trim()||!q.country.trim())return;
 const data={origin:q.origin.trim(),country:q.country.trim(),...(q.date?{dateFrom:q.date}:{}),...(q.dateTo?{dateTo:q.dateTo}:{}),...(Array.isArray(q.nights)&&q.nights.length?{nights:q.nights}:{} )};
 notify("Ищем доступные варианты…","STARTING",0);
 const handle=x=>{
  if(serial!==active)return false;
  const r=Array.isArray(x?.results)?x.results.filter(a=>root.JamaicaBgApiReference.eligible(a)):[];
  if(r.length)onRows(r);
  view(x?.status,notify,r.length);
  return ["QUEUED","RUNNING"].includes(x?.status)&&isId(x.job_id);
 };
 try{
  let x=await request(BASE,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  if(!handle(x))return;
  const id=x.job_id,deadline=Date.now()+900000,started=Date.now();
  while(serial===active&&Date.now()<deadline){
   await new Promise(resolve=>setTimeout(resolve,Date.now()-started<60000?5000:15000));
   if(serial!==active||Date.now()>=deadline)break;
   x=await request(BASE+"/"+id,{method:"GET"});
   if(!handle(x))return;
  }
  if(serial===active)view("EXPIRED",notify);
 }catch{if(serial===active)view("SEARCH_NOT_RUNNING",notify);}
}
root.JamaicaDemandSearch=Object.freeze({start,cancel});
})(globalThis);
