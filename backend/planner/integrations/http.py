"""Shared outbound HTTP handling: timeouts, bounded retries, safe error messages.

Error messages never include the request URL, because some providers carry
their API key in the query string.
"""

from collections.abc import Callable

import httpx

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
DEFAULT_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def new_client(timeout: httpx.Timeout = DEFAULT_TIMEOUT) -> httpx.Client:
    return httpx.Client(timeout=timeout)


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
    retry_read_timeouts: bool = True,
) -> httpx.Response:
    """GET with retries on network errors, 429, and 5xx.

    Returns the first response that is not retryable (the caller interprets 4xx).
    Raises ``error`` once every attempt has failed.

    With ``retry_read_timeouts=False`` a request that timed out waiting for the
    answer is not sent again: the provider was still working on it, so a retry
    would only double the wait before the same failure.
    """
    last_problem = "unknown error"
    last_status = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = http.get(url, params=params)
        except httpx.ReadTimeout as exc:
            if not retry_read_timeouts:
                raise error(f"{provider} did not answer in time.") from exc
            last_problem = f"network error: {exc.__class__.__name__}"
        except httpx.TransportError as exc:
            last_problem = f"network error: {exc.__class__.__name__}"
        else:
            if response.status_code not in RETRYABLE_STATUS:
                return response
            last_status = response.status_code
            last_problem = f"HTTP {response.status_code}"
        if attempt < max_attempts:
            sleep(backoff_seconds * 2 ** (attempt - 1))
    failure = error(f"{provider} unavailable after {max_attempts} attempts ({last_problem}).")
    failure.last_status = last_status  # lets callers tell "rate limited" from "down"
    raise failure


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
