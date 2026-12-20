"""Settings for the test suite: production-style settings with safe local values."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key")
os.environ.setdefault("DJANGO_SECURE_SSL_REDIRECT", "false")
# Tests must never call real providers with the developer's key from .env.
os.environ["TOMTOM_API_KEY"] = ""
os.environ["HERE_API_KEY"] = ""
# Tests use in-memory caches; Redis behaviour is tested with fakeredis.
os.environ["REDIS_URL"] = ""
os.environ["KV_URL"] = ""
os.environ.pop("VERCEL", None)

from config.settings import *  # noqa: E402, F403

TOMTOM_API_KEY = ""
HERE_API_KEY = ""
