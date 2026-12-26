"""Reads Waitwhile's public (no-login) data: location settings and open slots.

These are the same requests the booking page itself makes in your browser.
Reading them is fast and light, so the bot uses them to *watch* for openings.
Actually booking always goes through the real booking page (see booker.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

API = "https://api.waitwhile.com/v2/public"
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (appointment-watcher; personal use)",
    "Origin": "https://waitwhile.com",
    "Referer": "https://waitwhile.com/",
}


@dataclass
class Location:
    short_name: str
    display_name: str
    timezone: ZoneInfo
    max_notice: timedelta  # how far ahead bookings open (e.g. 12 days)
    min_notice: timedelta  # how soon a slot stops being bookable (e.g. 12 hours)
    service_id: str
    service_name: str
    booking_open: bool


@dataclass
class Slot:
    start: datetime  # local time at the store
    spots: int

    def label(self) -> str:
        return self.start.strftime("%a %b %-d, %Y at %-I:%M %p")


def booking_link(loc: "Location") -> str:
    """Opens straight on the service choice (one tap fewer than the welcome page)."""
    return f"https://waitwhile.com/locations/{loc.short_name}/services?registration=booking"


def short_name_from_url(url: str) -> str:
    """'https://waitwhile.com/locations/chromehearts/...' -> 'chromehearts'."""
    m = re.search(r"waitwhile\.com/(?:locations|book|welcome)/([^/?#]+)", url)
    if not m:
        raise ValueError(
            f"That doesn't look like a Waitwhile booking link: {url!r}. "
            "It should look like https://waitwhile.com/locations/<name>"
        )
    return m.group(1)


def _get(session: requests.Session, path: str, **params):
    r = session.get(f"{API}{path}", params=params, headers=HEADERS, timeout=15)
    r.raise_for_status()
    return r.json()


def load_location(session: requests.Session, short_name: str, service_name: str) -> Location:
    data = _get(session, f"/locations/{short_name}")
    services = data.get("servicesById") or {}
    wanted = service_name.strip().lower()
    match = None
    for sid, s in services.items():
        names = {str(s.get("displayName", "")).lower(), str(s.get("name", "")).lower()}
        if wanted in names and s.get("isActiveBooking", True):
            match = (sid, s.get("displayName") or s.get("name"))
            break
    if not match:
        choices = sorted(
            s.get("displayName") or s.get("name")
            for sid, s in services.items()
            if s.get("parentId")  # skip category headers
        )
        raise ValueError(f"Service {service_name!r} not found. Choices: {', '.join(choices)}")
    return Location(
        short_name=short_name,
        display_name=data.get("displayName") or data.get("name") or short_name,
        timezone=ZoneInfo(data.get("timezone") or "America/New_York"),
        max_notice=timedelta(seconds=data.get("bookingMaxNotice") or 0),
        min_notice=timedelta(seconds=data.get("bookingMinNotice") or 0),
        service_id=match[0],
        service_name=match[1],
        booking_open=bool(data.get("isBookingOpen", True) and data.get("isPublicBooking", True)),
    )


def open_slots(session: requests.Session, loc: Location, start: datetime, end: datetime) -> list[Slot]:
    """Every slot between start and end (store-local times) that has a free spot."""
    fmt = "%Y-%m-%dT%H:%M"
    rows = _get(
        session,
        f"/visits/{loc.short_name}/availability",
        fromDate=start.strftime(fmt),
        toDate=end.strftime(fmt),
        serviceDuration=1800,
        serviceIds=loc.service_id,
    )
    slots = []
    for row in rows:
        free = row.get("numAvailableSpots") or 0
        if free <= 0 or not row.get("isWithinHours", True):
            continue
        when = datetime.strptime(row["date"][:16], fmt).replace(tzinfo=loc.timezone)
        slots.append(Slot(start=when, spots=free))
    return slots
