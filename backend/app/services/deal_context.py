"""DB-aware glue for disclosure (grants) and per-viewer listing presentation."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit import AuditEvent, record
from app.config import get_settings
from app.models import DisclosureGrant, Facility, Listing, ListingDocument
from app.security.deps import ClientMeta, CurrentUser
from app.services.redaction import Viewer, present_listing


def row_dict(obj) -> dict:
    d = {c.key: getattr(obj, c.key) for c in obj.__table__.columns if hasattr(obj, c.key)}
    for k, v in list(d.items()):
        if hasattr(v, "value") and not isinstance(v, (int, float)):
            d[k] = v.value  # enums -> plain values
    return d


def parse_uuid(raw: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


def load_bundle(db: Session, listing_id: uuid.UUID) -> tuple[Listing, Facility, list[ListingDocument]] | None:
    listing = db.get(Listing, listing_id)
    if listing is None:
        return None
    facility = db.get(Facility, listing.facility_id)
    docs = list(db.scalars(select(ListingDocument).where(ListingDocument.listing_id == listing_id)
                           .order_by(ListingDocument.uploaded_at)))
    return listing, facility, docs  # type: ignore[return-value]


def granted_listing_ids(db: Session, receiver_id: uuid.UUID, listing_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not listing_ids:
        return set()
    rows = db.execute(select(DisclosureGrant.listing_id).where(
        DisclosureGrant.receiver_id == receiver_id, DisclosureGrant.listing_id.in_(listing_ids)))
    return {r[0] for r in rows}


def present(user: CurrentUser, listing: Listing, facility: Facility, docs: list[ListingDocument],
            has_grant: bool) -> dict:
    return present_listing(
        row_dict(listing), row_dict(facility), Viewer(str(user.id), user.role.value),
        has_grant=has_grant, alias_key=get_settings().token_pepper.get_secret_value().encode(),
        documents=[row_dict(d) for d in docs])


def grant_disclosure(db: Session, user: CurrentUser, meta: ClientMeta, listing: Listing, reason: str,
                     requirement_id: uuid.UUID | None) -> bool:
    """Create a disclosure grant if none exists. Returns True when this call unsealed the seller."""
    res = db.execute(text("""INSERT INTO disclosure_grants (receiver_id, listing_id, reason)
                             VALUES (:r, :l, :reason) ON CONFLICT DO NOTHING"""),
                     {"r": user.id, "l": listing.id, "reason": reason})
    unsealed = res.rowcount == 1
    if unsealed:
        db.commit()  # persist the grant before the (separately committed) audit event
        record(AuditEvent.SELLER_UNSEALED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
               user_agent=meta.user_agent, target_type="listing", target_id=listing.id,
               details={"trigger": reason, "requirement_id": str(requirement_id) if requirement_id else None,
                        "facility_id": str(listing.facility_id)})
    return unsealed
