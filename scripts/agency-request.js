/* S06: local-only agency calculation request. No automatic send or storage. */
(function(root){
"use strict";
function clean(s,max=200){return typeof s==="string"&&s.length>0&&s.length<=max&&!/[\x00-\x1f<>]/.test(s)?s:null;}
function describe(row,party){
 if(!row||!clean(party,500)||! /^(?:p|an|pg)_[a-f0-9]{24}$/.test(row.id||"")||
 !["origin","country","hotel","room"].every(k=>clean(row[k]))||
 !/^\d{4}-\d{2}-\d{2}$/.test(row.depart_date||"")||
 !Number.isInteger(row.nights)||row.nights<3||row.nights>180)return "";
 return ["Здравствуйте! Прошу уточнить стоимость и наличие тура JAMAICA.",
 "Город вылета: "+row.origin,"Страна: "+row.country,"Отель: "+row.hotel,
 "Дата: "+row.depart_date,"Ночей: "+row.nights,"Номер: "+row.room,"Туристы: "+party,
 "Номер варианта: "+row.id,"Нужен повторный расчёт полной стоимости, рейсов и размещения."].join("\n");
}
function mount(box,getRow,getParty,isCurrent){
 if(!box)return;
 const input=box.querySelector("textarea"),button=box.querySelector("button"),status=box.querySelector("[role=status]");
 if(!input||!button||!status)return;
 function refresh(){
  const row=getRow();const text=row&&isCurrent(row)?describe(row,getParty()):"";
  box.hidden=!text;input.value=text;status.textContent="";
 }
 function clear(){box.hidden=true;input.value="";status.textContent="";}
 button.addEventListener("click",async()=>{
  const row=getRow();
  if(!row||!isCurrent(row)){clear();return;}
  const text=describe(row,getParty());if(!text){clear();return;}
  input.value=text;
  try{await navigator.clipboard.writeText(text);if(input.value===text&&!box.hidden)status.textContent="Скопировано. Вставьте текст в письмо менеджеру. Ничего не отправлено автоматически.";}
  catch{if(input.value===text&&!box.hidden){input.focus();input.select();status.textContent="Текст выделен. Скопируйте его вручную."}}
 });
 return {refresh,clear};
}
root.JamaicaAgencyRequest=Object.freeze({describe,mount});
})(globalThis);
