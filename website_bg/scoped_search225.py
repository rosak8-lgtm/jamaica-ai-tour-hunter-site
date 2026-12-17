"""BG multi-origin catalog/price binding; laboratory only, no network or publication.

Registry and response bytes establish local correlation, never authorization.
Existing Irkutsk replay schema and production launchers remain untouched.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from hashlib import sha256
import gzip
import io
import json
from zoneinfo import ZoneInfo
from scripts.bg_origin_scope import Scope
from scripts.bg_registry_health import registry_health, stamp

UTC = timezone.utc
CATALOG_TTL = 86400
MAX_WIRE = 6_000_000

def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def clock(epoch):
    require(type(epoch) is int and epoch > 0, "INVALID_CLOCK")
    return datetime.fromtimestamp(epoch, UTC)

def flags():
    return dict(network_admission=False, publication_allowed=False, bookable=False, verified_offers=0)

def decoded(response):
    raw = response.read(MAX_WIRE + 1)
    require(len(raw) <= MAX_WIRE, "BODY_LIMIT")
    encoding = (response.headers.get("Content-Encoding") or "").lower()
    if encoding == "gzip":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as source:
            raw = source.read(MAX_WIRE * 5 + 1)
    else:
        require(encoding in ("", "identity"), "ENCODING")
    require(len(raw) <= MAX_WIRE * 5, "BODY_LIMIT")
    return raw

@dataclass(frozen=True)
class BoundScope:
    scope: Scope
    registry_sha256: str
    observed: int
    expires: int

    @classmethod
    def from_registry(cls, registry, origin_id, country_id, now):
        health = registry_health(registry, clock(now))
        seen = stamp(health["observed_at_utc"]).timestamp()
        require(health["status"] == "CURRENT" and seen <= now < seen + CATALOG_TTL,
                "REGISTRY_NOT_CURRENT")
        scope = Scope.from_registry(registry, origin_id, country_id)
        return cls(scope, sha256(canonical(registry)).hexdigest(), int(seen), int(seen + CATALOG_TTL))

    def check(self, now):
        clock(now)
        require(self.observed <= now < self.expires, "REGISTRY_NOT_CURRENT")

    def identity(self):
        return (self.scope.origin_id, self.scope.country_id)

    def files_path(self, now):
        self.check(now)
        return "/yandex?" + self.scope.files_query()

    def parse_files(self, response, now):
        import country_queue
        self.check(now)
        today = clock(now).astimezone(ZoneInfo("Asia/Irkutsk")).date()
        result = country_queue.catalog_refs(decoded(response), self.scope.country,
                  self.scope.country_id, today, origin_id=self.scope.origin_id)
        # Same-day references remain held; legacy date convention unchanged.
        return FilesReceipt(self, now, canonical(result))

@dataclass(frozen=True)
class FilesReceipt:
    bound: BoundScope
    observed: int
    raw_result: bytes

    def check(self, now):
        self.bound.check(now)
        require(self.bound.observed <= self.observed <= now < self.observed + CATALOG_TTL,
                "FILES_NOT_CURRENT")

    def result(self):
        return json.loads(self.raw_result)

    def price(self, price_id, day, now):
        self.check(now)
        data = self.result()
        scope = self.bound.scope
        require(data["country_id"] == scope.country_id and data["country"] == scope.country,
                "FILES_SCOPE")
        refs = [r for r in data["refs"] if r["id_price"] == price_id and r["date"] == day]
        require(len(refs) == 1, "REFERENCE_NOT_UNIQUE")
        request = ScopedPrice(self, canonical(refs[0]))
        request.check(now)
        return request

@dataclass(frozen=True)
class ScopedFiles:
    bound: BoundScope
    operation = "files"

    def check(self, now):
        self.bound.check(now)

    def path(self, now):
        return self.bound.files_path(now)

    def parse(self, response, now):
        return self.bound.parse_files(response, now)

@dataclass(frozen=True)
class ScopedPrice:
    files: FilesReceipt
    raw_ref: bytes
    operation = "price"

    def route(self):
        return json.loads(self.raw_ref)

    def check(self, now):
        from datetime import date
        self.files.check(now)
        ref = self.route()
        scope = self.files.bound.scope
        require(ref in self.files.result()["refs"] and ref["country_id"] == scope.country_id
                and ref["country"] == scope.country, "REFERENCE_SCOPE")
        day = date.fromisoformat(ref["date"])
        # Conservative legacy day boundary; city-local date policy remains future work.
        require(day.isoformat() == ref["date"] and day > clock(now).astimezone(ZoneInfo("Asia/Irkutsk")).date(),
                "DEPARTURE_NOT_FUTURE")
        nights = ref["advertised_nights"]
        require(type(nights) is list and bool(nights) and all(type(n) is int and 3 <= n <= 180 for n in nights)
                and nights == sorted(set(nights)), "DURATIONS")

    def key(self):
        ref = self.route()
        return (*self.files.bound.identity(), ref["id_price"], ref["date"])

    def path(self, now):
        import price_sample_step2
        self.check(now)
        return price_sample_step2.price_path(self.route(), origin_id=self.files.bound.scope.origin_id)

    def parse(self, response, now):
        import price_sample_step2
        self.check(now)
        result = price_sample_step2.parse_price(response, self.route(), origin_id=self.files.bound.scope.origin_id)
        return {"schema": "jamaica.bg.scoped-price-lab.v1", "scope": asdict(self.files.bound.scope),
                "registry_sha256": self.files.bound.registry_sha256,
                "files_result_sha256": sha256(self.files.raw_result).hexdigest(),
                "observed_at_utc": clock(now).isoformat(), "result": result,
                "classification": "LOCAL_CORRELATION_NOT_OFFERS", **flags()}
