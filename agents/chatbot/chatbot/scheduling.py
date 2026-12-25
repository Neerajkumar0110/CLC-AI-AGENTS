"""Bookable discovery-call slots: weekdays, within configured hours, local time."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def upcoming_slots(
    *,
    tz: str,
    hours: tuple[int, int],
    minutes: int,
    taken: set[str],
    now: datetime | None = None,
    days: int = 7,
    limit: int = 8,
    min_lead_minutes: int = 120,
) -> list[dict]:
    zone = ZoneInfo(tz)
    now = (now or datetime.now(zone)).astimezone(zone)
    earliest = now + timedelta(minutes=min_lead_minutes)
    slots: list[dict] = []
    day = now.date()
    for _ in range(days + 3):
        if day.weekday() < 5:  # Monday-Friday
            start = datetime(day.year, day.month, day.day, hours[0], tzinfo=zone)
            end = datetime(day.year, day.month, day.day, hours[1], tzinfo=zone)
            while start + timedelta(minutes=minutes) <= end:
                iso = start.isoformat()
                if start >= earliest and iso not in taken:
                    slots.append({"slot_id": iso, "label": start.strftime("%a %d %b, %I:%M %p ") + start.tzname()})
                    if len(slots) >= limit:
                        return slots
                start += timedelta(minutes=minutes)
        day += timedelta(days=1)
    return slots
