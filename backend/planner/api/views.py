import logging

from django.utils import timezone
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from planner.api.serializers import (
    GeocodeQuerySerializer,
    RoutePlanRequestSerializer,
    serialize_trip_plan,
)
from planner.api.throttling import (
    ClientRateThrottle,
    ClientScopedRateThrottle,
    FirstRefusalThrottling,
    GlobalGeocodeThrottle,
    GlobalRoutePlanThrottle,
)
from planner.integrations.geocoding import GeocodingNotConfiguredError, GeocodingServiceError
from planner.integrations.routing import (
    RouteNotFoundError,
    RoutingNotConfiguredError,
    RoutingServiceError,
)
from planner.integrations.weather import (
    TooManyWeatherPointsError,
    WeatherBusyError,
    WeatherServiceError,
)
from planner.services.factory import build_geocoder, build_trip_planning_service
from planner.services.plan_trip import WeatherDataError

logger = logging.getLogger(__name__)


def error_response(http_status: int, code: str, detail: str) -> Response:
    return Response({"code": code, "detail": detail}, status=http_status)


class HealthView(FirstRefusalThrottling, APIView):
    """Liveness check used by the frontend status chip and the hosting platform."""

    def get(self, request: Request) -> Response:
        return Response({"status": "ok", "time": timezone.now().isoformat()})


class RoutePlanView(FirstRefusalThrottling, APIView):
    """POST /api/v1/route-plans/ — compare up to three routes for one trip."""

    # Each request calls the routing and weather providers, so it gets a tighter
    # per-client limit plus one shared cap for all clients.
    throttle_classes = [ClientRateThrottle, ClientScopedRateThrottle, GlobalRoutePlanThrottle]
    throttle_scope = "route_plans"

    def post(self, request: Request) -> Response:
        serializer = RoutePlanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            plan = build_trip_planning_service().plan_trip(serializer.to_trip_request())
        except RoutingNotConfiguredError as exc:
            return error_response(
                status.HTTP_503_SERVICE_UNAVAILABLE, "routing_not_configured", str(exc)
            )
        except RouteNotFoundError as exc:
            return error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, "no_route", str(exc))
        except RoutingServiceError:
            logger.exception("Routing provider failed")
            return error_response(
                status.HTTP_502_BAD_GATEWAY,
                "routing_unavailable",
                "The routing service is unavailable. Please try again shortly.",
            )
        except TooManyWeatherPointsError:
            return error_response(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "too_many_checkpoints",
                "This trip needs weather at too many places. "
                "Choose a 25- or 50-mile checkpoint interval.",
            )
        except WeatherBusyError as exc:
            response = error_response(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "weather_busy",
                "The weather service is busy right now. Please try again shortly.",
            )
            response["Retry-After"] = str(exc.retry_after_seconds)
            return response
        except WeatherServiceError:
            logger.exception("Weather provider failed")
            return error_response(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "weather_unavailable",
                "The weather service is unavailable. Please try again shortly.",
            )
        except WeatherDataError as exc:
            return error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.code, str(exc))

        return Response(serialize_trip_plan(plan))


class GeocodeView(FirstRefusalThrottling, APIView):
    """GET /api/v1/geocode/?q=… — place suggestions for the origin/destination fields."""

    throttle_classes = [ClientRateThrottle, ClientScopedRateThrottle, GlobalGeocodeThrottle]
    throttle_scope = "geocode"

    def get(self, request: Request) -> Response:
        serializer = GeocodeQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            results = build_geocoder().search(serializer.validated_data["q"])
        except GeocodingNotConfiguredError as exc:
            return error_response(
                status.HTTP_503_SERVICE_UNAVAILABLE, "geocoding_not_configured", str(exc)
            )
        except GeocodingServiceError:
            logger.exception("Geocoding provider failed")
            return error_response(
                status.HTTP_502_BAD_GATEWAY,
                "geocoding_unavailable",
                "Place search is unavailable. Please try again shortly.",
            )
        return Response(
            {
                "results": [
                    {
                        "label": r.label,
                        "lat": round(r.lat, 6),
                        "lon": round(r.lon, 6),
                        "kind": r.kind,
                    }
                    for r in results
                ]
            }
        )
