"""The one place the app asks for the time, so the demo simulator can move it later."""

from datetime import date, datetime, timedelta, timezone

# Malaysia time; no daylight saving, so a fixed offset is exact (and needs no tz database on Windows).
MYT = timezone(timedelta(hours=8), "MYT")


def now() -> datetime:
    return datetime.now(MYT)


def today() -> date:
    return now().date()
