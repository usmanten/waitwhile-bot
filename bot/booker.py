"""Books a slot by clicking through the real Waitwhile booking page.

The booking page uses Google reCAPTCHA. The bot never tries to get around it:
if the page refuses the booking or asks for any check, the bot stops and sends
you the link so you can book by hand.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import Page, TimeoutError as PWTimeout, sync_playwright

from .api import Location, Slot, booking_link  # noqa: F401 (re-exported)
from .config import Person, Settings

SHOTS = Path("screenshots")

BLOCK_WORDS = re.compile(
    r"captcha|verify you|verification|are you a robot|not a robot|unusual traffic|"
    r"suspicious|security check|confirm you are human|too many requests",
    re.I,
)
TAKEN_WORDS = re.compile(
    r"no longer available|not available|already (been )?(taken|booked)|fully booked|"
    r"choose another|pick another|select another|slot is full",
    re.I,
)
SUCCESS_WORDS = re.compile(
    r"you'?re booked|booking (is )?confirmed|appointment (is )?confirmed|booking request sent|"
    r"you have been booked|you have a booking|add to calendar|cancel booking|reschedule",
    re.I,
)


class RobotCheck(Exception):
    """Waitwhile showed its "verify you're not a robot" box. Only a person can do that."""


ROBOT_TEXT = re.compile(r"not a robot|verify you.re", re.I)


def robot_check_showing(page: Page) -> bool:
    """True if a visible reCAPTCHA checkbox or picture challenge is on screen.
    (The page always loads an invisible reCAPTCHA too; that one is ignored.)"""
    try:
        if page.get_by_text(ROBOT_TEXT).filter(visible=True).count():
            return True
        for frame in page.locator("iframe[src*='recaptcha']").all():
            src = frame.get_attribute("src") or ""
            if "size=invisible" not in src and frame.is_visible():
                return True
    except Exception:
        pass
    return False


@dataclass
class Result:
    status: str  # "booked" | "taken" | "blocked" | "error" | "test_ok"
    message: str
    screenshot: Path | None = None



class Booker:
    """Keeps one browser open for the whole run so a booking starts fast."""

    def __init__(self, headless: bool = True):
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=headless, args=["--disable-blink-features=AutomationControlled"]
        )
        self._ctx = self._browser.new_context(
            locale="en-US",
            timezone_id="America/New_York",
            viewport={"width": 1280, "height": 900},
        )
        SHOTS.mkdir(exist_ok=True)

    def close(self):
        try:
            self._ctx.close()
            self._browser.close()
        finally:
            self._pw.stop()

    # ---- helpers -------------------------------------------------------
    def _shot(self, page: Page, name: str) -> Path:
        path = SHOTS / f"{name}.png"
        try:
            page.screenshot(path=str(path), full_page=True)
        except Exception:
            pass
        return path

    @staticmethod
    def _text(page: Page) -> str:
        try:
            return page.locator("body").inner_text(timeout=3000)
        except Exception:
            return ""

    # ---- steps ---------------------------------------------------------
    def _open_to_date_step(self, page: Page, loc: Location, settings: Settings):
        page.goto(booking_link(loc), wait_until="domcontentloaded", timeout=30000)
        # Service (skipped by stores that offer only one)
        service_btn = page.get_by_role("button", name=re.compile(re.escape(loc.service_name), re.I))
        party_heading = page.get_by_role("heading", name=re.compile("party size", re.I))
        service_btn.first.or_(party_heading).wait_for(timeout=20000)
        if service_btn.count():
            service_btn.first.click()
        # Party size (only shown when the store asks for it)
        try:
            party_heading.wait_for(timeout=8000)
            page.get_by_text(str(settings.party_size), exact=True).first.click()
        except PWTimeout:
            pass
        page.get_by_role("heading", name=re.compile("date and time|select a time|select time", re.I)).wait_for(
            timeout=20000
        )

    def _pick_slot(self, page: Page, slot: Slot) -> bool:
        day_label = slot.start.strftime("%a, %b %-d, %Y")  # "Tue, Dec 22, 2026"
        day = page.get_by_role("radio", name=day_label)
        for _ in range(6):  # page forward through the date strip if needed
            if day.count() and day.first.is_visible():
                break
            later = page.get_by_role("button", name=re.compile("later dates", re.I))
            if not later.count() or later.first.is_disabled():
                break
            later.first.click()
            page.wait_for_timeout(300)
        if not day.count():
            return False
        day.first.click(force=True)
        time_txt = slot.start.strftime("%-I:%M")
        ampm = slot.start.strftime("%p")
        pattern = re.compile(rf"^\s*{time_txt}\s*{ampm}", re.I)
        btn = page.get_by_role("button", name=pattern).or_(page.get_by_role("radio", name=pattern))
        try:
            btn.first.wait_for(timeout=8000)
        except PWTimeout:
            return False
        btn.first.click()
        return True

    def _fill_details(self, page: Page, person: Person, notes: str):
        """Fill the details form. Waitwhile names its inputs form_<field>,
        e.g. form_firstName, form_lastName, form_name, form_phone, form_email."""

        def fill(names: list[str], label_re: str, value: str):
            if not value:
                return
            for n in names:
                box = page.locator(f"input[name='{n}'], textarea[name='{n}']")
                if box.count():
                    box.first.fill(value, timeout=3000)
                    return
            box = page.get_by_role("textbox", name=re.compile(label_re, re.I))
            if box.count():
                box.first.fill(value, timeout=3000)

        full = f"{person.first_name} {person.last_name}".strip()
        if page.locator("input[name='form_firstName']").count() or \
                page.get_by_role("textbox", name=re.compile(r"^first name", re.I)).count():
            fill(["form_firstName"], r"^first name", person.first_name)
            fill(["form_lastName"], r"^last name", person.last_name or "-")
        else:
            fill(["form_name"], r"^(full )?name", full)
        fill(["form_phone"], r"phone|mobile", person.phone)
        fill(["form_email"], r"e-?mail", person.email)
        fill(["form_notes"], r"note|comment|message", notes)
        # Tick any required policy / consent boxes the store shows.
        for box in page.get_by_role("checkbox").all():
            try:
                if box.is_visible() and not box.is_checked():
                    box.check(force=True)
            except Exception:
                pass

    def _fill_and_submit(self, page: Page, person: Person, notes: str):
        """Walk through the remaining steps. On this store that is the details
        form (first name, last name, phone number, email, notes), sometimes a
        "Continue" step, and finally the "Schedule booking" button."""
        final = page.get_by_role("button", name=re.compile(r"^\s*schedule booking|^\s*book now|^\s*confirm booking|^\s*join the line", re.I))
        cont = page.get_by_role("button", name=re.compile(r"^\s*(continue|next)\s*$", re.I))
        # Wait for the details form, or for the robot check that can pop up
        # right after a time is picked.
        for _ in range(60):
            if robot_check_showing(page):
                raise RobotCheck()
            if page.get_by_role("textbox").or_(final).or_(cont).count():
                break
            page.wait_for_timeout(250)
        filled = False
        for _ in range(5):
            page.wait_for_timeout(400)
            if robot_check_showing(page):
                raise RobotCheck()
            if not filled and page.get_by_role("textbox").count():
                self._fill_details(page, person, notes)
                filled = True
            if final.count() and final.last.is_visible():
                try:
                    final.last.click(timeout=8000)  # waits until the form is valid
                except PWTimeout:
                    if robot_check_showing(page):
                        raise RobotCheck()
                    raise RuntimeError("The booking form has a required question the bot can't answer")
                return
            if cont.count() and cont.last.is_visible() and cont.last.is_enabled():
                cont.last.click()
                continue
        # Fall back to any button that looks like a final submit.
        page.get_by_role("button", name=re.compile(r"^(book|confirm|submit|complete|schedule|reserve)", re.I)).last.click()

    # ---- public --------------------------------------------------------
    def book(self, loc: Location, slot: Slot, settings: Settings, person: Person) -> Result:
        page = self._ctx.new_page()
        tag = slot.start.strftime("%Y%m%d-%H%M")
        try:
            self._open_to_date_step(page, loc, settings)
            if settings.test_mode:
                shot = self._shot(page, f"test-{tag}")
                return Result("test_ok", "Test mode: reached the date and time step. Nothing was booked.", shot)
            if not self._pick_slot(page, slot):
                return Result("taken", f"{slot.label()} was gone by the time the page loaded.")
            self._fill_and_submit(page, person, settings.notes)
            # Wait for the page to react: new address, success text, or an error.
            for _ in range(40):
                page.wait_for_timeout(500)
                body = self._text(page)
                still_on_form = page.get_by_role("button", name=re.compile(r"schedule booking|join the line", re.I)).count() > 0
                if SUCCESS_WORDS.search(body) and not still_on_form:
                    if not TAKEN_WORDS.search(body):
                        shot = self._shot(page, f"booked-{tag}")
                        return Result("booked", f"Booked {slot.label()}.", shot)
                if robot_check_showing(page) or BLOCK_WORDS.search(body):
                    return Result("blocked", "The site asked for a verification check.", self._shot(page, f"blocked-{tag}"))
                if TAKEN_WORDS.search(body):
                    return Result("taken", f"{slot.label()} was taken by someone else first.", self._shot(page, f"taken-{tag}"))
                if re.search(r"something went wrong|error|try again", body, re.I):
                    return Result("blocked", "The site refused the booking (it may have flagged the bot).",
                                  self._shot(page, f"refused-{tag}"))
            return Result("error", "The page did not confirm the booking in time.", self._shot(page, f"unclear-{tag}"))
        except RobotCheck:
            return Result("blocked", "Waitwhile showed its \"verify you're not a robot\" box right after the bot picked the time.",
                          self._shot(page, f"robot-{tag}"))
        except Exception as exc:
            return Result("error", f"{type(exc).__name__}: {exc}", self._shot(page, f"error-{tag}"))
        finally:
            page.close()
