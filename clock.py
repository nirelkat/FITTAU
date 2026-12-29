"""The studio's clock and small date/time helpers.

Every module asks this file for "now" instead of calling datetime.now(), so
the whole system uses one timezone (Israel) and can be tested at a fixed moment.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import config


def now():
    """Current studio time as a naive datetime (no tzinfo)."""
    if config.FAKE_NOW:
        return datetime.fromisoformat(config.FAKE_NOW)
    return datetime.now(ZoneInfo(config.TIMEZONE)).replace(tzinfo=None, microsecond=0)


def today():
    return now().date()


# ---------------------------------------------------------------------------
# Converting what the database driver returns (MySQL gives date / timedelta
# objects) into plain Python types.
# ---------------------------------------------------------------------------
def to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def to_time(value):
    """MySQL TIME columns arrive as timedelta; convert to datetime.time."""
    if isinstance(value, time):
        return value
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds())
        return time(seconds // 3600 % 24, seconds % 3600 // 60, seconds % 60)
    return time.fromisoformat(str(value))


def start_of(t_date, start_time):
    """Start datetime of a training."""
    return datetime.combine(to_date(t_date), to_time(start_time))


def end_of(t_date, start_time):
    return start_of(t_date, start_time) + timedelta(minutes=config.TRAINING_MINUTES)


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------
def weekday_number(d):
    """1 = Sunday ... 7 = Saturday (the numbering of Weekly_Time_Slot.weekday)."""
    return (d.weekday() + 1) % 7 + 1


def week_start(d):
    """The Sunday that starts the Sunday-Saturday week containing d."""
    return d - timedelta(days=(d.weekday() + 1) % 7)


def month_start(d):
    return d.replace(day=1)


def add_months(d, months):
    """Add (or subtract) months, clipping the day (31 Jan + 1 month = 28 Feb)."""
    index = d.year * 12 + d.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    first_next = date(year + (month == 12), month % 12 + 1, 1)
    last_day = (first_next - timedelta(days=1)).day
    return date(year, month, min(d.day, last_day))


WEEKDAY_NAMES = ["", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
