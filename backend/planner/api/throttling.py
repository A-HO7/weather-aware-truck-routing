"""Request rate limits.

DRF's throttles keep their history in the default cache. Here they use their own
caches (see ``CACHES`` in settings) so cached provider data can never push the
history out and reset everyone's limits:

- per-client history goes to the ``throttle`` cache;
- shared caps, whose keys are fixed, go to the small ``quota`` cache, which
  client traffic cannot fill.
"""

from django.core.cache import caches
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, SimpleRateThrottle


class ClientRateThrottle(AnonRateThrottle):
    """General per-client limit (``anon`` rate) on every endpoint."""

    cache = caches["throttle"]


class ClientScopedRateThrottle(ScopedRateThrottle):
    """Per-client limit for one endpoint, named by the view's ``throttle_scope``."""

    cache = caches["throttle"]


class SharedRateThrottle(SimpleRateThrottle):
    """One limit shared by all clients together.

    Per-client limits can be bypassed by rotating IP addresses; a shared cap
    protects the provider quotas regardless of who sends the requests.
    """

    cache = caches["quota"]

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": "all-clients"}


class GlobalRoutePlanThrottle(SharedRateThrottle):
    scope = "route_plans_global"


class GlobalGeocodeThrottle(SharedRateThrottle):
    scope = "geocode_global"
