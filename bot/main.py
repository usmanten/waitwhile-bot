"""The bot: watch for an open slot that fits config.yaml, then book it.

Run by GitHub Actions every few minutes. Each run keeps watching for
`minutes_per_run` minutes, checking every few seconds, so there is no gap
between runs. Run it on your own computer with:  python -m bot.main
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time as clock
from datetime import datetime, timedelta
from pathlib import Path

import requests

from . import api, notify
from .config import ROOT, Settings, load_mail, load_person, load_settings

STATE = ROOT / "state" / "state.json"
ALERT_COOLDOWN = timedelta(hours=3)


# ---- tiny memory between runs (kept by the GitHub Actions cache) ---------
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(state: dict):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def should_alert(state: dict, key: str) -> bool:
    last = state.get("alerts", {}).get(key)
    if last and datetime.fromisoformat(last) > datetime.now() - ALERT_COOLDOWN:
        return False
    state.setdefault("alerts", {})[key] = datetime.now().isoformat()
    return True


# ---- choosing a slot ---------------------------------------------------------
def fits(slot: api.Slot, s: Settings) -> bool:
    d, t = slot.start.date(), slot.start.time()
    return (
        slot.start.weekday() in s.days
        and s.earliest_time <= t <= s.latest_time
        and (s.date_from is None or d >= s.date_from)
        and (s.date_to is None or d <= s.date_to)
    )


def ranked(slots: list[api.Slot], s: Settings) -> list[api.Slot]:
    good = [x for x in slots if fits(x, s)]
    return sorted(good, key=lambda x: x.start, reverse=(s.pick == "latest"))


def stop_bot():
    """After a booking, switch the GitHub workflow off so it can't book twice."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and token):
        return
    r = requests.put(
        f"https://api.github.com/repos/{repo}/actions/workflows/bot.yml/disable",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=20,
    )
    print("Workflow switched off." if r.status_code == 204 else f"Could not switch off workflow: {r.status_code}")


# ---- main loop -----------------------------------------------------------
def run() -> int:
    settings = load_settings()
    mail = load_mail()
    state = load_state()
    if state.get("booked"):
        print(f"Already booked ({state['booked']}). Nothing to do.")
        return 0

    session = requests.Session()
    short = api.short_name_from_url(settings.booking_url)
    loc = api.load_location(session, short, settings.service)
    tz = loc.timezone
    now = datetime.now(tz)
    print(f"{loc.display_name} | {loc.service_name} | party of {settings.party_size} | "
          f"bookings open {loc.max_notice.days} days ahead | store time {now:%a %H:%M}")

    if not (settings.active_from <= now.time() <= settings.active_until):
        print(f"Outside active hours ({settings.active_from:%H:%M}-{settings.active_until:%H:%M}). Exiting.")
        return 0
    if not loc.booking_open:
        print("The store has online booking switched off right now.")
        return 0

    person = None if settings.test_mode else load_person()
    booker = None
    tried: set[datetime] = set()
    deadline = clock.time() + settings.minutes_per_run * 60
    checks = 0
    try:
        from .booker import Booker, booking_link  # imported late: only needed when booking

        booker = Booker()
        link = booking_link(loc)

        if settings.test_mode:
            res = booker.book(loc, api.Slot(start=now, spots=0), settings, person)  # type: ignore[arg-type]
            notify.send(mail, "Test run worked" if res.status == "test_ok" else "Test run had a problem",
                        f"{res.message}\n\nBooking page: {link}\n\n"
                        "When you're ready for real bookings, set test_mode: false in config.yaml.",
                        res.screenshot)
            return 0 if res.status == "test_ok" else 1

        while clock.time() < deadline:
            now = datetime.now(tz)
            if now.time() > settings.active_until:
                break
            try:
                slots = api.open_slots(session, loc, now, now + loc.max_notice + timedelta(days=1))
            except requests.RequestException as exc:
                print(f"{now:%H:%M:%S} check failed ({exc}); retrying")
                clock.sleep(settings.check_every_seconds * 2)
                continue
            checks += 1
            choices = [s for s in ranked(slots, settings) if s.start not in tried]
            if checks % 12 == 1 or choices:
                print(f"{now:%H:%M:%S} {len(slots)} open slot(s), {len(choices)} fit your preferences")
            for slot in choices[:3]:
                tried.add(slot.start)
                print(f"Trying to book {slot.label()} ...")
                res = booker.book(loc, slot, settings, person)  # type: ignore[arg-type]
                print(f"  -> {res.status}: {res.message}")
                if res.status == "booked":
                    state["booked"] = slot.label()
                    save_state(state)
                    notify.send(
                        mail, f"Booked! {slot.label()}",
                        f"Your appointment is booked.\n\nStore: {loc.display_name}\nService: {loc.service_name}\n"
                        f"When: {slot.label()}\nParty size: {settings.party_size}\n\n"
                        "Waitwhile should also send its own confirmation by email or text.\n"
                        "The bot has switched itself off so it won't book again.",
                        res.screenshot,
                    )
                    stop_bot()
                    return 0
                if res.status == "blocked":
                    if should_alert(state, "blocked"):
                        notify.send(
                            mail, "Slot open but booking was blocked. Book it yourself now",
                            f"{slot.label()} is open, but the site blocked the automatic booking "
                            f"({res.message}).\n\nBook it yourself right away:\n{link}\n\n"
                            "The bot will keep trying in the meantime.",
                            res.screenshot,
                        )
                    break
                if res.status == "error" and should_alert(state, "error"):
                    notify.send(mail, "Booking attempt failed",
                                f"Tried to book {slot.label()} but something went wrong:\n{res.message}\n\n"
                                f"Book it yourself here:\n{link}", res.screenshot)
                # "taken": someone beat us to it, just keep going.
            clock.sleep(settings.check_every_seconds)
        print(f"Run finished after {checks} checks. No booking yet.")
        return 0
    except Exception as exc:
        if should_alert(state, "crash"):
            notify.send(mail, "The bot hit an error",
                        f"{type(exc).__name__}: {exc}\n\nIt will try again on the next run. "
                        f"If this keeps happening, check the Actions tab on GitHub.\n\n"
                        f"Booking page: {settings.booking_url}")
        raise
    finally:
        save_state(state)
        if booker:
            booker.close()


if __name__ == "__main__":
    sys.exit(run())
