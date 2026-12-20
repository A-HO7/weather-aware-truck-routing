"""Gunicorn settings for the hosted API (start with: gunicorn config.wsgi)."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# One process so every request shares the local-memory cache and the request-rate
# counters; threads handle concurrency because the work waits on network calls.
workers = 1
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", "4"))

# Worst case for one route plan: routing call plus weather calls with up to three
# 10-second attempts each. 60 s leaves headroom without holding threads forever.
timeout = 60
graceful_timeout = 30
keepalive = 5

# Bound request line and header sizes (gunicorn defaults, stated explicitly).
limit_request_line = 4094
limit_request_fields = 100
limit_request_field_size = 8190

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info").lower()
