"""Request rate limits.

Three kinds of limit, all keyed on the client's IP address except the shared caps:

- ``ClientRateThrottle``: general limit on every endpoint (``anon`` rate).
- ``ClientScopedRateThrottle``: tighter limit for one endpoint (``throttle_scope``).
- Shared caps (``Global...Throttle``): one limit for all clients together, so
  rotating IP addresses cannot get around the provider quotas.

On Vercel the backend runs as several copies, so the history behind each limit
lives in Redis (the ``throttle`` and ``quota`` caches) and every copy sees the same
counts. Each limit is first checked against this copy's own memory
(``local_throttle`` cache): a client already over the limit here is refused
without any Redis command, which keeps floods from using up the Redis plan.

Views stop at the first limit that refuses a request (``FirstRefusalThrottling``),
so a refused request does not touch the remaining, shared limits.
"""

from django.core.cache import caches
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, SimpleRateThrottle


class LocalFirstMixin:
    """Check the limit in this copy's memory first, then in the shared cache."""

    local_cache = caches["local_throttle"]

    def allow_request(self, request, view) -> bool:
        shared = self.cache
        self.cache = self.local_cache  # per-request instance attribute
        try:
            allowed_here = super().allow_request(request, view)
        finally:
            self.cache = shared
        return allowed_here and super().allow_request(request, view)


class ClientRateThrottle(LocalFirstMixin, AnonRateThrottle):
    cache = caches["throttle"]


class ClientScopedRateThrottle(LocalFirstMixin, ScopedRateThrottle):
    cache = caches["throttle"]


class SharedRateThrottle(LocalFirstMixin, SimpleRateThrottle):
    """One limit shared by all clients together."""

    cache = caches["quota"]

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": "all-clients"}


class GlobalRoutePlanThrottle(SharedRateThrottle):
    scope = "route_plans_global"


class GlobalGeocodeThrottle(SharedRateThrottle):
    scope = "geocode_global"


class GlobalHeatmapThrottle(SharedRateThrottle):
    scope = "heatmaps_global"


class FirstRefusalThrottling:
    """APIView mixin: stop checking limits at the first one that refuses.

    DRF normally checks every limit even after one refuses, which would cost
    shared-cache commands for requests that are refused anyway.
    """

    def check_throttles(self, request) -> None:
        for throttle in self.get_throttles():
            if not throttle.allow_request(request, self):
                self.throttled(request, throttle.wait())
