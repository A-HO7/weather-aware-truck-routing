import pytest
from django.core.cache import caches


def _clear_all_caches():
    for alias in ("default", "local_throttle", "throttle", "quota"):
        caches[alias].clear()


@pytest.fixture(autouse=True)
def clear_cache():
    """Each test starts with empty caches and fresh request-rate counters."""
    _clear_all_caches()
    yield
    _clear_all_caches()
