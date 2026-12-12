/* JAMAICA catalog shards: public, read-only, and strictly preliminary.
   Root tour-previews.json is limited to 8,000 for fast initial paint.
   Remaining source records live in same-origin bounded JSON shards. */
(function(){
"use strict";
const MAX_ROOT=8000,MAX_TOTAL=60000,MAX_SHARDS=13,MAX_SHARD_ROWS=4000;
// Six bounded parallel requests reveal more source countries sooner without a 13-file burst.
const SHARD_WINDOW=6;
function validRow(x){
 return x&&typeof x==="object"&&/^p_[a-f0-9]{24}$/.test(x.id||"")&&
    /^\d{7,20}$/.test(x.hotel_id||"")&&
    typeof x.country==="string"&&x.country.length>0&&
    typeof x.hotel==="string"&&x.hotel.length>0&&
    typeof x.room==="string"&&typeof x.origin==="string"&&
    typeof x.resort==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x.depart_date||"")&&
    Number.isInteger(x.nights)&&x.nights>=3&&x.nights<=180&&
    x.bookable===false&&x.quote_verified===false&&
    x.availability_verified===false&&x.flight_verified===false&&
    ["REFERENCE_PRICE_LIST_ONLY","PREVIOUSLY_SEEN_NOT_RECHECKED"].includes(x.status)&&
    (x.status!=="PREVIOUSLY_SEEN_NOT_RECHECKED"||
      (x.price_reference_rub==null&&x.price_reference_party==="UNVERIFIED"))&&
    (x.price_reference_rub==null||
      (Number.isSafeInteger(x.price_reference_rub)&&x.price_reference_rub>0&&
       x.price_reference_party==="TWO_ADULTS"));
}
function manifest(feed){
 if(!feed||feed.schema!=="jamaica.tour-previews.v1"||
    feed.bookable!==false||feed.quote_verified!==false||
    feed.availability_verified!==false||
    !Array.isArray(feed.previews)||feed.previews.length>MAX_ROOT||
    !feed.previews.every(validRow))throw Error("UNSAFE_PREVIEW_ROOT");
 const items=feed.shards;
 if(items===undefined)return [];
 if(!Array.isArray(items)||items.length>MAX_SHARDS)throw Error("UNSAFE_SHARD_MANIFEST");
 const seen=new Set();
 let total=feed.previews.length;
 for(const [i,p] of items.entries()){
  const expected="tour-previews-shards/part-"+String(i+1).padStart(3,"0")+".json";
  if(!p||p.path!==expected||seen.has(p.path)||
     !Number.isInteger(p.count)||p.count<1||p.count>MAX_SHARD_ROWS||
     !/^[a-f0-9]{64}$/.test(p.sha256||""))throw Error("UNSAFE_SHARD_ENTRY");
  seen.add(p.path);
  total+=p.count;
 }
 if(total>MAX_TOTAL||!Number.isInteger(feed.total_published_previews)||
    feed.total_published_previews!==total)throw Error("UNSAFE_PUBLISHED_COUNT");
 return items;
}
// Publisher hashes the rows alone using Python json.dumps with sorted keys,
// compact separators and UTF-8. Public rows use flat strings, integers,
// booleans and null; reject other types rather than guessing a serialization.
function canonicalRows(rows){
 return "["+rows.map(row=>"{"+Object.keys(row).sort().map(key=>{
  const value=row[key];
  if(value!==null&&typeof value!=="string"&&typeof value!=="boolean"&&
     !Number.isSafeInteger(value))throw Error("UNSAFE_SHARD_HASH_VALUE");
  return JSON.stringify(key)+":"+JSON.stringify(value);
 }).join(",")+"}").join(",")+"]";
}
async function verifyDigest(rows,expected){
 if(!globalThis.crypto?.subtle||typeof TextEncoder!=="function")
  throw Error("CATALOG_HASH_UNAVAILABLE");
 const bytes=new TextEncoder().encode(canonicalRows(rows));
 const digest=await globalThis.crypto.subtle.digest("SHA-256",bytes);
 const actual=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,"0")).join("");
 if(actual!==expected)throw Error("CATALOG_SHARD_HASH_MISMATCH");
}
async function fetchShard(part,refreshed){
 const r=await fetch("./"+part.path,{cache:"no-store",signal:AbortSignal.timeout(12000)});
 if(!r.ok)throw Error("CATALOG_SHARD_UNAVAILABLE");
 const payload=await r.json();
 if(payload.schema!=="jamaica.tour-preview-shard.v1"||
    payload.refreshed_at_utc!==refreshed||
    payload.bookable!==false||payload.quote_verified!==false||
    payload.availability_verified!==false||
    !Array.isArray(payload.previews)||payload.previews.length!==part.count||
    !payload.previews.every(validRow))throw Error("CATALOG_SHARD_MISMATCH");
 await verifyDigest(payload.previews,part.sha256);
 return payload.previews;
}
async function fetchShardRetry(part,refreshed){
 // Transient network failures or partial CDN propagation should not hide
 // every other available country in the same parallel fetch wave.
 // Still validate each response against the expected source manifest.
 try{return await fetchShard(part,refreshed);}
 catch(e){return await fetchShard(part,refreshed);}
}
async function allPreviews(feed,onBatch){
 const parts=manifest(feed),rows=[...feed.previews],seen=new Set(rows.map(x=>x.id));
 if(seen.size!==rows.length)throw Error("DUPLICATE_PREVIEW_ROOT");
 if(onBatch)onBatch(rows.slice(),0,parts.length);
 let failures=0,duplicates=0,done=0;
 for(let pos=0;pos<parts.length;pos+=SHARD_WINDOW){
  const wave=parts.slice(pos,pos+SHARD_WINDOW);
  // Admit each completed shard immediately, not at the speed of the slowest
  // fetch in its wave. Admission is synchronous and atomic per shard.
  await Promise.all(wave.map(async part=>{
   let batch;
   try{batch=await fetchShardRetry(part,feed.refreshed_at_utc);}
   catch(error){failures++;}
   if(batch){
    const ids=new Set(batch.map(x=>x.id));
    if(ids.size!==batch.length||batch.some(x=>seen.has(x.id))){
     // Never admit a prefix of a duplicate-containing shard.
     duplicates++;
    }else{
     for(const x of batch){seen.add(x.id);rows.push(x);}
    }
   }
   done++;
   if(onBatch)onBatch(rows.slice(),done,parts.length);
  }));
 }
 if(duplicates)throw Error("DUPLICATE_SHARDED_PREVIEW");
 if(failures||(parts.length&&rows.length!==feed.total_published_previews))
  throw Error("INCOMPLETE_SHARDED_CATALOG");
 return rows;
}
async function findPreview(feed,id){
 const parts=manifest(feed);
 const first=feed.previews.find(x=>x.id===id);
 if(first)return first;
 let failures=0;
 for(let pos=0;pos<parts.length;pos+=SHARD_WINDOW){
  const fetched=await Promise.allSettled(
    parts.slice(pos,pos+SHARD_WINDOW).map(
      part=>fetchShardRetry(part,feed.refreshed_at_utc)));
  for(const result of fetched){
   if(result.status!=="fulfilled"){failures++;continue;}
   const found=result.value.find(x=>x.id===id);
   if(found)return found;
  }
 }
 if(failures)throw Error("INCOMPLETE_SHARDED_CATALOG");
 return null;
}
window.JamaicaCatalog=Object.freeze({manifest,allPreviews,findPreview,validRow});
})();
