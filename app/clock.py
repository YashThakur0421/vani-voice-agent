"""The college is in India, and India has one time zone all year (UTC+5:30).
The online server runs in UTC, so we never ask the machine for the date. We always ask here."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def now():
    """The time now in India, without a time-zone tag (that is how it is saved in the database)."""
    return datetime.now(IST).replace(tzinfo=None)


def today():
    return now().date()
