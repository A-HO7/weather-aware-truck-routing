"""Place search (geocoding) through TomTom's Search API.

Used by the origin/destination autocomplete. Results are limited to the United
States and cached, because every keystroke-driven lookup counts against the
provider's quota.
"""

import hashlib
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

import httpx
from django.core.cache import BaseCache

from planner.integrations.http import error_reason, get_with_retries, new_client
from planner.integrations.routing import TOMTOM_BASE_URL

GEOCODE_CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_RESULTS = 5
_RESULT_TYPES = {"Geography": "region", "Point Address": "address", "Street": "street"}


class GeocodingServiceError(Exception):
    """Place search failed."""


class GeocodingNotConfiguredError(GeocodingServiceError):
    """No geocoding credentials are configured."""


@dataclass(frozen=True)
class GeocodeResult:
    label: str
    lat: float
    lon: float
    kind: str


def normalize_query(query: str) -> str:
    return " ".join(query.split()).strip()


class TomTomGeocoder:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = TOMTOM_BASE_URL,
        http_client: httpx.Client | None = None,
        cache: BaseCache | None = None,
        max_attempts: int = 2,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not api_key:
            raise GeocodingNotConfiguredError("TOMTOM_API_KEY is not set.")
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.http = http_client or new_client()
        self.cache = cache
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep

    def __repr__(self) -> str:  # never show the key in debug output
        return f"TomTomGeocoder(base_url={self.base_url!r})"

    def search(self, query: str) -> list[GeocodeResult]:
        query = normalize_query(query)
        cache_key = "tomtom:geocode:v1:" + hashlib.sha256(query.lower().encode()).hexdigest()
        if self.cache and (cached := self.cache.get(cache_key)) is not None:
            return cached

        # quote(safe="") encodes "/", "?", "#" so the query cannot change the URL path.
        url = f"{self.base_url}/search/2/search/{quote(query, safe='')}.json"
        params = {
            "key": self._api_key,
            "countrySet": "US",
            "typeahead": "true",
            "limit": MAX_RESULTS,
            "idxSet": "Geo,PAD,Addr,Str",
        }
        response = get_with_retries(
            self.http,
            url,
            params,
            provider="TomTom search",
            error=GeocodingServiceError,
            max_attempts=self.max_attempts,
            backoff_seconds=self.backoff_seconds,
            sleep=self.sleep,
        )
        if response.status_code in (401, 403):
            raise GeocodingServiceError(
                f"TomTom rejected the API key (HTTP {response.status_code})."
            )
        if response.status_code != 200:
            raise GeocodingServiceError(f"TomTom search failed: {error_reason(response)}")

        results = parse_results(response)
        if self.cache:
            self.cache.set(cache_key, results, GEOCODE_CACHE_TTL_SECONDS)
        return results


def parse_results(response: httpx.Response) -> list[GeocodeResult]:
    try:
        raw_results = response.json()["results"]
    except (KeyError, TypeError, ValueError) as exc:
        raise GeocodingServiceError("TomTom search returned an unexpected response.") from exc

    results: list[GeocodeResult] = []
    seen: set[str] = set()
    for raw in raw_results:
        try:
            label = str(raw["address"]["freeformAddress"]).strip()[:200]
            lat, lon = float(raw["position"]["lat"]), float(raw["position"]["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not label or label in seen or not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        seen.add(label)
        results.append(GeocodeResult(label, lat, lon, _RESULT_TYPES.get(raw.get("type"), "place")))
    return results[:MAX_RESULTS]
