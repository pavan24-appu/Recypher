"""Technical Material Review workbench (technical_reviewer only).

Statuses describe information completeness. The API offers no endpoint, field or status
that certifies safety, chemical compatibility or regulatory compliance.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEvent, record
from app.db import get_db
from app.domain import REVIEW_DISCLAIMER, ListingStatus, ReviewStatus, Role
from app.errors import not_found
from app.models import Listing, ReviewAnnotation, ReviewStatusHistory, User
from app.schemas import AnnotationIn, ReviewStatusIn
from app.security.deps import ClientMeta, CurrentUser, client_meta, require_roles
from app.services.deal_context import load_bundle, parse_uuid, present
from app.services.matching import SPEC_FIELDS

router = APIRouter(prefix="/api/review", tags=["review"])
reviewer_only = require_roles(Role.TECHNICAL_REVIEWER)

DECLARED_FIELDS = ("quantity_tonnes", "unit_price_inr", *SPEC_FIELDS, "available_from")


@router.get("/queue")
def queue(status: ReviewStatus | None = Query(None), _: CurrentUser = Depends(reviewer_only),
          db: Session = Depends(get_db)):
    stmt = select(Listing).where(Listing.status != ListingStatus.CLOSED).order_by(Listing.updated_at.asc())
    if status:
        stmt = stmt.where(Listing.review_status == status)
    out = []
    for l in db.scalars(stmt.limit(200)):
        missing = [f for f in DECLARED_FIELDS if getattr(l, f) in (None, {}, [])]
        out.append({"id": str(l.id), "material_category": l.material_category.value,
                    "review_status": l.review_status.value, "missing_count": len(missing),
                    "normalization_method": l.normalization_method, "updated_at": l.updated_at.isoformat(),
                    "is_sample": l.is_sample})
    return {"items": out, "disclaimer": REVIEW_DISCLAIMER}


@router.get("/listings/{listing_id}")
def workbench(listing_id: str, user: CurrentUser = Depends(reviewer_only), db: Session = Depends(get_db)):
    lid = parse_uuid(listing_id)
    b = load_bundle(db, lid) if lid else None
    if b is None:
        raise not_found("Listing")
    listing, fac, docs = b
    view = present(user, listing, fac, docs, has_grant=False)   # identity sealed for reviewers
    view["documents"] = [{"id": str(d.id), "filename": d.filename, "content_type": d.content_type,
                          "size_bytes": d.size_bytes, "sha256": d.sha256} for d in docs]
    declared = {f: getattr(listing, f) for f in DECLARED_FIELDS}
    declared = {k: (v.value if hasattr(v, "value") else (str(v) if v is not None and not isinstance(v, dict) else v))
                for k, v in declared.items()}
    anns = db.execute(select(ReviewAnnotation, User.display_name).join(User, User.id == ReviewAnnotation.reviewer_id)
                      .where(ReviewAnnotation.listing_id == listing.id).order_by(ReviewAnnotation.created_at)).all()
    hist = db.scalars(select(ReviewStatusHistory).where(ReviewStatusHistory.listing_id == listing.id)
                      .order_by(ReviewStatusHistory.changed_at)).all()
    return {
        "listing": view,
        "raw_description": view["raw_description"],          # verbatim (identifier-scrubbed)
        "normalized": {"attributes": listing.normalized, "method": listing.normalization_method,
                       "model": listing.normalization_model, "note": listing.normalization_note},
        "declared_specs": declared,
        "missing_fields": [k for k, v in declared.items() if v in (None, {}, [])],
        "annotations": [{"id": str(a.id), "field": a.field, "note": a.note, "reviewer": name,
                         "created_at": a.created_at.isoformat()} for a, name in anns],
        "status_history": [{"from": h.from_status.value, "to": h.to_status.value, "note": h.note,
                            "changed_at": h.changed_at.isoformat()} for h in hist],
        "allowed_statuses": [s.value for s in ReviewStatus],
        "disclaimer": REVIEW_DISCLAIMER,
    }


@router.post("/listings/{listing_id}/annotations", status_code=201)
def annotate(listing_id: str, body: AnnotationIn, user: CurrentUser = Depends(reviewer_only),
             db: Session = Depends(get_db)):
    lid = parse_uuid(listing_id)
    if not lid or db.get(Listing, lid) is None:
        raise not_found("Listing")
    a = ReviewAnnotation(listing_id=lid, reviewer_id=user.id, field=body.field, note=body.note)
    db.add(a)
    db.flush()
    return {"id": str(a.id), "field": a.field, "note": a.note}


@router.post("/listings/{listing_id}/status")
def set_status(listing_id: str, body: ReviewStatusIn, user: CurrentUser = Depends(reviewer_only),
               db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    lid = parse_uuid(listing_id)
    l = db.get(Listing, lid, with_for_update=True) if lid else None
    if l is None:
        raise not_found("Listing")
    old = l.review_status
    if old != body.status:
        l.review_status = body.status
        l.updated_at = datetime.now(timezone.utc)
        db.add(ReviewStatusHistory(listing_id=l.id, reviewer_id=user.id, from_status=old, to_status=body.status,
                                   note=body.note))
        db.flush()
        record(AuditEvent.REVIEW_STATUS_CHANGED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
               user_agent=meta.user_agent, target_type="listing", target_id=l.id,
               details={"from": old.value, "to": body.status.value})
    return {"id": str(l.id), "review_status": l.review_status.value, "disclaimer": REVIEW_DISCLAIMER}
