"""Builds the services with the providers configured in settings.

Clients are created once per process so HTTP connections are reused.
"""

from functools import cache

from django.conf import settings
from django.core.cache import caches

from planner.integrations.geocoding import GeocodingNotConfiguredError, TomTomGeocoder
from planner.integrations.quota import CallBudget, Window
from planner.integrations.routing import RoutingNotConfiguredError, TomTomRoutingClient
from planner.integrations.weather import OpenMeteoClient
from planner.services.heatmap import HeatmapService
from planner.services.plan_trip import RoutingProvider, TripPlanningService


@cache
def build_weather_provider() -> OpenMeteoClient:
    budget = CallBudget(
        "open-meteo",
        [
            Window("minute", 60, settings.OPEN_METEO_CALLS_PER_MINUTE),
            Window("hour", 3600, settings.OPEN_METEO_CALLS_PER_HOUR),
            Window("day", 86400, settings.OPEN_METEO_CALLS_PER_DAY),
        ],
        caches["quota"],
    )
    return OpenMeteoClient(
        settings.OPEN_METEO_BASE_URL,
        cache=caches["default"],
        budget=budget,
        max_points=min(settings.WEATHER_MAX_POINTS_PER_REQUEST, budget.largest_request),
    )


@cache
def build_routing_provider() -> RoutingProvider:
    if settings.ROUTING_PROVIDER == "tomtom" and settings.TOMTOM_API_KEY:
        return TomTomRoutingClient(settings.TOMTOM_API_KEY, cache=caches["default"])
    raise RoutingNotConfiguredError(
        "The routing provider is not configured. Set ROUTING_PROVIDER and its API key."
    )


@cache
def build_geocoder() -> TomTomGeocoder:
    if settings.TOMTOM_API_KEY:
        return TomTomGeocoder(settings.TOMTOM_API_KEY, cache=caches["default"])
    raise GeocodingNotConfiguredError("Place search is not configured. Set TOMTOM_API_KEY.")


def build_trip_planning_service() -> TripPlanningService:
    return TripPlanningService(routing=build_routing_provider(), weather=build_weather_provider())


def build_heatmap_service() -> HeatmapService:
    return HeatmapService(build_weather_provider(), sample_budget=settings.HEATMAP_SAMPLE_BUDGET)
