"""Domain vocabulary shared by every layer.

Pure module: no framework or database imports, so it is safe to import from tests
and from the pure service modules.
"""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    SENDER = "sender"                      # by-product generator / supplier
    RECEIVER = "receiver"                  # industrial buyer
    TECHNICAL_REVIEWER = "technical_reviewer"


class MaterialCategory(str, Enum):
    FLY_ASH = "Fly ash"
    BOTTOM_ASH = "Bottom ash"
    BLAST_FURNACE_SLAG = "Blast furnace slag"
    STEEL_SLAG = "Steel slag"
    BAGASSE = "Bagasse"
    RICE_HUSK = "Rice husk"
    FOUNDRY_SAND = "Foundry sand"
    SCRAP_METAL = "Scrap metal"
    WASTE_HEAT = "Waste heat"
    OTHER = "Other industrial by-products"


class PhysicalState(str, Enum):
    POWDER = "powder"
    GRANULAR = "granular"
    LUMPY = "lumpy"
    SLUDGE = "sludge"
    FIBROUS = "fibrous"
    SOLID_PIECES = "solid_pieces"
    THERMAL = "thermal"
    OTHER = "other"


class ListingStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    CLOSED = "closed"


class ReviewStatus(str, Enum):
    PENDING = "Technical review pending"
    COMPLETE = "Information complete"
    MORE_INFO = "More information required"
    LAB_RECOMMENDED = "Laboratory verification recommended"


class QuoteStatus(str, Enum):
    PENDING = "Pending"
    ACCEPTED = "Accepted"
    REJECTED = "Rejected"
    COMPLETED = "Completed"


class MatchTier(str, Enum):
    POTENTIAL = "Potential Match"
    VERIFY = "Requires Technical Verification"
    INSUFFICIENT = "Insufficient Information"


# Who may move a quote request from one status to the next.
QUOTE_TRANSITIONS: dict[QuoteStatus, dict[QuoteStatus, frozenset[Role]]] = {
    QuoteStatus.PENDING: {
        QuoteStatus.ACCEPTED: frozenset({Role.SENDER}),
        QuoteStatus.REJECTED: frozenset({Role.SENDER}),
    },
    QuoteStatus.ACCEPTED: {
        QuoteStatus.COMPLETED: frozenset({Role.SENDER, Role.RECEIVER}),
    },
    QuoteStatus.REJECTED: {},
    QuoteStatus.COMPLETED: {},
}

MATCH_DISCLAIMER = (
    "Preliminary recommendation only. Scores are computed from information declared by "
    "suppliers and have not been independently verified. Missing specifications are "
    "treated as unknown, never as confirmed compatibility. Recypher does not certify "
    "material safety, chemical compatibility or regulatory compliance."
)

REVIEW_DISCLAIMER = (
    "Technical review statuses describe the completeness of submitted information only. "
    "They are not a certification of safety, chemical compatibility, fitness for purpose "
    "or regulatory compliance. Laboratory testing by an accredited facility is the "
    "buyer's responsibility."
)

FREIGHT_RATE_DISCLAIMER = (
    "Demonstration assumption — not an official logistics quote. Actual freight depends on "
    "carrier, lane, season, tolls, loading and return-load availability."
)

SAMPLE_LABEL = "Sample data — illustrative only"
