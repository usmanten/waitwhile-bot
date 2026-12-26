"""The bot: watch for an open slot that fits config.yaml, then book it.

On GitHub Actions each run lasts `minutes_per_run` minutes (up to 5.5 hours),
checks every few seconds during active hours, waits quietly outside them, and
then starts the next run itself. GitHub's own timer is only a backup starter,
because in practice it fires just a few times a day.
Run it on your own computer with:  python -m bot.main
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


def manual_steps(loc: api.Location, s: Settings, slot: api.Slot) -> str:
    """Waitwhile has no known link that pre-fills these choices, so spell out the taps."""
    return (
        f"1. Open {api.booking_link(loc)}\n"
        f"2. Tap \"{loc.service_name}\"\n"
        f"3. Tap {s.party_size} for party size\n"
        f"4. Tap {slot.start.strftime('%a %-d %b')} in the date row (use the > arrow if it's not shown)\n"
        f"5. Tap {slot.start.strftime('%-I:%M %p')}, fill in your details and tap \"Schedule booking\""
    )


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


def start_next_run():
    """Queue the next GitHub run so watching never stops between runs."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    ref = os.environ.get("GITHUB_REF_NAME") or "main"
    if not (repo and token):
        return
    r = requests.post(
        f"https://api.github.com/repos/{repo}/actions/workflows/bot.yml/dispatches",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={"ref": ref},
        timeout=20,
    )
    print("Next run queued." if r.status_code == 204 else f"Could not queue next run: {r.status_code} {r.text[:200]}")


def active(now: datetime, s: Settings) -> bool:
    return s.active_from <= now.time() <= s.active_until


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

    if settings.test_mode and not active(now, settings):
        print(f"Outside active hours ({settings.active_from:%H:%M}-{settings.active_until:%H:%M}). "
              "Test runs only work during them. Exiting.")
        return 0
    if not loc.booking_open:
        print("The store has online booking switched off right now.")

    person = None if settings.test_mode else load_person()
    booker = None
    tried: set[datetime] = set()
    started = clock.time()
    deadline = started + settings.minutes_per_run * 60
    checks = 0
    try:
        from .booker import Booker  # imported late: only needed when booking

        booker = Booker()
        link = api.booking_link(loc)

        if settings.test_mode:
            res = booker.book(loc, api.Slot(start=now, spots=0), settings, person)  # type: ignore[arg-type]
            notify.send(mail, "Test run worked" if res.status == "test_ok" else "Test run had a problem",
                        f"{res.message}\n\nBooking page: {link}\n\n"
                        "When you're ready for real bookings, set test_mode: false in config.yaml.",
                        res.screenshot)
            return 0 if res.status == "test_ok" else 1

        idle_logged = False
        while clock.time() < deadline:
            now = datetime.now(tz)
            if not active(now, settings):
                if not idle_logged:
                    print(f"{now:%H:%M} outside active hours; waiting quietly.")
                    idle_logged = True
                clock.sleep(min(60, max(1, deadline - clock.time())))
                continue
            idle_logged = False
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
                if res.status in ("blocked", "error") and should_alert(state, f"{res.status}-{slot.start:%Y%m%d%H%M}"):
                    if res.status == "blocked":
                        subject = f"BOOK NOW: {slot.label()} is open"
                        why = ("Waitwhile asked the bot to prove it's not a robot, which only a person can do. "
                               "Spots go within a minute, so be quick.")
                    else:
                        subject = f"Booking attempt failed: {slot.label()}"
                        why = f"Something went wrong while booking:\n{res.message}"
                    notify.send(
                        mail, subject,
                        f"{slot.label()} is open (party of {settings.party_size}).\n{why}\n\n"
                        f"To book it yourself:\n{manual_steps(loc, settings, slot)}\n\n"
                        "The bot keeps watching in the meantime.",
                        res.screenshot,
                    )
                    if res.status == "blocked":
                        break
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
        # Keep the chain going, unless this run booked, was a test, or died
        # within a few minutes (so a broken setup can't loop endlessly).
        ran_long_enough = clock.time() - started > 5 * 60
        if not settings.test_mode and not state.get("booked") and ran_long_enough:
            start_next_run()


if __name__ == "__main__":
    sys.exit(run())
