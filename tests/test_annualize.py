import pytest

from funding_watcher.annualize import annualised_percent, interval_hours_from_ms


def test_eight_hour_rate():
    # 0.01% every 8 hours -> 10.95% annualised
    assert annualised_percent(0.0001, 8) == pytest.approx(10.95)


def test_hourly_and_four_hour():
    assert annualised_percent(0.0000125, 1) == pytest.approx(10.95)
    assert annualised_percent(0.00194479, 4) == pytest.approx(0.00194479 * (365 * 24 / 4) * 100)


def test_rejects_bad_interval():
    with pytest.raises(ValueError):
        annualised_percent(0.001, 0)


def test_interval_snap():
    eight_hours_ms = 8 * 3_600_000
    assert interval_hours_from_ms(eight_hours_ms) == 8.0
    assert interval_hours_from_ms(eight_hours_ms - 60_000) == 8.0
    assert interval_hours_from_ms(4 * 3_600_000) == 4.0
    assert interval_hours_from_ms(0) == 8.0
