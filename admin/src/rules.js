// The booking rules, with no network or database, so they are easy to test.
export const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const STORE = {
  slug: "chromehearts",
  serviceId: "WHmjBONC1Mcf8VSqjWar", // Personal Shopping
  guestsField: "trkVmEJbezpC2ktv61EB",
  notesField: "ckN7e73ESupNsDR3jRmM",
  timeZone: "America/New_York",
  daysAhead: 13,
};

export const TIMES = [];
for (let m = 11 * 60; m <= 18 * 60 + 30; m += 30) {
  TIMES.push(`${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`);
}

const DAY_MS = 864e5;
const noon = (date) => Date.parse(`${date}T12:00:00Z`);
export const isDate = (s) => typeof s === "string" && /^\d{4}-\d\d-\d\d$/.test(s)
  && !Number.isNaN(noon(s)) && new Date(noon(s)).toISOString().slice(0, 10) === s;
export const daysBetween = (a, b) => Math.round(Math.abs(noon(a) - noon(b)) / DAY_MS);
export const addDays = (date, n) => new Date(noon(date) + n * DAY_MS).toISOString().slice(0, 10);
export const weekday = (date) => DAYS[(new Date(noon(date)).getUTCDay() + 6) % 7];

export function storeNow(now = new Date()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: STORE.timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(now).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}

/** Store hours: 11 to 7, Sundays 12 to 6. */
export function storeOpen({ date, time }) {
  const sunday = weekday(date) === "Sun";
  return time >= (sunday ? "12:00" : "11:00") && time < (sunday ? "18:00" : "19:00");
}

/** The store allows 1 appointment in 2 weeks and 2 in 30 days. */
export function overLimit(appts, date) {
  const gaps = appts.map((a) => daysBetween(a, date));
  return gaps.some((g) => g < 14) || gaps.filter((g) => g < 30).length >= 2;
}

/** First date after their latest appointment that the store's limits allow. */
export function nextAllowed(appts) {
  if (!appts.length) return null;
  let date = addDays([...appts].sort().pop(), 14);
  while (overLimit(appts, date)) date = addDays(date, 1);
  return date;
}

export const fitsTime = (r, slot) =>
  r.status === "waiting" && r.days.includes(weekday(slot.date)) && r.from <= slot.time && slot.time <= r.to;

/** Requests are given oldest first, and stay in that order. */
export function match(requests, slot) {
  const could = requests.filter((r) => fitsTime(r, slot));
  return {
    fits: could.filter((r) => !overLimit(r.appts, slot.date)),
    held: could.filter((r) => overLimit(r.appts, slot.date)),
  };
}

/** Of the open slots, the one this person would rather have. */
export function preferred(r, slots) {
  const ok = slots.filter((s) => fitsTime(r, s) && !overLimit(r.appts, s.date))
    .sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
  return (r.pick === "latest" ? ok[ok.length - 1] : ok[0]) || null;
}

/** Waitwhile's own link options fill in the form. The person still picks the time and sends it. */
export function bookingUrl(r) {
  const q = new URLSearchParams({
    registration: "booking", service: STORE.serviceId, partysize: String(r.party),
    firstname: r.first, lastname: r.last, phone: r.phone, email: r.email,
    [STORE.guestsField]: r.party > 1 ? r.guests : "N/A",
  });
  if (r.notes) q.set(STORE.notesField, r.notes);
  return `https://waitwhile.com/locations/${STORE.slug}/time?${q}`;
}

/** Checks a request sent from the form. Returns { error } or { value }. "own" words the errors for the person themselves. */
export function readRequest(b, own = false) {
  const their = own ? "your" : "their";
  const text = (v, max) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max) : "");
  const v = {
    first: text(b.first, 60), last: text(b.last, 60), email: text(b.email, 120).toLowerCase(),
    phone: text(b.phone, 40).replace(/\D/g, ""), party: Number(b.party),
    guests: text(b.guests, 300), notes: text(b.notes, 500),
    days: DAYS.filter((d) => Array.isArray(b.days) && b.days.includes(d)),
    from: b.from, to: b.to, pick: b.pick === "earliest" ? "earliest" : "latest",
    lastAppt: b.lastAppt || null,
  };
  if (v.phone.length === 11 && v.phone.startsWith("1")) v.phone = v.phone.slice(1);
  const bad = (error) => ({ error });
  if (!v.first || !v.last) return bad(`Add ${their} first and last name.`);
  if (v.phone.length !== 10) return bad("Add a 10-digit US mobile number.");
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.email)) return bad("Check the email address.");
  if (![1, 2, 3, 4].includes(v.party)) return bad("Pick a party size from 1 to 4.");
  if (v.party > 1 && !v.guests) return bad(`Add the full names of ${their} guests.`);
  if (v.party === 1) v.guests = "";
  if (!v.days.length) return bad("Pick at least one day.");
  if (!TIMES.includes(v.from) || !TIMES.includes(v.to)) return bad("Pick the earliest and latest time.");
  if (v.from > v.to) return bad("The latest time has to be after the earliest time.");
  if (v.lastAppt && !isDate(v.lastAppt)) return bad(`Check the date of ${their} last appointment.`);
  if (b.agreed !== true) return bad(own ? "Tick the box to agree first." : "They need to agree to the store rules first.");
  return { value: v };
}
