import math

import pytest

from planner.domain.risk import (
    classify_rain,
    classify_snow,
    classify_weather,
    classify_wind,
)
from planner.domain.types import RiskDriver, RiskLevel, Weather

L, M, H, S, NT = (
    RiskLevel.LOW,
    RiskLevel.MODERATE,
    RiskLevel.HIGH,
    RiskLevel.SEVERE,
    RiskLevel.NO_TRAVEL,
)
LIGHT_LOAD = 10_000


@pytest.mark.parametrize(
    ("wind_mph", "expected"),
    [
        (0, L),
        (24.99, L),
        (25, M),
        (34.99, M),
        (35, H),
        (44.99, H),
        (45, S),
        (54.99, S),
        (55, NT),
        (80, NT),
    ],
)
def test_wind_boundaries_without_load_adjustment(wind_mph, expected):
    assert classify_wind(wind_mph, LIGHT_LOAD) == expected


@pytest.mark.parametrize(
    ("rain", "expected"),
    [
        (0, L),
        (0.09, L),
        (0.10, M),
        (0.24, M),
        (0.25, H),
        (0.49, H),
        (0.50, S),
        (1.00, S),
        (1.01, NT),
    ],
)
def test_rain_boundaries(rain, expected):
    assert classify_rain(rain) == expected


@pytest.mark.parametrize(
    ("snow", "expected"),
    [
        (0, L),
        (0.49, L),
        (0.50, M),
        (0.99, M),
        (1.00, H),
        (1.99, H),
        (2.00, S),
        (3.00, S),
        (3.01, NT),
    ],
)
def test_snow_boundaries(snow, expected):
    assert classify_snow(snow) == expected


class TestLoadRules:
    @pytest.mark.parametrize("wind_mph", [45, 50, 54.99])
    def test_severe_wind_becomes_no_travel_above_30000_lb(self, wind_mph):
        assert classify_wind(wind_mph, 30_000) == S
        assert classify_wind(wind_mph, 30_001) == NT

    @pytest.mark.parametrize("wind_mph", [35, 40, 44.99])
    def test_high_wind_becomes_severe_above_40000_lb(self, wind_mph):
        assert classify_wind(wind_mph, 40_000) == H
        assert classify_wind(wind_mph, 40_001) == S

    def test_heavy_load_in_high_wind_is_severe_not_no_travel(self):
        assert classify_wind(40, 50_000) == S

    def test_load_does_not_change_low_or_moderate_wind(self):
        assert classify_wind(24.99, 80_000) == L
        assert classify_wind(34.99, 80_000) == M

    def test_55_mph_is_no_travel_for_any_load(self):
        assert classify_wind(55, 0) == NT
        assert classify_wind(55, 80_000) == NT


class TestClassifyWeather:
    def test_worst_condition_wins(self):
        result = classify_weather(
            Weather(wind_mph=30, rain_in_per_hour=0.05, snow_in_per_hour=2.5), 0
        )
        assert result.level == S
        assert result.drivers == (RiskDriver.SNOW,)

    def test_all_low_has_no_drivers(self):
        result = classify_weather(Weather(10, 0.0, 0.0), 45_000)
        assert result.level == L
        assert result.drivers == ()

    def test_ties_list_every_driver(self):
        result = classify_weather(Weather(wind_mph=36, rain_in_per_hour=0.3, snow_in_per_hour=0), 0)
        assert result.level == H
        assert result.drivers == (RiskDriver.WIND, RiskDriver.RAIN)

    def test_load_driver_added_when_load_raised_wind(self):
        result = classify_weather(
            Weather(wind_mph=50, rain_in_per_hour=0, snow_in_per_hour=0), 32_000
        )
        assert result.level == NT
        assert result.drivers == (RiskDriver.WIND, RiskDriver.LOAD)

    def test_load_driver_not_added_when_wind_is_not_the_worst(self):
        result = classify_weather(
            Weather(wind_mph=40, rain_in_per_hour=1.5, snow_in_per_hour=0), 45_000
        )
        assert result.level == NT
        assert result.drivers == (RiskDriver.RAIN,)

    def test_load_affects_only_wind(self):
        heavy = classify_weather(
            Weather(wind_mph=0, rain_in_per_hour=0.3, snow_in_per_hour=1.5), 80_000
        )
        light = classify_weather(Weather(wind_mph=0, rain_in_per_hour=0.3, snow_in_per_hour=1.5), 0)
        assert heavy == light


@pytest.mark.parametrize(
    "call",
    [
        lambda: classify_wind(-1, 0),
        lambda: classify_wind(10, -5),
        lambda: classify_rain(math.nan),
        lambda: classify_snow(-0.1),
    ],
)
def test_invalid_values_are_rejected(call):
    with pytest.raises(ValueError):
        call()
