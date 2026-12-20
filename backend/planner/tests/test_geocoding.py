import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from planner.integrations.geocoding import (
    GeocodeResult,
    GeocodingNotConfiguredError,
    GeocodingServiceError,
    TomTomGeocoder,
)

SECRET = "SECRET-TOMTOM-KEY-123"


def result(label, lat=41.88, lon=-87.63, kind="Geography"):
    return {
        "type": kind,
        "address": {"freeformAddress": label},
        "position": {"lat": lat, "lon": lon},
    }


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        return self.responses.pop(0)


def geocoder(recorder, **kwargs):
    return TomTomGeocoder(
        SECRET,
        http_client=httpx.Client(transport=httpx.MockTransport(recorder)),
        sleep=lambda _s: None,
        **kwargs,
    )


def test_search_parameters_and_results():
    body = {"results": [result("Chicago, IL"), result("Chico, CA", 39.7, -121.8)]}
    recorder = Recorder(httpx.Response(200, json=body))
    results = geocoder(recorder).search("  Chic  ")
    request = recorder.requests[0]
    assert request.url.path.endswith("/search/2/search/Chic.json")
    assert request.url.params["countrySet"] == "US"
    assert request.url.params["typeahead"] == "true"
    assert results == [
        GeocodeResult("Chicago, IL", 41.88, -87.63, "region"),
        GeocodeResult("Chico, CA", 39.7, -121.8, "region"),
    ]


def test_query_cannot_change_the_url_path():
    recorder = Recorder(httpx.Response(200, json={"results": []}))
    geocoder(recorder).search("../../routing/1?x=#y")
    path = recorder.requests[0].url.raw_path.decode()
    assert path.startswith("/search/2/search/")
    assert "/routing/" not in path.split("/search/2/search/")[1].split(".json")[0].replace(
        "%2F", ""
    )
    assert "%2F" in path and "%3F" in path and "%23" in path


def test_duplicate_and_malformed_results_are_dropped():
    body = {
        "results": [
            result("Denver, CO"),
            result("Denver, CO"),
            {"type": "Geography", "address": {}},
            result("Downtown Denver, Denver, CO"),
        ]
    }
    results = geocoder(Recorder(httpx.Response(200, json=body))).search("Denver")
    assert [r.label for r in results] == ["Denver, CO", "Downtown Denver, Denver, CO"]


def test_results_are_cached_case_insensitively():
    recorder = Recorder(httpx.Response(200, json={"results": [result("Chicago, IL")]}))
    cached = geocoder(recorder, cache=LocMemCache("test-geo", {}))
    cached.search("Chicago")
    cached.search("chicago")
    assert len(recorder.requests) == 1


def test_failures_never_expose_the_key():
    recorder = Recorder(httpx.Response(403, json={"detailedError": {"message": "Forbidden"}}))
    with pytest.raises(GeocodingServiceError) as exc:
        geocoder(recorder).search("Chicago")
    assert SECRET not in str(exc.value)
    assert SECRET not in repr(geocoder(Recorder()))


def test_missing_key_is_not_configured():
    with pytest.raises(GeocodingNotConfiguredError):
        TomTomGeocoder("")


# --- API endpoint -----------------------------------------------------------------

URL = "/api/v1/geocode/"


class FakeGeocoder:
    def __init__(self):
        self.queries = []

    def search(self, query):
        self.queries.append(query)
        return [GeocodeResult("Chicago, IL", 41.8832, -87.6324, "region")]


@pytest.fixture
def fake_geocoder(monkeypatch):
    fake = FakeGeocoder()
    monkeypatch.setattr("planner.api.views.build_geocoder", lambda: fake)
    return fake


def test_endpoint_returns_suggestions(fake_geocoder):
    response = APIClient().get(URL, {"q": "Chic"})
    assert response.status_code == 200
    assert response.json() == {
        "results": [{"label": "Chicago, IL", "lat": 41.8832, "lon": -87.6324, "kind": "region"}]
    }


@pytest.mark.parametrize("query", ["", "ab", "x" * 101, "Chi\x00cago"])
def test_endpoint_validates_the_query(fake_geocoder, query):
    response = APIClient().get(URL, {"q": query})
    assert response.status_code == 400
    assert fake_geocoder.queries == []


def test_endpoint_reports_missing_configuration():
    response = APIClient().get(URL, {"q": "Chicago"})
    assert response.status_code == 503
    assert response.json()["code"] == "geocoding_not_configured"


def test_endpoint_hides_provider_failures(monkeypatch):
    class Failing:
        def search(self, _q):
            raise GeocodingServiceError("TomTom search failed: internal detail")

    monkeypatch.setattr("planner.api.views.build_geocoder", lambda: Failing())
    response = APIClient().get(URL, {"q": "Chicago"})
    assert response.status_code == 502
    assert "internal detail" not in response.content.decode()


def test_endpoint_has_a_shared_cap(monkeypatch, fake_geocoder):
    rates = {**api_settings.DEFAULT_THROTTLE_RATES, "geocode_global": "2/min"}
    monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
    statuses = [
        APIClient(REMOTE_ADDR=f"203.0.113.{n}").get(URL, {"q": "Chicago"}).status_code
        for n in range(1, 4)
    ]
    assert statuses == [200, 200, 429]
