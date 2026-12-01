"""OSRM road-routing client.

Any failure (not configured, timeout, connection error, non-200, OSRM code != "Ok",
no route) raises ``RoutingUnavailable``. Callers must surface "Routing service
unavailable" and must not substitute straight-line distance.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx


class RoutingUnavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Route:
    distance_km: float
    duration_min: float
    geometry: dict | None
    source: str = "osrm"

    def as_json(self) -> dict:
        return {"distance_km": round(self.distance_km, 2), "duration_min": round(self.duration_min, 1),
                "geometry": self.geometry, "source": self.source, "precision": "exact"}


LatLon = tuple[float, float]


class OSRMClient:
    def __init__(self, base_url: str | None, timeout_s: float = 6.0, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/") if base_url else None
        self.timeout_s = timeout_s
        self.transport = transport

    async def _get(self, path: str, params: dict) -> dict:
        if not self.base_url:
            raise RoutingUnavailable("routing service not configured")
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as c:
                r = await c.get(f"{self.base_url}{path}", params=params)
        except httpx.TimeoutException:
            raise RoutingUnavailable("routing service timed out") from None
        except httpx.HTTPError as e:
            raise RoutingUnavailable(f"routing service unreachable ({type(e).__name__})") from None
        if r.status_code != 200:
            raise RoutingUnavailable(f"routing service returned HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError:
            raise RoutingUnavailable("routing service returned invalid JSON") from None
        if data.get("code") != "Ok":
            raise RoutingUnavailable(f"routing service error: {data.get('code', 'unknown')}")
        return data

    @staticmethod
    def _coords(points: list[LatLon]) -> str:
        return ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)

    async def route(self, origin: LatLon, dest: LatLon) -> Route:
        data = await self._get(f"/route/v1/driving/{self._coords([origin, dest])}",
                               {"overview": "full", "geometries": "geojson", "alternatives": "false", "steps": "false"})
        routes = data.get("routes") or []
        if not routes or routes[0].get("distance") is None:
            raise RoutingUnavailable("no road route found")
        r = routes[0]
        return Route(r["distance"] / 1000.0, r["duration"] / 60.0, r.get("geometry"))

    async def table(self, origin: LatLon, dests: list[LatLon]) -> list[Route | None]:
        """Road distance/duration from one origin to many destinations in one call.
        Entries are None where OSRM finds no road connection (never estimated)."""
        if not dests:
            return []
        data = await self._get(f"/table/v1/driving/{self._coords([origin, *dests])}",
                               {"sources": "0", "annotations": "distance,duration"})
        dist = (data.get("distances") or [[]])[0]
        dur = (data.get("durations") or [[]])[0]
        if len(dist) != len(dests) + 1 or len(dur) != len(dests) + 1:
            raise RoutingUnavailable("routing service returned a malformed table")
        out: list[Route | None] = []
        for i in range(1, len(dests) + 1):
            if dist[i] is None or dur[i] is None:
                out.append(None)
            else:
                out.append(Route(dist[i] / 1000.0, dur[i] / 60.0, None))
        return out
