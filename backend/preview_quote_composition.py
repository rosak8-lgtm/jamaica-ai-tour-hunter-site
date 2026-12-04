"""Compose verified local BG catalog, durable quotes and HTTP API.
No supplier transport, session issuance or pacing implementation is invented.
Production callers must supply those reviewed adapters explicitly.
"""
import os
import re
import stat
from pathlib import Path
from datetime import datetime, timezone
from backend.customer_inquiry_catalog import LocalCatalog
from backend.sqlite_order_repository import SqliteOrders
from backend.preview_quote_engine import PreviewQuoteEngine
from backend.preview_quote_api import create_app

class VerifiedQuoteRepository:
    def __init__(self, catalog_root, db_path, *, clock=None):
        root=Path(catalog_root)
        db=Path(db_path)
        self.catalog=LocalCatalog(root)
        if not db.is_absolute() or db.resolve()!=db or db.is_relative_to(root):
            raise ValueError("PRIVATE_DB_OUTSIDE_CATALOG_REQUIRED")
        parent=db.parent
        st=parent.stat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise ValueError("PRIVATE_DB_DIRECTORY_REQUIRED")
        if db.exists():
            st=db.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
                raise ValueError("PRIVATE_DB_REQUIRED")
        self.store=SqliteOrders(db)
        self.clock=clock or (lambda:datetime.now(timezone.utc))
    def get_preview(self,pid):
        if not isinstance(pid,str) or not re.fullmatch(r"p_[a-f0-9]{24}",pid):
            return None
        row=self.catalog(pid,self.clock())
        if not row or not isinstance(row.get("hotel_id"),str) or not re.fullmatch(r"[0-9]{7,20}",row["hotel_id"]):
            return None
        return row
    def save_verified_offer(self,offer):
        self.store.save_verified_offer(offer)
    def get_offer_for_buyer(self,key,buyer):
        return self.store.get_offer_for_buyer(key,buyer)

def build_quote_app(*,catalog_root,db_path,supplier,authenticate,permit,enabled=False):
    if not callable(getattr(supplier,"check_preview",None)):
        raise ValueError("AUTHORIZED_SUPPLIER_REQUIRED")
    repo=VerifiedQuoteRepository(catalog_root,db_path)
    engine=PreviewQuoteEngine(repo,supplier)
    return create_app(engine,authenticate,permit,enabled=enabled,
                      quote_lookup=repo.get_offer_for_buyer)
