"""FLTX reference response adapter for a trusted common BG controller.

Source: reviewed V154 origin_queue.py and refresh.py, 2026-12-04.
Only parse a completed response supplied by the authorized controller.
No sockets, subprocess, credential access, ledger changes or registry writes.
The caller owns admission, transport, durable receipt and atomic commit.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import io
import json
import re

from scripts.bg_registry_health import registry_health, stamp

URL="https://export.bgoperator.ru/auto/homepage-124331253701.js"
IRKUTSK="100510397223"
LIMIT=4_000_000
ID=re.compile(r"[0-9]{7,20}\Z")
NAME=re.compile(r"[^<>\x00-\x1f\x7f{}|]{2,100}\Z")
HEX=re.compile(r"[0-9a-f]{64}\Z")
RECEIPT_FIELDS=frozenset(("schema","operation","url","http_status","started_at_utc",
    "completed_at_utc","body_sha256","reservation_id","outcome","redirect_count","content_encoding","http_date","http_age"))

def ident(v):
    if type(v) not in (str,int) or not ID.fullmatch(str(v)):raise ValueError("INVALID_ID")
    return str(v)

def name(v):
    if not isinstance(v,str) or not NAME.fullmatch(v.strip()):raise ValueError("INVALID_NAME")
    result=" ".join(v.split())
    if not NAME.fullmatch(result):raise ValueError("INVALID_NAME")
    return result

def read_matrix(source):
    if not isinstance(source,str) or len(source.encode("utf-8"))>LIMIT:raise ValueError("MATRIX_TOO_LARGE")
    hits=list(re.finditer(r"(?<![\w.])(?:window\.)?BG_FLTX\s*=\s*(?=\{)",source))
    if len(hits)!=1:raise ValueError("MATRIX_ASSIGNMENT_NOT_UNIQUE")
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("DUPLICATE_MATRIX_KEY")
            d[k]=v
        return d
    def invalid(v):raise ValueError("NONFINITE_MATRIX")
    obj,_=json.JSONDecoder(object_pairs_hook=unique,parse_constant=invalid).raw_decode(source[hits[0].end():])
    if not isinstance(obj,dict) or not isinstance(obj.get("flt"),list) or not isinstance(obj.get("flt2"),list):raise ValueError("MATRIX_SCHEMA")
    return obj

def build_registry(matrix,observed):
    countries={};cities={};pairs=[];excluded=Counter()
    if not 1<=len(matrix["flt"])<=400 or not 1<=len(matrix["flt2"])<=300:raise ValueError("MATRIX_DIMENSIONS")
    for row in matrix["flt"]:
        if not isinstance(row,list) or len(row)!=2 or not isinstance(row[1],dict):raise ValueError("COUNTRY_ROW")
        cid=ident(row[0]);label=name(row[1].get("n"))
        if cid in countries:raise ValueError("DUPLICATE_COUNTRY")
        countries[cid]=label
    for row in matrix["flt2"]:
        if not isinstance(row,list) or len(row)!=2 or not isinstance(row[1],dict):raise ValueError("CITY_ROW")
        oid=ident(row[0]);label=name(row[1].get("n"));flags=row[1].get("t")
        if oid in cities or not isinstance(flags,list) or len(flags)!=len(countries):raise ValueError("CITY_MATRIX_MISMATCH")
        cities[oid]=label
        for cid,flag in zip(countries,flags):
            if type(flag) is not int or not 0<=flag<=255:raise ValueError("INVALID_TRANSPORT_FLAG")
            if flag<2:excluded["no_transport_or_unavailable"]+=1;continue
            pairs.append({"origin_id":oid,"origin":label,"country_id":cid,"country":countries[cid],"transport_indicator":flag})
            if len(pairs)>10000:raise ValueError("PAIR_LIMIT")
    if cities.get(IRKUTSK)!="Иркутск" or not any(p["origin_id"]==IRKUTSK for p in pairs):raise ValueError("IRKUTSK_IDENTITY_OR_EMPTY_MATRIX")
    return {"schema":"jamaica.origin-registry.v1","classification":"SEARCH_SCOPE_ONLY_NOT_OFFERS",
            "source":"BG_FLTX","observed_at_utc":observed.isoformat(),"cities":cities,
            "countries":countries,"pairs":pairs,"excluded":dict(excluded)}

def decode_wire(wire,encoding):
    if type(wire) is not bytes or not 1<=len(wire)<=LIMIT:raise ValueError("WIRE_LIMIT")
    if encoding=="gzip":
        with gzip.GzipFile(fileobj=io.BytesIO(wire)) as f:raw=f.read(LIMIT+1)
    elif encoding in ("","identity"):raw=wire
    else:raise ValueError("REFERENCE_ENCODING")
    if not 1<=len(raw)<=LIMIT:raise ValueError("BODY_LIMIT")
    return raw

def request_spec(old,guard,*,now):
    """Only a due reference request specification, NOT network admission."""
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    health=registry_health(old,now)
    if not health["refresh_due"]:return {"status":"NOT_DUE","dispatch_allowed":False}
    # The site guard is only one prerequisite, never the common ledger.
    from scripts.bg_registry_health import guard_health
    if guard_health(guard,now)["status"]!="TIME_GATES_CLEAR_ONLY":return {"status":"SITE_GUARD_HOLD","dispatch_allowed":False}
    return {"status":"NEEDS_COMMON_ADMISSION","operation":"fltx_reference","method":"GET","url":URL,
            "max_http_requests":1,"max_wire_bytes":LIMIT,"max_decoded_bytes":LIMIT,
            "automatic_retry":False,"follow_redirects":False,"dispatch_allowed":False}

def prepare(old,wire,receipt,*,now):
    """Trusted controller handoff. Receipt shape is not proof of provenance.
    A consumer MUST establish that the actual receipt was durably emitted
    by its authorized common ledger; arbitrary files are not accepted live.
    Observation is response completion, never parsing/replay time.
    """
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    now=now.astimezone(timezone.utc)
    prior=registry_health(old,now)
    if not prior["refresh_due"]:raise ValueError("NOT_DUE")
    if not isinstance(receipt,dict) or set(receipt)!=RECEIPT_FIELDS or receipt["schema"]!="jamaica.bg.fltx.receipt.v1":
        raise ValueError("RECEIPT_SCHEMA")
    if receipt["operation"]!="fltx_reference" or receipt["url"]!=URL or type(receipt["http_status"]) is not int or receipt["http_status"]!=200 or receipt["outcome"]!="OK" or type(receipt["redirect_count"]) is not int or receipt["redirect_count"]!=0:
        raise ValueError("RESPONSE_SCOPE")
    if type(receipt["reservation_id"]) is not int or receipt["reservation_id"]<1:raise ValueError("RESERVATION")
    start,end=stamp(receipt["started_at_utc"]),stamp(receipt["completed_at_utc"])
    if not start<=end<=now or end-start>timedelta(seconds=120) or now-end>timedelta(minutes=5) or start-stamp(old["observed_at_utc"])<timedelta(hours=12):
        raise ValueError("OBSERVATION_CLOCK")
    if receipt["http_date"] is not None:
        d=parsedate_to_datetime(receipt["http_date"])
        if d.tzinfo is None or not -120<=(end-d).total_seconds()<=3600:raise ValueError("HTTP_DATE")
    age=receipt["http_age"]
    if age is not None and (type(age) is not int or not 0<=age<=3600):raise ValueError("HTTP_AGE")
    if not isinstance(receipt["body_sha256"],str) or not HEX.fullmatch(receipt["body_sha256"]):raise ValueError("BODY_HASH")
    raw=decode_wire(wire,receipt["content_encoding"])
    digest=hashlib.sha256(raw).hexdigest()
    if digest!=receipt["body_sha256"]:raise ValueError("BODY_HASH")
    new=build_registry(read_matrix(raw.decode("utf-8-sig")),end)
    new.update(reference_body_sha256=digest,freshness_basis="FETCH_OBSERVATION_NOT_UPSTREAM_GENERATION_TIME")
    after=registry_health(new,now)
    if after["pairs"]*2<prior["pairs"]:raise ValueError("ROUTE_COUNT_DROP_REQUIRES_REVIEW")
    return {"status":"REGISTRY_CANDIDATE","registry":new,"before":prior,"after":after,
            "reservation_id":receipt["reservation_id"],"registry_written":False,
            "provider_requests_by_adapter":0,"publication_allowed":False,"dispatch_allowed":False}
