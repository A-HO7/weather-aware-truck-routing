from datetime import UTC, datetime

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache

from planner.integrations.quota import CallBudget, Window
from planner.integrations.weather import (
    HEATMAP_GRID_DEGREES,
    OpenMeteoClient,
    TooManyWeatherPointsError,
    WeatherBusyError,
    WeatherServiceError,
    snap_to_grid,
)

BASE_URL = "https://api.open-meteo.test/v1/forecast"
START = datetime(2026, 12, 21, 14, tzinfo=UTC)
END = datetime(2026, 12, 21, 16, tzinfo=UTC)
EPOCHS = [int(datetime(2026, 12, 21, h, tzinfo=UTC).timestamp()) for h in (14, 15, 16)]


def location(wind=(10, 20, 30), rain=(0.1, 0.2, 0.0), showers=(0.05, 0.0, 0.0), snow=(0, 0, 1)):
    return {
        "latitude": 41.9,
        "longitude": -87.6,
        "hourly": {
            "time": EPOCHS,
            "wind_speed_10m": list(wind),
            "rain": list(rain),
            "showers": list(showers),
            "snowfall": list(snow),
        },
    }


class Recorder:
    """httpx transport that replays queued responses and records requests."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if callable(response):
            return response(request)
        return response


def per_location(request: httpx.Request) -> httpx.Response:
    count = len(request.url.params["latitude"].split(","))
    body = [location() for _ in range(count)]
    return httpx.Response(200, json=body if count > 1 else body[0])


def client(recorder: Recorder, **kwargs) -> OpenMeteoClient:
    return OpenMeteoClient(
        BASE_URL,
        http_client=httpx.Client(transport=httpx.MockTransport(recorder)),
        sleep=kwargs.pop("sleep", lambda _s: None),
        **kwargs,
    )


def test_request_parameters_and_normalization():
    recorder = Recorder(per_location)
    [forecast_a, forecast_b] = client(recorder).get_hourly_forecasts(
        [(-87.6298, 41.8781), (-80.0, 40.0)], START, END
    )

    params = recorder.requests[0].url.params
    assert params["latitude"] == "41.8800,40.0000"
    assert params["longitude"] == "-87.6300,-80.0000"
    assert params["hourly"] == "wind_speed_10m,rain,showers,snowfall"
    assert params["wind_speed_unit"] == "mph"
    assert params["precipitation_unit"] == "inch"
    assert params["timezone"] == "GMT"
    assert params["start_hour"] == "2026-12-21T14:00"
    assert params["end_hour"] == "2026-12-21T16:00"

    assert forecast_a.times[0] == START
    assert forecast_a.wind_mph == (10, 20, 30)
    assert forecast_a.rain_in == pytest.approx((0.15, 0.2, 0.0))  # rain + showers
    assert forecast_a.snow_in == (0, 0, 1)
    assert forecast_b == forecast_a


def test_single_location_response_object_is_accepted():
    recorder = Recorder(httpx.Response(200, json=location()))
    [forecast] = client(recorder).get_hourly_forecasts([(-87.6, 41.9)], START, END)
    assert forecast.wind_mph == (10, 20, 30)


def test_nearby_points_share_one_grid_cell_and_map_back_in_order():
    recorder = Recorder(per_location)
    points = [(-87.6301, 41.8801), (-80.0, 40.0), (-87.6299, 41.8799)]
    forecasts = client(recorder).get_hourly_forecasts(points, START, END)
    assert len(recorder.requests[0].url.params["latitude"].split(",")) == 2
    assert len(forecasts) == 3


def test_snap_to_grid():
    # Checkpoints: ~1 km grid, finer than the ~3 km weather model.
    assert snap_to_grid((-87.6298, 41.8781)) == (-87.63, 41.88)
    # Heatmap: coarser grid to save API calls.
    assert snap_to_grid((-87.6298, 41.8781), HEATMAP_GRID_DEGREES) == (-87.6, 41.9)


def test_large_requests_are_split_into_chunks():
    recorder = Recorder(per_location, per_location)
    points = [(-80.0, 40.0), (-81.0, 40.0), (-82.0, 40.0)]
    client(recorder, chunk_size=2).get_hourly_forecasts(points, START, END)
    assert [len(r.url.params["latitude"].split(",")) for r in recorder.requests] == [2, 1]


def test_cached_forecasts_are_not_fetched_again():
    recorder = Recorder(per_location)
    weather = client(recorder, cache=LocMemCache("test-weather", {}))
    weather.get_hourly_forecasts([(-80.0, 40.0)], START, END)
    weather.get_hourly_forecasts([(-80.0, 40.0)], START, END)
    assert len(recorder.requests) == 1


def test_rate_limit_is_retried_with_backoff():
    sleeps = []
    recorder = Recorder(httpx.Response(429), per_location)
    client(recorder, sleep=sleeps.append).get_hourly_forecasts([(-80.0, 40.0)], START, END)
    assert len(recorder.requests) == 2
    assert sleeps == [0.5]


def test_network_errors_are_retried():
    recorder = Recorder(httpx.ConnectError("boom"), per_location)
    client(recorder).get_hourly_forecasts([(-80.0, 40.0)], START, END)
    assert len(recorder.requests) == 2


def test_open_meteo_rate_limit_becomes_busy_with_retry_time():
    recorder = Recorder(*[httpx.Response(429)] * 3)
    with pytest.raises(WeatherBusyError) as exc:
        client(recorder).get_hourly_forecasts([(-80.0, 40.0)], START, END)
    assert exc.value.retry_after_seconds == 60


def test_gives_up_after_bounded_retries():
    recorder = Recorder(*[httpx.Response(503)] * 3)
    with pytest.raises(WeatherServiceError, match="after 3 attempts"):
        client(recorder).get_hourly_forecasts([(-80.0, 40.0)], START, END)
    assert len(recorder.requests) == 3


def test_client_errors_are_not_retried():
    recorder = Recorder(
        httpx.Response(400, json={"error": True, "reason": "start_hour out of range"})
    )
    with pytest.raises(WeatherServiceError, match="start_hour out of range"):
        client(recorder).get_hourly_forecasts([(-80.0, 40.0)], START, END)
    assert len(recorder.requests) == 1


def test_location_count_mismatch_is_an_error():
    recorder = Recorder(httpx.Response(200, json=[location()]))
    with pytest.raises(WeatherServiceError):
        client(recorder).get_hourly_forecasts([(-80.0, 40.0), (-81.0, 40.0)], START, END)


def test_missing_showers_count_as_zero_but_missing_rain_stays_missing():
    body = location(rain=(None, 0.2, 0.1), showers=(0.1, None, None))
    [forecast] = client(Recorder(httpx.Response(200, json=body))).get_hourly_forecasts(
        [(-80.0, 40.0)], START, END
    )
    assert forecast.rain_in == (None, 0.2, 0.1)


def test_naive_window_is_rejected():
    with pytest.raises(ValueError):
        client(Recorder()).get_hourly_forecasts([(-80.0, 40.0)], datetime(2026, 12, 21), END)


class TestApiCallLimits:
    def test_request_over_the_point_limit_is_refused_before_any_call(self):
        recorder = Recorder(per_location)
        points = [(-80.0 - k * 0.1, 40.0) for k in range(4)]
        with pytest.raises(TooManyWeatherPointsError):
            client(recorder, max_points=3).get_hourly_forecasts(points, START, END)
        assert recorder.requests == []

    def test_only_uncached_locations_spend_the_budget(self):
        budget = CallBudget("test", [Window("minute", 60, 3)], LocMemCache("budget-a", {}))
        weather = client(
            Recorder(per_location, per_location), budget=budget, cache=LocMemCache("w-a", {})
        )
        points = [(-80.0, 40.0), (-81.0, 40.0)]
        weather.get_hourly_forecasts(points, START, END)  # spends 2
        weather.get_hourly_forecasts(points, START, END)  # cached: spends 0
        weather.get_hourly_forecasts([(-82.0, 40.0)], START, END)  # spends 1, total 3

    def test_busy_when_the_budget_is_used_up(self):
        budget = CallBudget("test", [Window("minute", 60, 2)], LocMemCache("budget-b", {}))
        recorder = Recorder(per_location)
        weather = client(recorder, budget=budget)
        weather.get_hourly_forecasts([(-80.0, 40.0), (-81.0, 40.0)], START, END)
        with pytest.raises(WeatherBusyError) as exc:
            weather.get_hourly_forecasts([(-82.0, 40.0)], START, END)
        assert exc.value.retry_after_seconds >= 1
        assert len(recorder.requests) == 1  # the refused request never reached Open-Meteo
