"""Loads config.yaml (your preferences) and the private details from secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

import yaml

DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    booking_url: str
    service: str
    party_size: int
    pick: str  # "latest" or "earliest"
    days: list[int]  # 0 = Monday
    earliest_time: time
    latest_time: time
    date_from: date | None
    date_to: date | None
    test_mode: bool
    auto_book: bool
    active_from: time
    active_until: time
    check_every_seconds: int
    minutes_per_run: int
    notes: str = ""


@dataclass
class Person:
    first_name: str
    last_name: str
    phone: str
    email: str


@dataclass
class Mail:
    gmail_address: str
    gmail_app_password: str
    send_to: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return bool(self.gmail_address and self.gmail_app_password and self.send_to)


def _time(value, default: str) -> time:
    return datetime.strptime(str(value or default).strip(), "%H:%M").time()


def _date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()


def load_settings(path: Path | None = None) -> Settings:
    path = path or ROOT / "config.yaml"
    raw = yaml.safe_load(path.read_text()) or {}
    days_raw = raw.get("days") or DAY_NAMES
    days = []
    for d in days_raw:
        key = str(d).strip().lower()[:3]
        if key not in DAY_NAMES:
            raise ValueError(f"config.yaml: unknown day {d!r}. Use mon, tue, wed, thu, fri, sat, sun.")
        days.append(DAY_NAMES.index(key))
    window = raw.get("date_window") or {}
    sched = raw.get("schedule") or {}
    pick = str(raw.get("pick", "latest")).lower()
    if pick not in ("latest", "earliest"):
        raise ValueError("config.yaml: 'pick' must be latest or earliest.")
    s = Settings(
        booking_url=str(raw["booking_url"]).strip(),
        service=str(raw["service"]).strip(),
        party_size=int(raw.get("party_size", 1)),
        pick=pick,
        days=days,
        earliest_time=_time(raw.get("earliest_time"), "00:00"),
        latest_time=_time(raw.get("latest_time"), "23:59"),
        date_from=_date(window.get("from")),
        date_to=_date(window.get("to")),
        test_mode=bool(raw.get("test_mode", False)),
        auto_book=bool(raw.get("auto_book", False)),
        active_from=_time(sched.get("active_from"), "00:00"),
        active_until=_time(sched.get("active_until"), "23:59"),
        check_every_seconds=max(3, int(sched.get("check_every_seconds", 5))),
        minutes_per_run=max(1, min(330, int(sched.get("minutes_per_run", 300)))),
        notes=str(raw.get("notes") or ""),
    )
    return s


def load_person() -> Person:
    full = os.environ.get("BOOKING_NAME", "").strip()
    first, _, last = full.partition(" ")
    person = Person(
        first_name=os.environ.get("BOOKING_FIRST_NAME", first).strip(),
        last_name=os.environ.get("BOOKING_LAST_NAME", last).strip(),
        phone=os.environ.get("BOOKING_PHONE", "").strip(),
        email=os.environ.get("BOOKING_EMAIL", "").strip(),
    )
    missing = [k for k, v in {"BOOKING_NAME": person.first_name, "BOOKING_PHONE": person.phone,
                              "BOOKING_EMAIL": person.email}.items() if not v]
    if missing:
        raise RuntimeError("Missing GitHub secret(s): " + ", ".join(missing))
    return person


def load_mail() -> Mail:
    to = os.environ.get("ALERT_EMAIL_TO", "") or os.environ.get("BOOKING_EMAIL", "")
    return Mail(
        gmail_address=os.environ.get("GMAIL_ADDRESS", "").strip(),
        gmail_app_password=os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip(),
        send_to=[a.strip() for a in to.split(",") if a.strip()],
    )
