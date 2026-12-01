"""Small geometry helpers (pure).

``geodesic_km`` is used ONLY for privacy masking (trimming route geometry near a
sealed seller) and coarse bucketing. It is never used as, or substituted for, road
distance — road distance comes exclusively from OSRM.
"""
from __future__ import annotations

import math

EARTH_R_KM = 6371.0088


def geodesic_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R_KM * math.asin(math.sqrt(a))


def grid_cell_centroid(lat: float, lon: float, cell_deg: float = 0.1) -> tuple[float, float]:
    """Snap to the centre of a fixed grid cell (~11 km at 0.1°). Deterministic, so repeated
    queries cannot be averaged to recover the true point (unlike random jitter)."""
    clat = (math.floor(lat / cell_deg) + 0.5) * cell_deg
    clon = (math.floor(lon / cell_deg) + 0.5) * cell_deg
    return round(clat, 4), round(clon, 4)
