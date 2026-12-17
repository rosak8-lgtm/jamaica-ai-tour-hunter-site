"""Read-only ranking hints from BG's documented city-scoped minprice XML.

Only an authorized common controller may obtain the response. The caller
must establish genuine provenance before passing bytes and receipt metadata.
This module performs no transport, never follows response URLs, and does not
certify a price, availability, badge or green-flight indicators.
"""
from datetime import datetime, timedelta
import hashlib
import re
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as ET

from scripts.bg_registry_health import stamp

LIMIT = 2_000_000
MAX_ENTRIES = 10_000
ID = re.compile(r"[0-9]{7,25}\Z")
DATE = re.compile(r"[0-9]{2}\.[0-9]{2}\.20[0-9]{2}\Z")
URL = "https://export.bgoperator.ru/yandex?action=minprice&cityId="
MAX_AGE = timedelta(minutes=15)


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def ident(s):
    need(type(s) is str and ID.fullmatch(s), "MINPRICE_ID")
    return s


def day(s):
    need(type(s) is str and DATE.fullmatch(s), "MINPRICE_DATE")
    return datetime.strptime(s, "%d.%m.%Y").date().isoformat()


def value(node, tag):
    children = node.findall(tag)
    need(len(children) == 1 and len(children[0]) == 0
         and isinstance(children[0].text, str), "MINPRICE_FIELD")
    return children[0].text.strip()


def parse_link(link):
    # Legacy links in the documented feed can be HTTP. They are parsed as
    # identifiers only; there is no network client and no returned URL.
    need(len(link) <= 4096 and not any(ord(c) < 33 or ord(c) == 127 for c in link),
         "MINPRICE_LINK")
    p = urlsplit(link)
    need(p.scheme in ("http", "https") and p.netloc == "www.bgoperator.ru"
         and p.path in ("/main5.shtml", "/price.shtml") and not p.fragment,
         "MINPRICE_LINK")
    q = parse_qs(p.query, keep_blank_values=True, max_num_fields=100)
    def one(k):
        v = q.get(k, [])
        need(len(v) == 1, "MINPRICE_LINK_FIELD")
        return v[0]
    need(one("action") == "price", "MINPRICE_LINK_ACTION")
    return ident(one("flt2")), ident(one("flt")), ident(one("id_price")), day(one("data"))


def hints(raw, receipt, *, now):
    """Return exact (origin, country, list, ISO day, nights) hint keys.

    SHA-256 checks association only, not authenticity. Completion age is the
    age of the received document, not the age of an individual tour price.
    """
    need(isinstance(now, datetime) and now.tzinfo is not None, "MINPRICE_CLOCK")
    need(type(raw) is bytes and 0 < len(raw) <= LIMIT, "MINPRICE_SIZE")
    need(type(receipt) is dict and receipt.get("schema") == "jamaica.bg.minprice.receipt.v1",
         "MINPRICE_RECEIPT")
    origin = ident(receipt.get("origin_id"))
    need(receipt.get("url") == URL + origin and type(receipt.get("http_status")) is int
         and receipt["http_status"] == 200 and type(receipt.get("redirect_count")) is int
         and receipt["redirect_count"] == 0 and receipt.get("body_sha256") == hashlib.sha256(raw).hexdigest(),
         "MINPRICE_RECEIPT_SCOPE")
    observed = stamp(receipt.get("completed_at_utc"))
    need(observed <= now, "MINPRICE_FUTURE")
    if now - observed > MAX_AGE:
        return set(), "STALE_REFERENCE_IGNORED"
    # Restrict encoding and reject DTD/ENTITY before parsing, including
    # UTF-16/NUL tricks. No XML external resource resolution is needed.
    source = raw.decode("utf-8-sig")
    need("\x00" not in source and "<!" not in source, "MINPRICE_XML_DECLARATION")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as exc:
        raise ValueError("MINPRICE_XML") from exc
    need(root.tag == "root" and len(root) <= MAX_ENTRIES, "MINPRICE_ROOT")
    result = set()
    for row in root:
        need(row.tag == "entry", "MINPRICE_ENTRY")
        city = ident(value(row, "city"))
        country = ident(value(row, "country/id"))
        departure = day(value(row, "date"))
        nights = value(row, "duration")
        need(re.fullmatch(r"[0-9]{1,3}", nights) and 1 <= int(nights) <= 180, "MINPRICE_NIGHTS")
        oid, cid, pid, date = parse_link(value(row, "url"))
        need((city, country, departure) == (oid, cid, date) and origin == oid,
             "MINPRICE_SCOPE_MISMATCH")
        if int(nights) >= 3:
            result.add((oid, cid, pid, date, int(nights)))
    return result, "REFERENCE_HINTS_ONLY"
