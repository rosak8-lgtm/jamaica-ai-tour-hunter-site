"""S08: authenticated read-only quote WSGI boundary, not a running service.

Host behind trusted HTTPS reverse proxy and bounded WSGI workers. Production
must inject real session verification, authorized supplier, durable storage,
and a permit context manager using the existing shared provider pacing/hold
and per-buyer quota. No credentials, booking/payment, or provider I/O here.
"""
import json
import re
from backend.order_engine import BadOrder, NotAvailable

ROUTE = "/v1/preview-quotes"
ORIGIN = "https://rosak8-lgtm.github.io"
MAX_BODY = 2048
ID = re.compile(r"p_[a-f0-9]{24}\Z")
TOKEN = re.compile(r"[A-Za-z0-9._~-]{32,2048}\Z")
ACTOR = re.compile(r"[A-Za-z0-9_-]{8,128}\Z")
FIELDS = ("status","offer_id","source_preview_id","total_rub","currency",
          "expires_at","hotel_status","contract_required","booked")

class RateHold(Exception):
    """Trusted quota/lock adapter refused permission; no supplier call."""

def unique_object(pairs):
    obj = {}
    for k,v in pairs:
        if k in obj:
            raise ValueError("DUPLICATE_FIELD")
        obj[k]=v
    return obj

def create_app(engine, authenticate, permit, *, enabled=False):
    """authenticate(token)-> verified buyer ID or None.
    permit(buyer_id, preview_id)-> context manager, raises RateHold if denied.
    Permit MUST atomically reserve permitted provider work across all workers
    and bots, hold the shared lock throughout the operation, and preserve
    supplier cooldowns. A deployment cannot substitute an unguarded permit.
    """
    if not callable(authenticate) or not callable(permit):
        raise ValueError("AUTH_AND_SHARED_PERMIT_REQUIRED")
    if not callable(getattr(engine,"get_authoritative_quote",None)):
        raise ValueError("QUOTE_ENGINE_REQUIRED")
    def app(env, start_response):
        origin_ok=env.get("HTTP_ORIGIN")==ORIGIN
        def answer(code, data=None):
            raw=b"" if data is None else json.dumps(data,separators=(",",":"),ensure_ascii=False).encode("utf-8")
            headers=[("Content-Type","application/json; charset=utf-8"),("Content-Length",str(len(raw))),
                     ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Vary","Origin")]
            if origin_ok:
                headers.extend([("Access-Control-Allow-Origin",ORIGIN),
                    ("Access-Control-Allow-Methods","POST, OPTIONS"),
                    ("Access-Control-Allow-Headers","Authorization, Content-Type")])
            start_response(code,headers)
            return [raw]
        if env.get("PATH_INFO")!=ROUTE or env.get("QUERY_STRING"):
            return answer("404 Not Found",{"error":"NOT_FOUND"})
        if not origin_ok:
            return answer("403 Forbidden",{"error":"ORIGIN_DENIED"})
        if env.get("REQUEST_METHOD")=="OPTIONS":
            return answer("204 No Content")
        if env.get("REQUEST_METHOD")!="POST":
            return answer("405 Method Not Allowed",{"error":"METHOD_NOT_ALLOWED"})
        if enabled is not True:
            return answer("503 Service Unavailable",{"error":"QUOTE_DISABLED"})
        auth=env.get("HTTP_AUTHORIZATION","")
        if not auth.startswith("Bearer ") or not TOKEN.fullmatch(auth[7:]):
            return answer("401 Unauthorized",{"error":"AUTH_REQUIRED"})
        try:
            buyer=authenticate(auth[7:])
        except Exception:
            return answer("503 Service Unavailable",{"error":"AUTH_UNAVAILABLE"})
        if not isinstance(buyer,str) or not ACTOR.fullmatch(buyer):
            return answer("401 Unauthorized",{"error":"AUTH_REQUIRED"})
        if env.get("HTTP_TRANSFER_ENCODING") or env.get("CONTENT_TYPE","").split(";")[0].strip().lower()!="application/json":
            return answer("415 Unsupported Media Type",{"error":"JSON_REQUIRED"})
        size=env.get("CONTENT_LENGTH","")
        if not isinstance(size,str) or not size.isascii() or not size.isdigit() or len(size)>4 or not 1<=int(size)<=MAX_BODY:
            return answer("413 Payload Too Large",{"error":"INVALID_LENGTH"})
        try:
            raw=env["wsgi.input"].read(int(size))
            if len(raw)!=int(size):raise ValueError("LENGTH")
            body=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object)
            if not isinstance(body,dict) or set(body)!={"preview_id","adults","children","on_request_accepted"}:
                raise ValueError("FIELDS")
            if (not isinstance(body["preview_id"],str) or not ID.fullmatch(body["preview_id"]) or
                type(body["adults"]) is not int or body["adults"]!=2 or
                type(body["children"]) is not int or body["children"]!=0 or
                type(body["on_request_accepted"]) is not bool):
                raise ValueError("PARTY_OR_ID")
        except (ValueError,TypeError,KeyError,UnicodeError,RecursionError,OSError):
            return answer("422 Unprocessable Entity",{"error":"INVALID_REQUEST"})
        try:
            with permit(buyer,body["preview_id"]):
                result=engine.get_authoritative_quote(body["preview_id"],buyer_id=buyer,
                    adults=2,children=0,on_request_accepted=body["on_request_accepted"])
                if (not isinstance(result,dict) or result.get("status")!="QUOTE_READY" or
                    result.get("source_preview_id")!=body["preview_id"] or result.get("booked") is not False or
                    result.get("contract_required") is not True or result.get("currency")!="RUB" or
                    type(result.get("total_rub")) is not int or not 0<result["total_rub"]<=100_000_000):
                    raise NotAvailable("Invalid quote result")
                public={k:result[k] for k in FIELDS}
            return answer("200 OK",public)
        except RateHold:
            return answer("429 Too Many Requests",{"error":"RETRY_LATER"})
        except BadOrder:
            return answer("422 Unprocessable Entity",{"error":"INVALID_REQUEST"})
        except NotAvailable:
            return answer("409 Conflict",{"error":"QUOTE_UNAVAILABLE"})
        except Exception:
            # Do not reflect secrets, raw supplier errors, session IDs or PII.
            return answer("503 Service Unavailable",{"error":"QUOTE_TEMPORARILY_UNAVAILABLE"})
    return app
