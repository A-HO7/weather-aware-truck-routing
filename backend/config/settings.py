"""Django settings for the weather-aware truck routing API.

Configuration comes from environment variables (a local ``.env`` file is
loaded in development). The application is stateless: no database is used.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

from config.cache import local_cache, shared_cache

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", default=False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false.")
    SECRET_KEY = "insecure-development-only-key"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
# Vercel sets these to the deployment's own addresses (production, branch, and
# this deployment), so they are allowed without listing them by hand.
ON_VERCEL = bool(os.environ.get("VERCEL"))
ALLOWED_HOSTS += [
    host
    for name in ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL")
    if (host := os.environ.get(name))
]
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "planner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

# Stateless service: no database.
DATABASES: dict = {}

# Caches. On Vercel the backend runs as several short-lived copies, so anything
# that must be counted across all of them lives in Redis (REDIS_URL, set by the
# Upstash integration). Kept apart so one kind of entry never pushes out another:
# - default: provider responses (routes, forecasts, place search). Always this
#   copy's own memory: it only saves time, and keeping it out of Redis saves the
#   free plan's command allowance.
# - local_throttle: this copy's own view of each client's requests. Checked first,
#   so a flood from one client is refused without any Redis command.
# - throttle: per-client request history shared by all copies (Redis).
# - quota: shared counters with fixed keys: global request caps and the
#   Open-Meteo call budget (Redis).
# Without REDIS_URL (local development) every cache is in memory.
REDIS_URL = os.environ.get("REDIS_URL") or os.environ.get("KV_URL", "")
CACHES = {
    "default": local_cache("provider-responses", max_entries=5000),
    "local_throttle": local_cache("local-throttle", max_entries=20000),
    "throttle": shared_cache("throttle", REDIS_URL, max_entries=20000),
    "quota": shared_cache("quota", REDIS_URL, max_entries=1000),
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

# Static files are only used by DRF's browsable API in development (served by
# runserver). Production returns JSON only, so there is nothing to collect.
STATIC_URL = "static/"

# Rejects oversized heatmap payloads before they reach the view.
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    # JSON only: no form or multipart parsing, so nothing else reaches the views.
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_RENDERER_CLASSES": (
        ["rest_framework.renderers.JSONRenderer", "rest_framework.renderers.BrowsableAPIRenderer"]
        if DEBUG
        else ["rest_framework.renderers.JSONRenderer"]
    ),
    # Per-client request limits. Every route plan calls paid/limited providers,
    # so these protect the routing and weather quotas from abuse.
    "DEFAULT_THROTTLE_CLASSES": ["planner.api.throttling.ClientRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.environ.get("THROTTLE_RATE_DEFAULT", "120/min"),
        "route_plans": os.environ.get("THROTTLE_RATE_ROUTE_PLANS", "10/min"),
        # Shared daily caps keep TomTom usage inside its free allowance: each route
        # plan makes 1-2 routing calls, each uncached place search makes one call.
        "route_plans_global": os.environ.get("THROTTLE_RATE_ROUTE_PLANS_GLOBAL", "400/day"),
        "geocode": os.environ.get("THROTTLE_RATE_GEOCODE", "60/min"),
        "geocode_global": os.environ.get("THROTTLE_RATE_GEOCODE_GLOBAL", "1500/day"),
        "heatmaps": os.environ.get("THROTTLE_RATE_HEATMAPS", "10/min"),
        "heatmaps_global": os.environ.get("THROTTLE_RATE_HEATMAPS_GLOBAL", "400/day"),
    },
    "EXCEPTION_HANDLER": "planner.api.errors.api_exception_handler",
    # Number of trusted reverse proxies in front of the app, so the throttle keys
    # on the real client IP from X-Forwarded-For. Vercel's edge is one proxy and
    # overwrites X-Forwarded-For with the client's IP (clients cannot spoof it).
    "NUM_PROXIES": int(os.environ["TRUSTED_PROXY_COUNT"])
    if os.environ.get("TRUSTED_PROXY_COUNT")
    else (1 if ON_VERCEL else None),
}

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "3600"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# Response headers (also on in development).
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

SILENCED_SYSTEM_CHECKS = [
    # The API is stateless: no sessions, cookies, or cookie-based auth, so there is
    # nothing for CSRF protection to guard. CORS restricts which origins may call it.
    "security.W003",
    # HSTS preload needs a domain we own; the demo runs on the host's subdomain.
    "security.W021",
]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"redact_secrets": {"()": "config.logging_filters.RedactSecretsFilter"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "filters": ["redact_secrets"]},
    },
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    # httpx logs full request URLs at INFO; routing providers put API keys in the
    # query string, so keep these loggers at WARNING to keep keys out of logs.
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}

# --- External providers -------------------------------------------------------
ROUTING_PROVIDER = os.environ.get("ROUTING_PROVIDER", "tomtom")
TOMTOM_API_KEY = os.environ.get("TOMTOM_API_KEY", "")
HERE_API_KEY = os.environ.get("HERE_API_KEY", "")

OPEN_METEO_BASE_URL = os.environ.get(
    "OPEN_METEO_BASE_URL", "https://api.open-meteo.com/v1/forecast"
)
# How many forecast days the weather provider serves; bounds the departure window.
WEATHER_FORECAST_DAYS = int(os.environ.get("WEATHER_FORECAST_DAYS", "7"))
# Maximum deduplicated corridor sample points per heatmap request.
HEATMAP_SAMPLE_BUDGET = int(os.environ.get("HEATMAP_SAMPLE_BUDGET", "150"))
# Open-Meteo free tier: ~600 calls/min, 5,000/hour, 10,000/day; each location is
# one call. Stay below those so the server is never blocked by the provider.
OPEN_METEO_CALLS_PER_MINUTE = int(os.environ.get("OPEN_METEO_CALLS_PER_MINUTE", "500"))
OPEN_METEO_CALLS_PER_HOUR = int(os.environ.get("OPEN_METEO_CALLS_PER_HOUR", "4000"))
OPEN_METEO_CALLS_PER_DAY = int(os.environ.get("OPEN_METEO_CALLS_PER_DAY", "8000"))
# Most weather locations one request may use (must not exceed the per-minute budget).
WEATHER_MAX_POINTS_PER_REQUEST = int(os.environ.get("WEATHER_MAX_POINTS_PER_REQUEST", "450"))
