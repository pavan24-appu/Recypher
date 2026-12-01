"""OSRM client: real road metrics are parsed; every failure mode raises RoutingUnavailable
and no distance is fabricated."""
import asyncio

import pytest

httpx = pytest.importorskip("httpx")
from app.services.osrm import OSRMClient, RoutingUnavailable  # noqa: E402

O, D = (13.023, 77.029), (13.431, 77.056)


def client(handler):
    return OSRMClient("http://osrm.test", 1.0, transport=httpx.MockTransport(handler))


def test_route_parsed():
    def h(req):
        assert "/route/v1/driving/77.029000,13.023000;77.056000,13.431000" in str(req.url)
        return httpx.Response(200, json={"code": "Ok", "routes": [{"distance": 52340.0, "duration": 3900.0,
                                         "geometry": {"type": "LineString", "coordinates": [[77.029, 13.023], [77.056, 13.431]]}}]})
    r = asyncio.run(client(h).route(O, D))
    assert r.distance_km == pytest.approx(52.34) and r.duration_min == pytest.approx(65.0)


def test_table_none_for_unroutable_pairs():
    h = lambda req: httpx.Response(200, json={"code": "Ok", "distances": [[0, 52340.0, None]], "durations": [[0, 3900.0, None]]})
    out = asyncio.run(client(h).table(O, [D, (12.0, 76.0)]))
    assert out[0].distance_km == pytest.approx(52.34) and out[1] is None


@pytest.mark.parametrize("handler,needle", [
    (lambda req: (_ for _ in ()).throw(httpx.ConnectTimeout("t")), "timed out"),
    (lambda req: (_ for _ in ()).throw(httpx.ConnectError("refused")), "unreachable"),
    (lambda req: httpx.Response(502, text="bad gateway"), "HTTP 502"),
    (lambda req: httpx.Response(200, json={"code": "NoRoute", "routes": []}), "NoRoute"),
    (lambda req: httpx.Response(200, text="not json"), "invalid JSON"),
])
def test_failures_raise_unavailable(handler, needle):
    with pytest.raises(RoutingUnavailable) as e:
        asyncio.run(client(handler).route(O, D))
    assert needle in e.value.reason


def test_not_configured():
    with pytest.raises(RoutingUnavailable):
        asyncio.run(OSRMClient(None).route(O, D))
