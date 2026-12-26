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
import signal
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
REPEAT_GAP = 120  # seconds before the same slot can be emailed again
MIN_RUN_FOR_CHAIN = 300  # a run that dies sooner does not start another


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
    """No link pre-fills these choices, so spell out the taps. The services
    link stays in the appointment flow and skips the welcome page."""
    return (
        f"1. Open {api.booking_link(loc)}\n"
        f"2. Tap \"{loc.service_name}\"\n"
        f"3. Tap {s.party_size} for party size\n"
        f"4. Tap {slot.start.strftime('%a %-d %b')} in the date row (use the > arrow if it's not shown)\n"
        f"5. Tap {slot.start.strftime('%-I:%M %p')}, fill in your details and tap the button at the bottom\n"
        f"   Before tapping it, check the form's \"Date & Time\" shows {slot.start.strftime('%a %-d %b, %-I:%M %p')}.\n"
        "   The last button should say \"Schedule booking\". If it says \"Join the line\", no time was\n"
        "   picked and it would put you in the walk-in line instead: go back and pick the time."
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


class Stopped(BaseException):
    """The run was cancelled (GitHub's Cancel button sends SIGINT, then SIGTERM)."""


def _on_stop(signum, frame):
    raise Stopped()


def active(now: datetime, s: Settings) -> bool:
    return s.active_from <= now.time() <= s.active_until


# ---- main loop -----------------------------------------------------------
def alert_new_openings(mail, loc: api.Location, s: Settings, new: list[api.Slot]):
    """One email per opening: every slot that just went from full to open."""
    first = new[0]
    more = ""
    if len(new) > 1:
        more = "\n\nAlso just opened:\n" + "\n".join(f"- {x.label()}" for x in new[1:])
    subject = f"OPEN NOW: {first.label()}" + (f" (+{len(new) - 1} more)" if len(new) > 1 else "")
    notify.send(
        mail, subject,
        f"{first.label()} just opened at {loc.display_name} ({loc.service_name}, party of {s.party_size})."
        f"{more}\n\nSpots usually go within a minute, so be quick.\n\n"
        f"To book it:\n{manual_steps(loc, s, first)}\n\n"
        "The bot keeps watching and will email again when something else opens.",
    )


def run() -> int:
    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)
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
    mode = "auto-booking" if settings.auto_book else "alerts only"
    print(f"{loc.display_name} | {loc.service_name} | party of {settings.party_size} | {mode} | "
          f"bookings open {loc.max_notice.days} days ahead | store time {now:%a %H:%M}")

    if settings.test_mode and not active(now, settings):
        print(f"Outside active hours ({settings.active_from:%H:%M}-{settings.active_until:%H:%M}). "
              "Test runs only work during them. Exiting.")
        return 0
    if not loc.booking_open:
        print("The store has online booking switched off right now.")

    person = load_person() if settings.auto_book and not settings.test_mode else None
    booker = None
    tried: set[datetime] = set()
    # Slots that were open at the last check (carried over from the previous run),
    # so a slot only triggers an email when it goes from full to open.
    was_open: set[str] = set(state.get("open_slots", []))
    last_emailed: dict[datetime, float] = {}
    started = clock.time()
    stopped = False
    deadline = started + settings.minutes_per_run * 60
    checks = 0
    try:
        link = api.booking_link(loc)
        if settings.auto_book or settings.test_mode:
            from .booker import Booker  # imported late: only needed for the browser

            booker = Booker()

        if settings.test_mode:
            slots = ranked(api.open_slots(session, loc, now, now + loc.max_notice + timedelta(days=1)), settings)
            res = booker.book(loc, api.Slot(start=now, spots=0), settings, person)  # type: ignore[union-attr,arg-type]
            notify.send(
                mail, "Test run worked" if res.status == "test_ok" else "Test run had a problem",
                f"{res.message}\n\nRight now {len(slots)} slot(s) fit your preferences.\n"
                f"Booking page: {link}\n\n"
                "When you're ready, set test_mode: false in config.yaml.",
                res.screenshot,
            )
            return 0 if res.status == "test_ok" else 1

        idle_logged = False
        while clock.time() < deadline:
            now = datetime.now(tz)
            if not active(now, settings):
                if not idle_logged:
                    print(f"{now:%H:%M} outside active hours; waiting quietly.")
                    idle_logged = True
                    was_open = set()  # start fresh each day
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
            fitting = ranked(slots, settings)
            open_now = {x.start.isoformat() for x in fitting}
            # Newly open since the last check. A slot that flickers (someone's
            # hold expiring) is emailed again only after REPEAT_GAP.
            new = [x for x in fitting if x.start.isoformat() not in was_open
                   and clock.time() - last_emailed.get(x.start, 0) > REPEAT_GAP]
            was_open = open_now
            state["open_slots"] = sorted(open_now)
            if checks % 60 == 1 or new:
                print(f"{now:%H:%M:%S} {len(slots)} open slot(s), {len(fitting)} fit, {len(new)} just opened")

            if new and not settings.auto_book:
                alert_new_openings(mail, loc, settings, new)
                for x in new:
                    last_emailed[x.start] = clock.time()
                save_state(state)

            for slot in ([x for x in fitting if x.start not in tried][:3] if settings.auto_book else []):
                tried.add(slot.start)
                print(f"Trying to book {slot.label()} ...")
                res = booker.book(loc, slot, settings, person)  # type: ignore[union-attr,arg-type]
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
                    why = ("Waitwhile asked the bot to prove it's not a robot, which only a person can do."
                           if res.status == "blocked" else f"Something went wrong while booking:\n{res.message}")
                    notify.send(
                        mail, f"BOOK NOW: {slot.label()} is open",
                        f"{slot.label()} is open (party of {settings.party_size}).\n{why}\n\n"
                        f"To book it yourself:\n{manual_steps(loc, settings, slot)}\n\n"
                        "The bot keeps watching in the meantime.",
                        res.screenshot,
                    )
                    if res.status == "blocked":
                        break
                # "taken": someone beat us to it, just keep going.
            clock.sleep(settings.check_every_seconds)
        print(f"Run finished after {checks} checks.")
        return 0
    except Stopped:
        stopped = True
        print("Run was cancelled. Not starting another one.")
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
        ran_long_enough = clock.time() - started > MIN_RUN_FOR_CHAIN
        if not settings.test_mode and not state.get("booked") and ran_long_enough and not stopped:
            start_next_run()


if __name__ == "__main__":
    sys.exit(run())
