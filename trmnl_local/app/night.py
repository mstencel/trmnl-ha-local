"""Night mode: whether a moment falls in the night window, and when that night ends."""

import re
from datetime import datetime, time, timedelta

_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse_hhmm(value: str) -> time | None:
    match = _HHMM.match(value or "")
    return time(int(match[1]), int(match[2])) if match else None


def night_until(local_now: datetime, start: str, end: str) -> datetime | None:
    """The moment the current night ends, or None if local_now is not inside the night window."""
    s, e = parse_hhmm(start), parse_hhmm(end)
    if s is None or e is None or s == e:
        return None
    t = local_now.time()
    end_today = local_now.replace(hour=e.hour, minute=e.minute, second=0, microsecond=0)
    if s < e:
        return end_today if s <= t < e else None
    if t >= s:
        return end_today + timedelta(days=1)
    if t < e:
        return end_today
    return None


RENDER_LEAD = timedelta(minutes=5)


def render_lead(render_seconds: int) -> timedelta:
    """How long before morning screenshots resume: at least one full cycle, so the wake at
    night_end gets fresh images."""
    return max(RENDER_LEAD, timedelta(seconds=render_seconds + 60))


def rendering_paused(local_now: datetime, start: str, end: str, lead: timedelta = RENDER_LEAD) -> bool:
    """No screenshots at night; they resume `lead` before night_end for the morning wake."""
    return (night_until(local_now, start, end) is not None
            and night_until(local_now + lead, start, end) is not None)
