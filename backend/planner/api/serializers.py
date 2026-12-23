"""Request validation and response formatting for the route-planning API."""

import math
from datetime import UTC, datetime, timedelta
from itertools import pairwise

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from planner.domain.sampling import haversine_miles
from planner.domain.types import Coordinate, Place
from planner.services.heatmap import Heatmap, HeatmapRequest, HeatmapRoute
from planner.services.plan_trip import (
    PlannedCheckpoint,
    PlannedRoute,
    RiskSegment,
    TripPlan,
    TripRequest,
)

PAST_DEPARTURE_TOLERANCE = timedelta(minutes=15)
HEATMAP_HORIZON = timedelta(hours=48)
MIN_TRIP_MILES = 1.0
# Far above any legal US load (80,000 lb gross) and most permit loads: only
# stops nonsense like 999,999,999 lb.
MAX_LOAD_WEIGHT_LB = 200_000


class AwareDateTimeField(serializers.DateTimeField):
    """ISO 8601 date-time that must carry an explicit UTC offset."""

    def to_internal_value(self, value):
        if isinstance(value, str):
            parsed = parse_datetime(value)
            if parsed is not None and parsed.tzinfo is None:
                self.fail("naive")
        return super().to_internal_value(value)

    default_error_messages = {
        **serializers.DateTimeField.default_error_messages,
        "naive": "Include a time-zone offset, for example 2026-12-21T08:00:00-06:00.",
    }


class FiniteFloatField(serializers.FloatField):
    """A float that rejects NaN and ±Infinity (which pass min/max checks unnoticed)."""

    default_error_messages = {
        **serializers.FloatField.default_error_messages,
        "not_finite": "A finite number is required.",
    }

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not math.isfinite(value):
            self.fail("not_finite")
        return value


def validate_departure(value: datetime) -> datetime:
    """Departure not in the past (15 minutes' grace) and its 48-hour horizon forecastable."""
    now = timezone.now()
    if value < now - PAST_DEPARTURE_TOLERANCE:
        raise serializers.ValidationError("Departure can't be more than 15 minutes in the past.")
    forecast_end = now + timedelta(days=settings.WEATHER_FORECAST_DAYS)
    if value + HEATMAP_HORIZON > forecast_end:
        latest = settings.WEATHER_FORECAST_DAYS * 24 - 48
        raise serializers.ValidationError(
            f"Departure must be within {latest} hours from now, so the 48-hour weather "
            "forecast is available."
        )
    return value


def validate_load_weight(value: float) -> float:
    if value <= 0:
        raise serializers.ValidationError("Load weight must be greater than 0 lb.")
    if value > MAX_LOAD_WEIGHT_LB:
        raise serializers.ValidationError(
            f"Load weight can't be more than {MAX_LOAD_WEIGHT_LB:,} lb."
        )
    return value


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=200)
    lat = FiniteFloatField(min_value=-90, max_value=90)
    lon = FiniteFloatField(min_value=-180, max_value=180)


class GeocodeQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=3, max_length=100, trim_whitespace=True)

    def validate_q(self, value: str) -> str:
        if any(not ch.isprintable() for ch in value):
            raise serializers.ValidationError("Search text contains invalid characters.")
        return value


class RoutePlanRequestSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure_time = AwareDateTimeField()
    load_weight_lb = FiniteFloatField()
    # 25 miles by default: detailed enough for route risk while using about 100
    # weather calls per plan instead of ~260 at 10 miles (Open-Meteo counts each
    # location as one call). Users can still choose 10 or 50.
    checkpoint_interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)

    def validate_load_weight_lb(self, value: float) -> float:
        return validate_load_weight(value)

    def validate_departure_time(self, value: datetime) -> datetime:
        return validate_departure(value)

    def validate(self, attrs: dict) -> dict:
        origin, destination = attrs["origin"], attrs["destination"]
        distance = haversine_miles(
            (origin["lon"], origin["lat"]), (destination["lon"], destination["lat"])
        )
        if distance < MIN_TRIP_MILES:
            raise serializers.ValidationError(
                {"destination": "Destination must be different from the origin."}
            )
        return attrs

    def to_trip_request(self) -> TripRequest:
        data = self.validated_data
        return TripRequest(
            origin=Place(**data["origin"]),
            destination=Place(**data["destination"]),
            departure_time=data["departure_time"],
            load_weight_lb=data["load_weight_lb"],
            checkpoint_interval_miles=int(data["checkpoint_interval_miles"]),
        )


# --- Heatmap request ----------------------------------------------------------

HEATMAP_MAX_ROUTES = 3
HEATMAP_MAX_POINTS_PER_ROUTE = 500
HEATMAP_MAX_POINTS_TOTAL = 1500


class LineStringField(serializers.Field):
    """A route line: ``[[lon, lat], ...]`` with finite, in-range numbers.

    Coordinates are rounded to five decimals (about 1 m), more than the heatmap needs.
    """

    default_error_messages = {
        "not_a_list": "Send the route line as a list of [lon, lat] pairs.",
        "length": f"A route line needs 2 to {HEATMAP_MAX_POINTS_PER_ROUTE} points.",
        "pair": "Each point must be a [lon, lat] pair of numbers.",
        "range": "Longitude must be within ±180 and latitude within ±90.",
    }

    def to_internal_value(self, data) -> tuple[Coordinate, ...]:
        if not isinstance(data, list):
            self.fail("not_a_list")
        if not 2 <= len(data) <= HEATMAP_MAX_POINTS_PER_ROUTE:
            self.fail("length")
        points = []
        for item in data:
            if not isinstance(item, list) or len(item) != 2 or not all(_is_number(v) for v in item):
                self.fail("pair")
            lon, lat = float(item[0]), float(item[1])
            if not (math.isfinite(lon) and math.isfinite(lat)):
                self.fail("pair")
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                self.fail("range")
            points.append((round(lon, 5), round(lat, 5)))
        return tuple(points)

    def to_representation(self, value):
        return [list(point) for point in value]


def _is_number(value) -> bool:
    # bool is an int in Python; true/false are not coordinates.
    return isinstance(value, int | float) and not isinstance(value, bool)


class HeatmapRouteSerializer(serializers.Serializer):
    id = serializers.RegexField(r"^[a-z0-9-]{1,20}$")
    coordinates = LineStringField()

    def validate_coordinates(self, value: tuple[Coordinate, ...]) -> tuple[Coordinate, ...]:
        if _line_length_miles(value) <= 0:
            raise serializers.ValidationError("A route line must have a positive length.")
        return value


def _line_length_miles(points: tuple[Coordinate, ...]) -> float:
    return sum(haversine_miles(a, b) for a, b in pairwise(points))


class HeatmapRequestSerializer(serializers.Serializer):
    departure_time = AwareDateTimeField()
    load_weight_lb = FiniteFloatField()
    routes = serializers.ListField(
        child=HeatmapRouteSerializer(), min_length=1, max_length=HEATMAP_MAX_ROUTES
    )

    def validate_load_weight_lb(self, value: float) -> float:
        return validate_load_weight(value)

    def validate_departure_time(self, value: datetime) -> datetime:
        return validate_departure(value)

    def validate_routes(self, routes: list[dict]) -> list[dict]:
        ids = [route["id"] for route in routes]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Route ids must be unique.")
        if sum(len(route["coordinates"]) for route in routes) > HEATMAP_MAX_POINTS_TOTAL:
            raise serializers.ValidationError(
                f"Send at most {HEATMAP_MAX_POINTS_TOTAL} points across all routes."
            )
        return routes

    def to_heatmap_request(self) -> HeatmapRequest:
        data = self.validated_data
        return HeatmapRequest(
            departure_time=data["departure_time"],
            load_weight_lb=data["load_weight_lb"],
            routes=tuple(HeatmapRoute(r["id"], r["coordinates"]) for r in data["routes"]),
        )


# --- Response -----------------------------------------------------------------


def _coord(c: Coordinate) -> list[float]:
    return [round(c[0], 5), round(c[1], 5)]


def _time(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _miles(value: float) -> float:
    return round(value, 2)


def _checkpoint(cp: PlannedCheckpoint) -> dict:
    return {
        "id": cp.id,
        "index": cp.index,
        "coordinates": _coord(cp.coordinate),
        "distance_miles": _miles(cp.distance_miles),
        "eta": _time(cp.eta),
        "wind_mph": round(cp.weather.wind_mph, 1),
        "rain_in_per_hour": round(cp.weather.rain_in_per_hour, 3),
        "snow_in_per_hour": round(cp.weather.snow_in_per_hour, 3),
        "risk": cp.risk.level.api_name,
        "risk_drivers": [str(driver) for driver in cp.risk.drivers],
    }


def _segment(segment: RiskSegment) -> dict:
    return {
        "from_mile": _miles(segment.from_mile),
        "to_mile": _miles(segment.to_mile),
        "risk": segment.level.api_name,
        "coordinates": [_coord(c) for c in segment.coordinates],
    }


def _route(route: PlannedRoute) -> dict:
    s = route.summary
    return {
        "id": route.id,
        "name": route.name,
        "via": route.via,
        "source": str(route.source),
        "geometry": {"type": "LineString", "coordinates": [_coord(c) for c in route.coordinates]},
        "distance_miles": _miles(route.distance_miles),
        "duration_seconds": round(route.duration_seconds),
        "departure_time": _time(route.departure_time),
        "arrival_time": _time(route.arrival_time),
        "is_recommendation_eligible": route.is_recommendation_eligible,
        "ineligibility_reason": route.ineligibility_reason,
        "summary": {
            "low_miles": _miles(s.low_miles),
            "moderate_miles": _miles(s.moderate_miles),
            "high_miles": _miles(s.high_miles),
            "severe_miles": _miles(s.severe_miles),
            "no_travel_miles": _miles(s.no_travel_miles),
            "average_risk": None if s.average_risk is None else round(s.average_risk, 2),
        },
        "risk_segments": [_segment(seg) for seg in route.risk_segments],
        "checkpoints": [_checkpoint(cp) for cp in route.checkpoints],
    }


def serialize_trip_plan(plan: TripPlan) -> dict:
    reason = plan.recommendation_reason
    return {
        "routes": [_route(route) for route in plan.routes],
        "recommended_route_id": plan.recommended_route_id,
        "recommendation_reason": (
            {"decided_by": reason.decided_by, "text": reason.text} if reason else None
        ),
        "routes_note": plan.routes_note,
    }


def serialize_heatmap(heatmap: Heatmap) -> dict:
    return {
        "forecast_start_time": _time(heatmap.forecast_start_time),
        "sample_spacing_miles": heatmap.sample_spacing_miles,
        "lateral_offset_miles": heatmap.lateral_offset_miles,
        "cell_size_degrees": heatmap.cell_size_degrees,
        "samples": [
            {
                "id": sample.id,
                "route_ids": list(sample.route_ids),
                "coordinates": _coord(sample.coordinate),
                "distance_miles": round(sample.distance_miles, 1),
                "risk_codes": list(sample.risk_codes),
            }
            for sample in heatmap.samples
        ],
    }
