"""Shared outbound HTTP handling: timeouts, bounded retries, safe error messages.

Error messages never include the request URL, because some providers carry
their API key in the query string.
"""

from collections.abc import Callable

import httpx

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
DEFAULT_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def new_client() -> httpx.Client:
    return httpx.Client(timeout=DEFAULT_TIMEOUT)


def get_with_retries(
    http: httpx.Client,
    url: str,
    params: dict,
    *,
    provider: str,
    error: type[Exception],
    max_attempts: int,
    backoff_seconds: float,
    sleep: Callable[[float], None],
) -> httpx.Response:
    """GET with retries on network errors, 429, and 5xx.

    Returns the first response that is not retryable (the caller interprets 4xx).
    Raises ``error`` once every attempt has failed.
    """
    last_problem = "unknown error"
    for attempt in range(1, max_attempts + 1):
        try:
            response = http.get(url, params=params)
        except httpx.TransportError as exc:
            last_problem = f"network error: {exc.__class__.__name__}"
        else:
            if response.status_code not in RETRYABLE_STATUS:
                return response
            last_problem = f"HTTP {response.status_code}"
        if attempt < max_attempts:
            sleep(backoff_seconds * 2 ** (attempt - 1))
    raise error(f"{provider} unavailable after {max_attempts} attempts ({last_problem}).")


def error_reason(response: httpx.Response) -> str:
    """A short reason from a provider's JSON error body, without echoing the request."""
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    if isinstance(body, dict):
        detailed = body.get("detailedError")
        if isinstance(detailed, dict) and detailed.get("message"):
            return str(detailed["message"])[:200]
        for key in ("reason", "errorText", "message"):
            if body.get(key):
                return str(body[key])[:200]
    return f"HTTP {response.status_code}"
