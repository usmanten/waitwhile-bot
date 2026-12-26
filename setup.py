#!/usr/bin/env python3
"""Setup wizard: answers a few questions and writes config.yaml for you.

Run it with:   python setup.py
It only writes your preferences. Your name, phone, email and Gmail password
are NOT asked here: those go into GitHub secrets (see the README).
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config.yaml"
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def ask(question: str, default: str = "", check=None) -> str:
    while True:
        hint = f" [{default}]" if default else ""
        answer = input(f"\n{question}{hint}\n> ").strip() or default
        if check is None:
            return answer
        error = check(answer)
        if not error:
            return answer
        print(f"  Sorry: {error}")


def check_url(v):
    return None if re.search(r"waitwhile\.com/(locations|book|welcome)/[^/?#]+", v) else \
        "paste the full link, like https://waitwhile.com/locations/storename"


def check_int(v):
    return None if v.isdigit() and 1 <= int(v) <= 20 else "type a number like 2"


def check_time(v):
    try:
        datetime.strptime(v, "%H:%M")
        return None
    except ValueError:
        return "use 24-hour time like 11:00 or 18:30"


def check_date(v):
    if v.lower() in ("", "none", "any"):
        return None
    try:
        datetime.strptime(v, "%Y-%m-%d")
        return None
    except ValueError:
        return "use the form 2027-01-31, or press Enter for no limit"


def check_days(v):
    if v.lower() in ("any", "all", ""):
        return None
    bad = [d for d in re.split(r"[\s,]+", v.lower()) if d and d[:3] not in DAYS]
    return f"don't recognise {', '.join(bad)}" if bad else None


def check_yes_no(v):
    return None if v.lower()[:1] in ("y", "n") else "type yes or no"


def services_for(url: str) -> list[str]:
    """Try to list the store's services so you can pick one by number."""
    try:
        import requests
        sys.path.insert(0, str(CONFIG.parent))
        from bot.api import HEADERS, short_name_from_url

        short = short_name_from_url(url)
        r = requests.get(f"https://api.waitwhile.com/v2/public/locations/{short}", headers=HEADERS, timeout=15)
        r.raise_for_status()
        svcs = r.json().get("servicesById") or {}
        return sorted(s.get("displayName") or s.get("name") for s in svcs.values()
                      if s.get("parentId") and s.get("isActiveBooking", True))
    except Exception:
        return []


def main():
    print("=" * 60)
    print(" Booking bot setup")
    print(" Press Enter to accept the suggestion in [brackets].")
    print("=" * 60)

    url = ask("1. Paste the Waitwhile booking link:",
              "https://waitwhile.com/locations/chromehearts", check_url)

    services = services_for(url)
    if services:
        print("\n   Services at this store:")
        for i, name in enumerate(services, 1):
            print(f"     {i}. {name}")
        pick = ask("2. Which service? Type its number or name:", "1")
        service = services[int(pick) - 1] if pick.isdigit() and 0 < int(pick) <= len(services) else pick
    else:
        service = ask("2. Which service? Type it exactly as the booking page shows it:", "Personal Shopping")

    party = ask("3. How many people (party size)?", "2", check_int)

    order = ask("4. Which appointment should the bot grab first?\n"
                "   latest   = the furthest-away date it can get\n"
                "   earliest = the soonest date it can get", "latest",
                lambda v: None if v.lower() in ("latest", "earliest") else "type latest or earliest")

    days = ask("5. Which days are OK? e.g. 'sat, sun' or 'any':", "any", check_days)
    day_list = DAYS if days.lower() in ("any", "all", "") else \
        [d[:3] for d in re.split(r"[\s,]+", days.lower()) if d]

    earliest = ask("6. Earliest start time you'd accept (24-hour, New York time):", "11:00", check_time)
    latest = ask("7. Latest start time you'd accept (24-hour, New York time):", "18:30", check_time)

    d_from = ask("8. Don't book before this date (YYYY-MM-DD), or Enter for no limit:", "", check_date)
    d_to = ask("9. Don't book after this date (YYYY-MM-DD), or Enter for no limit:", "", check_date)

    test = ask("10. Start with a TEST RUN? It sends one test email and nothing else. (yes/no)",
               "no", check_yes_no)

    def ymd(v):
        return f'"{v}"' if v and v.lower() not in ("none", "any") else "null"

    text = f"""# Booking bot settings. Made by setup.py; you can also edit this file by hand.
# Personal details (name, phone, email) are NOT here. They are GitHub secrets.

booking_url: {url}
service: "{service}"
party_size: {int(party)}

# latest = grab the furthest-away date first, earliest = the soonest first
pick: {order.lower()}

# Days and times you're happy with (New York time, 24-hour clock)
days: [{", ".join(day_list)}]
earliest_time: "{earliest}"
latest_time: "{latest}"

# Optional date limits. null means no limit.
date_window:
  from: {ymd(d_from)}
  to: {ymd(d_to)}

# Optional note added to the booking form
notes: ""

# false = just email the moment a matching slot opens. true = also try to book it.
auto_book: false

# true = one practice run that sends a test email and books nothing.
test_mode: {"true" if test.lower().startswith("y") else "false"}

# When the bot watches (New York time). This store releases each half-hour
# slot exactly 12 days ahead, during opening hours, so watch around then.
schedule:
  active_from: "10:55"
  active_until: "19:05"
  check_every_seconds: 5
  minutes_per_run: 10
"""
    CONFIG.write_text(text)
    print("\n" + "=" * 60)
    print(f" Saved {CONFIG.name}. Here's what the bot will do:")
    print(f"   {service}, party of {party}, {order} first,")
    print(f"   on {', '.join(day_list)}, starting between {earliest} and {latest}.")
    print(" Next: upload config.yaml to GitHub (see the README, step 6).")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled. Nothing was saved.")
