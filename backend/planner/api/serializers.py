"""Request validation and response formatting for the route-planning API."""

import math
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from planner.domain.sampling import haversine_miles
from planner.domain.types import Coordinate, Place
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
        if value <= 0:
            raise serializers.ValidationError("Load weight must be greater than 0 lb.")
        return value

    def validate_departure_time(self, value: datetime) -> datetime:
        now = timezone.now()
        if value < now - PAST_DEPARTURE_TOLERANCE:
            raise serializers.ValidationError(
                "Departure can't be more than 15 minutes in the past."
            )
        forecast_end = now + timedelta(days=settings.WEATHER_FORECAST_DAYS)
        if value + HEATMAP_HORIZON > forecast_end:
            latest = settings.WEATHER_FORECAST_DAYS * 24 - 48
            raise serializers.ValidationError(
                f"Departure must be within {latest} hours from now, so the 48-hour weather "
                "forecast is available."
            )
        return value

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
