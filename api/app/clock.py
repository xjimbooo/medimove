"""The one place the app asks for the time.

For the demo, the clock can run ahead of real time (e.g. to 11 PM for the night-shift story) and be
moved forward. It never goes backwards, so the ledger stays in time order. The offset is saved in the
settings table (app/demo.py) and loaded when the API starts.
"""

from datetime import date, datetime, timedelta, timezone

# Malaysia time; no daylight saving, so a fixed offset is exact (and needs no tz database on Windows).
MYT = timezone(timedelta(hours=8), "MYT")

_offset = timedelta(0)


def real_now() -> datetime:
    return datetime.now(MYT)


def now() -> datetime:
    return real_now() + _offset


def today() -> date:
    return now().date()


def offset() -> timedelta:
    return _offset


def set_offset(value: timedelta) -> None:
    """Move the clock. Only forward: a clock going back would put new records before old ones."""
    global _offset
    if value < _offset:
        raise ValueError("The demo clock only moves forward.")
    _offset = value


def load_offset(value: timedelta) -> None:
    """Restore the saved offset at startup (or clear it in tests)."""
    global _offset
    _offset = value
