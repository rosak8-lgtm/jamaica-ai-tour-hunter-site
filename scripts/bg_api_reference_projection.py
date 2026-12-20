"""BG official API reference cards, separate from visual proof and booking.

Only a replayed controller snapshot may be supplied. Pilot calibration is
restricted to the exact two observed Phu Quoc room IDs; never synthesise a
browser receipt, change old receipts, or make a network request here.
"""
from datetime import datetime, timezone, timedelta, date
import hashlib, json, re

SCHEMA = "jamaica.bg-api-reference-catalog.v1"
CALIBRATED_SCOPE = ("100510000863", "100410419078")
CALIBRATED_PRICE_LIST = "121110255232"
CALIBRATED_DATE = "2027-01-24"
CALIBRATED_FLIGHTS = ("103110225228","103110225229")
ROOMS = {("102610231354","104611008065"):"DOUBLE WITH SEA VIEW BB",
         ("102617974514","104611005398"):"ROH DOUBLE BB"}
def stamp(s):
    try:
        t=datetime.fromisoformat(s.replace("Z","+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError,TypeError,AttributeError):return None
def fresh(s,now):
    t=stamp(s);return t is not None and timedelta(seconds=-30)<=now-t<=timedelta(seconds=870)
def safe(s):
    return isinstance(s,str) and 0<len(s)<=200 and s.strip()==s and not any(ord(c)<32 or c in "<>{}" for c in s)
def read_only_projection(replayed,registry,directory,*,now):
    """Output a reference-only feed from the narrow confirmed API calibration."""
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK_REQUIRED")
    now=now.astimezone(timezone.utc)
    out={"schema":SCHEMA,"refreshed_at_utc":now.isoformat(),"source_verified":True,"bookable":False,"quote_verified":False,"previews":[]}
    rt=stamp(registry.get("observed_at_utc"))
    if registry.get("source")!="BG_FLTX" or rt is None or not timedelta(0)<=now-rt<=timedelta(days=1):return out
    if not any((p.get("origin_id"),p.get("country_id"))==CALIBRATED_SCOPE and p.get("origin")=="Москва" and p.get("country")=="Вьетнам" and type(p.get("transport_indicator")) is int and p["transport_indicator"]>=2 for p in registry.get("pairs",[])):return out
    scope=replayed.get("site_country_sources",{}).get(CALIBRATED_SCOPE)
    if not scope:return out
    rec=scope["record"];catalog_time=rec["observed_at_utc"]
    if not fresh(catalog_time,now):return out
    signals=rec["result"].get("catalog_badge_hints_v1",{}).get("scope_signals",[])
    if [CALIBRATED_PRICE_LIST,CALIBRATED_DATE,"YES",False] not in signals and [CALIBRATED_PRICE_LIST,CALIBRATED_DATE,"YES",True] not in signals:return out
    hotel_map={}
    for h in directory.get("hotels",[]):
        hid=str(h.get("id",""))
        if hid in hotel_map:raise ValueError("DUPLICATE_PROPERTY_ID")
        hotel_map[hid]=h
    found={}
    for saved in replayed.get("site_composition_receipts",[]):
        s=saved["scope"]
        if (s["origin_id"],s["country_id"])!=CALIBRATED_SCOPE:continue
        r=saved["receipt"];route=r["route"];observed=r["observed_at_utc"]
        if route["id_price"]!=CALIBRATED_PRICE_LIST or route["date"]!=CALIBRATED_DATE or not fresh(observed,now) or stamp(catalog_time)>stamp(observed) or r["source_sha256"]!=scope["receipt_sha256"]:continue
        result=r["price_result"]
        if r.get("publication_allowed") is not False or r.get("session_reuse_confirmed") is not True or r.get("session_hold") is not None or result.get("api_request_format")!="31":continue
        ev=result.get("site_direct_candidates_v1")
        if not ev or ev.get("schema")!="jamaica.bg.site-direct-economy-candidates.v1" or ev.get("publication_allowed") is not False:continue
        for x in ev["rows"]:
            key=(x["id_hotel"],x["id_ns"])
            if key not in ROOMS or x["nights"]!=4 or x["date"]!=CALIBRATED_DATE or x["id_price"]!=CALIBRATED_PRICE_LIST:continue
            g=x["flight_groups"]
            if len(g)!=2 or [a.get("n") for a in g]!=["0","1"] or [a.get("q") for a in g]!=["a0","a0"] or [a.get("ids") for a in g]!=[[CALIBRATED_FLIGHTS[0]],[CALIBRATED_FLIGHTS[1]]]:continue
            if type(x["hotel_quota"]) is not int or x["hotel_quota"]<=0 or type(x["rub"]) is not int or not 1000<=x["rub"]<=20000000:continue
            h=hotel_map.get(key[0],{})
            if h.get("country")!="Вьетнам" or not safe(h.get("name")):continue
            resort=h.get("resort") if safe(h.get("resort")) else "Фукуок"
            ident="bg_"+hashlib.sha256(json.dumps([*CALIBRATED_SCOPE,CALIBRATED_PRICE_LIST,CALIBRATED_DATE,*key,4],separators=(",",":")).encode()).hexdigest()[:24]
            card={"id":ident,"hotel_id":key[0],"hotel":h["name"],"origin":"Москва","country":"Вьетнам","resort":resort,"room":ROOMS[key],"depart_date":CALIBRATED_DATE,"nights":4,"status":"BG_API_PRICE_REFERENCE_ONLY","price_source":"BG_OFFICIAL_API_DIRECT_ECONOMY","price_reference_party":"TWO_ADULTS","price_reference_rub":x["rub"],"price_observed_at_utc":observed,"bookable":False,"quote_verified":False,"availability_verified":False,"flight_verified":False,"evidence":{"evidence_type":"REPLAYED_OFFICIAL_BG_API","priority_price_list":True,"direct_economy_both_directions":True,"hotel_quota_positive":True,"visual_proof":False,"observed_at_utc":observed,"catalog_observed_at_utc":catalog_time}}
            prior=found.get(ident)
            if prior is None or observed>prior["price_observed_at_utc"]:found[ident]=card
    out["previews"]=sorted(found.values(),key=lambda x:(x["price_reference_rub"],x["id"]))
    return out
