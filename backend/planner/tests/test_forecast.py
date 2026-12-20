from datetime import UTC, datetime, timedelta, timezone

import pytest

from planner.domain.forecast import (
    ForecastCoverageError,
    HourlyForecast,
    MissingWeatherError,
    precipitation_index,
    weather_at,
    wind_index,
)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 21, hour, minute, tzinfo=UTC)


# Hourly timestamps 08:00 .. 12:00.
TIMES = tuple(at(h) for h in range(8, 13))


class TestPrecipitationBucket:
    def test_uses_the_hour_ending_at_or_after_the_eta(self):
        assert TIMES[precipitation_index(TIMES, at(10, 20))] == at(11)

    def test_on_the_hour_uses_the_bucket_ending_then(self):
        assert TIMES[precipitation_index(TIMES, at(10))] == at(10)

    @pytest.mark.parametrize("moment", [at(6, 30), at(12, 1)])
    def test_outside_the_forecast_is_a_coverage_error(self, moment):
        with pytest.raises(ForecastCoverageError):
            precipitation_index(TIMES, moment)


class TestWindReading:
    @pytest.mark.parametrize(
        ("moment", "expected"),
        [(at(10, 20), at(10)), (at(10, 40), at(11)), (at(10, 30), at(10)), (at(12, 30), at(12))],
    )
    def test_uses_the_nearest_hour(self, moment, expected):
        assert TIMES[wind_index(TIMES, moment)] == expected

    def test_more_than_30_minutes_from_any_reading_is_a_coverage_error(self):
        with pytest.raises(ForecastCoverageError):
            wind_index(TIMES, at(12, 31))


def forecast(**overrides) -> HourlyForecast:
    values = {
        "times": TIMES,
        "wind_mph": (10.0, 20.0, 30.0, 40.0, 50.0),
        "rain_in": (0.0, 0.1, 0.2, 0.3, 0.4),
        "snow_in": (0.0, 0.0, 0.5, 1.0, 1.5),
    }
    values.update(overrides)
    return HourlyForecast(**values)


def test_weather_at_combines_nearest_wind_with_hour_ending_precipitation():
    weather = weather_at(forecast(), at(10, 20))
    assert weather.wind_mph == 30.0  # 10:00 reading
    assert weather.rain_in_per_hour == 0.3  # 10:00–11:00 bucket
    assert weather.snow_in_per_hour == 1.0


def test_missing_value_raises():
    with pytest.raises(MissingWeatherError):
        weather_at(forecast(snow_in=(0.0, 0.0, 0.5, None, 1.5)), at(10, 20))


def test_series_must_have_equal_lengths():
    with pytest.raises(ValueError):
        forecast(wind_mph=(1.0,))


def test_eta_in_another_time_zone_is_compared_in_utc():
    chicago_time = datetime(2026, 12, 21, 4, 20, tzinfo=timezone(timedelta(hours=-6)))  # 10:20 UTC
    assert weather_at(forecast(), chicago_time).wind_mph == 30.0
