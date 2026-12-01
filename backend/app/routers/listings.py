"""Sender portal: facilities, by-product listings (CRUD), documents."""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import AuditEvent, record
from app.config import get_settings
from app.db import get_db
from app.domain import ReviewStatus, Role
from app.errors import ApiError, conflict, not_found, unprocessable
from app.models import Facility, Listing, ListingDocument, QuoteRequest
from app.schemas import FacilityIn, ListingIn, ListingPatch
from app.security.deps import ClientMeta, CurrentUser, client_meta, deny_ownership, get_current_user, require_roles
from app.services.deal_context import granted_listing_ids, load_bundle, parse_uuid, present, row_dict
from app.services.normalization import normalize

router = APIRouter(prefix="/api", tags=["sender"])
sender_only = require_roles(Role.SENDER)

ALLOWED_TYPES = {"application/pdf": b"%PDF", "image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff",
                 "text/csv": None, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": b"PK"}
SPEC_FIELDS = {"material_category", "raw_description", "quantity_tonnes", "unit_price_inr", "physical_state",
               "moisture_pct", "purity_pct", "chemical_composition"}


def _owned_facility(db: Session, user: CurrentUser, meta: ClientMeta, fid_raw: str) -> Facility:
    fid = parse_uuid(fid_raw)
    fac = db.get(Facility, fid) if fid else None
    if fac is None or fac.owner_id != user.id:
        if fac is not None:
            deny_ownership(user, meta, "facility", fid)
        raise not_found("Facility")
    return fac


def _owned_listing(db: Session, user: CurrentUser, meta: ClientMeta, lid_raw: str) -> Listing:
    lid = parse_uuid(lid_raw)
    listing = db.get(Listing, lid, with_for_update=True) if lid else None
    if listing is None or listing.owner_id != user.id:
        if listing is not None:
            deny_ownership(user, meta, "listing", lid)
        raise not_found("Listing")
    return listing


async def _normalize_into(listing: Listing) -> None:
    s = get_settings()
    res = await normalize(listing.raw_description, listing.material_category.value,
                          api_key=s.llm_api_key.get_secret_value() if s.llm_api_key else None,
                          base_url=s.llm_base_url, model=s.llm_model, timeout_s=s.llm_timeout_s)
    listing.normalized = res.as_json()
    listing.normalization_method = res.method
    listing.normalization_model = res.model
    listing.normalization_note = res.note


# ---------------------------------------------------------------- facilities
@router.get("/facilities/mine")
def my_facilities(user: CurrentUser = Depends(sender_only), db: Session = Depends(get_db)):
    return [row_dict(f) | {"id": str(f.id), "owner_id": str(f.owner_id)}
            for f in db.scalars(select(Facility).where(Facility.owner_id == user.id).order_by(Facility.created_at))]


@router.post("/facilities", status_code=201)
def create_facility(body: FacilityIn, user: CurrentUser = Depends(sender_only), db: Session = Depends(get_db)):
    f = Facility(owner_id=user.id, **body.model_dump())
    db.add(f)
    db.flush()
    return row_dict(f) | {"id": str(f.id), "owner_id": str(f.owner_id)}


# ---------------------------------------------------------------- listings
@router.get("/listings/mine")
def my_listings(user: CurrentUser = Depends(sender_only), db: Session = Depends(get_db)):
    out = []
    for l in db.scalars(select(Listing).where(Listing.owner_id == user.id).order_by(Listing.created_at.desc())):
        b = load_bundle(db, l.id)
        out.append(present(user, *b, has_grant=False))  # type: ignore[misc]
    return out


@router.post("/listings", status_code=201)
async def create_listing(body: ListingIn, user: CurrentUser = Depends(sender_only), db: Session = Depends(get_db),
                         meta: ClientMeta = Depends(client_meta)):
    fac = _owned_facility(db, user, meta, body.facility_id)
    data = body.model_dump(exclude={"facility_id"})
    listing = Listing(owner_id=user.id, facility_id=fac.id, **data)
    await _normalize_into(listing)
    db.add(listing)
    db.flush()
    return present(user, listing, fac, [], has_grant=False)


@router.get("/listings/{listing_id}")
def get_listing(listing_id: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    lid = parse_uuid(listing_id)
    b = load_bundle(db, lid) if lid else None
    if b is None:
        raise not_found("Listing")
    listing = b[0]
    if listing.status.value != "active" and listing.owner_id != user.id and user.role != Role.TECHNICAL_REVIEWER:
        raise not_found("Listing")
    grant = user.role == Role.RECEIVER and bool(granted_listing_ids(db, user.id, [listing.id]))
    return present(user, *b, has_grant=grant)


@router.patch("/listings/{listing_id}")
async def update_listing(listing_id: str, body: ListingPatch, user: CurrentUser = Depends(sender_only),
                         db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    listing = _owned_listing(db, user, meta, listing_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(listing, k, v)
    if "raw_description" in changes or "material_category" in changes:
        await _normalize_into(listing)
    if SPEC_FIELDS & changes.keys() and listing.review_status != ReviewStatus.PENDING:
        listing.review_status = ReviewStatus.PENDING   # material facts changed -> needs fresh review
    listing.updated_at = datetime.now(timezone.utc)
    b = load_bundle(db, listing.id)
    return present(user, *b, has_grant=False)  # type: ignore[misc]


@router.delete("/listings/{listing_id}", status_code=204)
def delete_listing(listing_id: str, user: CurrentUser = Depends(sender_only), db: Session = Depends(get_db),
                   meta: ClientMeta = Depends(client_meta)):
    listing = _owned_listing(db, user, meta, listing_id)
    if db.scalar(select(func.count()).select_from(QuoteRequest).where(QuoteRequest.listing_id == listing.id)):
        raise conflict("This listing has quote requests; close it instead of deleting (status: closed).")
    for d in db.scalars(select(ListingDocument).where(ListingDocument.listing_id == listing.id)):
        _storage_path(d.storage_key).unlink(missing_ok=True)
    db.delete(listing)


# ---------------------------------------------------------------- documents
def _storage_path(key: str) -> Path:
    base = Path(get_settings().upload_dir).resolve()
    p = (base / key).resolve()
    if base not in p.parents:
        raise ApiError(400, "bad_path", "Invalid storage key.")
    return p


@router.post("/listings/{listing_id}/documents", status_code=201)
async def upload_document(listing_id: str, file: UploadFile = File(...), user: CurrentUser = Depends(sender_only),
                          db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    listing = _owned_listing(db, user, meta, listing_id)
    s = get_settings()
    ctype = (file.content_type or "").split(";")[0].strip().lower()
    if ctype not in ALLOWED_TYPES:
        raise unprocessable("Unsupported file type.", {"allowed": sorted(ALLOWED_TYPES)})
    data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise ApiError(413, "too_large", f"File exceeds {s.max_upload_mb} MB.")
    magic = ALLOWED_TYPES[ctype]
    if magic and not data.startswith(magic):
        raise unprocessable("File content does not match its declared type.")
    key = f"{listing.id}/{secrets.token_hex(16)}"
    path = _storage_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    safe_name = "".join(ch for ch in (file.filename or "document") if ch.isalnum() or ch in "._- ")[:120] or "document"
    doc = ListingDocument(listing_id=listing.id, filename=safe_name, content_type=ctype, size_bytes=len(data),
                          sha256=hashlib.sha256(data).hexdigest(), storage_key=key, uploaded_by=user.id)
    db.add(doc)
    db.flush()
    return {"id": str(doc.id), "filename": doc.filename, "content_type": ctype, "size_bytes": doc.size_bytes}


@router.get("/listings/{listing_id}/documents/{doc_id}")
def download_document(listing_id: str, doc_id: str, user: CurrentUser = Depends(get_current_user),
                      db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    lid, did = parse_uuid(listing_id), parse_uuid(doc_id)
    doc = db.get(ListingDocument, did) if did else None
    listing = db.get(Listing, lid) if lid else None
    if doc is None or listing is None or doc.listing_id != listing.id:
        raise not_found("Document")
    allowed = (listing.owner_id == user.id or user.role == Role.TECHNICAL_REVIEWER or
               (user.role == Role.RECEIVER and granted_listing_ids(db, user.id, [listing.id])))
    if not allowed:  # sealed: documents can identify the seller
        deny_ownership(user, meta, "listing_document", doc.id)
        raise not_found("Document")
    record(AuditEvent.DOCUMENT_ACCESSED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
           user_agent=meta.user_agent, target_type="listing_document", target_id=doc.id,
           details={"listing_id": str(listing.id)})
    return FileResponse(_storage_path(doc.storage_key), media_type=doc.content_type, filename=doc.filename,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
