"""Sanitized supplier hold signal. Never includes request URLs or credentials."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil
from backend.order_engine import NotAvailable

HOLD_CODES=frozenset((401,403,429,503))
MIN_RETRY=1800
MAX_RETRY=31536000

class SupplierHold(NotAvailable):
    def __init__(self,status,retry_after=None,*,now=None):
        if type(status) is not int or status not in HOLD_CODES:
            raise ValueError("INVALID_PROVIDER_HOLD")
        now=now or datetime.now(timezone.utc)
        seconds=MIN_RETRY
        if isinstance(retry_after,str) and len(retry_after)<=128:
            value=retry_after.strip()
            try:
                if value.isascii() and value.isdecimal():
                    seconds=int(value)
                else:
                    stamp=parsedate_to_datetime(value)
                    if stamp.tzinfo is not None:
                        seconds=ceil((stamp-now).total_seconds())
            except (ValueError,TypeError,OverflowError,AttributeError):
                pass
        self.status=status
        self.seconds=max(MIN_RETRY,min(seconds,MAX_RETRY))
        super().__init__("SUPPLIER_HOLD")
