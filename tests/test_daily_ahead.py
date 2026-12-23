"""What `recommend days` says about when songs go: compared with what the daily runs then do."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.test_daily import days, radio, run, store  # noqa: F401
from tests.test_daily_going import MONDAY, Week, week  # noqa: F401

DELETE = 'daily_after = "delete"'
SOME_DAYS = 'daily_days = ["Monday", "Wednesday", "Friday"]'


def _made(week: Week, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:  # noqa: F811
    return {day["name"]: day["made_on"] for day in days(week.sandbox, capsys)["days"]}


def _live(week: Week) -> None:  # noqa: F811
    """The next day, with its playlist if it is a chosen one."""
    week.radio.now += timedelta(days=1)
    week.radio.songs = [f"Moss {week.radio.now:%m%d}"]
    assert week.make("-q", more=("--if-due",)) == 0


@pytest.mark.parametrize(
    "lines", [[], ["daily_keep = 3"], ["daily_keep = 1"], [SOME_DAYS], [SOME_DAYS, "daily_keep = 2"]]
)
@pytest.mark.parametrize("lived", [0, 3, 8])
def test_a_day_goes_when_it_was_said(
    week: Week,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
    lines: list[str],
    lived: int,
) -> None:
    week.first(DELETE, *lines)
    for _ in range(lived):
        _live(week)
    said, before, went = days(week.sandbox, capsys)["goes_on"], _made(week, capsys), dict[str, str]()
    assert said.keys() == before.keys()
    for _ in range(8):
        _live(week)
        now = _made(week, capsys)
        for name in before.keys() - went.keys():
            if now.get(name) != before[name]:
                went[name] = week.radio.now.date().isoformat()
    assert went == said


def test_nothing_is_said_about_days_whose_songs_stay(
    week: Week,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    week.first('daily_after = "keep"')
    assert days(week.sandbox, capsys)["goes_on"] == {}
    week.set(DELETE)
    assert days(week.sandbox, capsys)["goes_on"] == {}, "it was made before that was chosen"
    assert run(week.sandbox, "-q", "recommend", "days", "--include-earlier") == 0
    assert days(week.sandbox, capsys)["goes_on"] == {MONDAY: "2026-12-28"}
    assert run(week.sandbox, "recommend", "days") == 0
    assert "(its songs go on Mon 28 Dec)" in capsys.readouterr().out


def test_a_day_that_is_not_chosen_any_more_can_stay_for_ever(
    week: Week,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    week.first(DELETE)
    week.set(DELETE, 'daily_days = ["Tuesday"]')
    assert days(week.sandbox, capsys)["goes_on"] == {}


def test_todays_that_was_kept_is_not_missing(
    week: Week,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    week.first(DELETE)
    assert date.fromisoformat(days(week.sandbox, capsys)["days"][0]["made_on"]) == week.radio.now.date()
    assert days(week.sandbox, capsys)["saved"] is False
    assert run(week.sandbox, "-q", "recommend", "keep", "Monday", "--as", "Calm") == 0
    after = days(week.sandbox, capsys)
    assert (after["saved"], after["due"], after["days"], after["goes_on"]) == (True, False, [], {})
