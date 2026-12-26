// Looks for open times and emails the team. It never books anything.
// It is light on Waitwhile on purpose: every 30 seconds, only in store hours,
// only while someone is waiting, and it stops itself if Waitwhile pushes back.
import { STORE, addDays, match, storeNow, storeOpen } from "./rules.js";
import { loadRequests, loadSettings, saveSettings } from "./db.js";
import { sendMail } from "./smtp.js";

const MIN = 60000;
export const agreed = (env) => env.WAITWHILE_AGREED === "yes";

export function niceSlot({ date, time }) {
  const [h, m] = time.split(":").map(Number);
  const day = new Date(`${date}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
  return `${day} at ${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}

class Refused extends Error {
  constructor(status, waitMs) { super(`Waitwhile answered ${status}`); this.status = status; this.waitMs = waitMs; }
}

async function openSlots(env, now) {
  const { date, time } = storeNow(now);
  const q = new URLSearchParams({ fromDate: `${date}T${time}`, toDate: `${addDays(date, STORE.daysAhead)}T00:00`,
    serviceDuration: "1800", serviceIds: STORE.serviceId });
  const base = env.WAITWHILE_API || "https://api.waitwhile.com";
  const res = await fetch(`${base}/v2/public/visits/${STORE.slug}/availability?${q}`, {
    headers: { Accept: "application/json", "User-Agent": "booking-desk appointment checker" }, // says what it is
    signal: AbortSignal.timeout(10000), redirect: "manual",
  });
  if (!res.ok) {
    const after = Number(res.headers.get("Retry-After"));
    throw new Refused(res.status, after > 0 ? after * 1000 : 0);
  }
  const rows = await res.json();
  if (!Array.isArray(rows)) throw new Error("Waitwhile's answer was not the usual list");
  return rows.filter((r) => r.numAvailableSpots > 0 && r.isWithinHours !== false && typeof r.date === "string")
    .map((r) => ({ date: r.date.slice(0, 10), time: r.date.slice(11, 16) }));
}

const siteLink = (settings, path = "") => (settings.site ? `${settings.site}/#/${path}` : "Open the booking desk.");

async function pause(env, settings, why) {
  await saveSettings(env.DB, { checker_on: "0", paused_why: why, fails: null, wait_until: null });
  await sendMail(env, "The slot checker paused itself",
    `${why}\n\nNo more checks will happen until someone turns it back on. If Waitwhile blocked it, sort it out with them first.\n\n${siteLink(settings)}`)
    .catch((e) => saveSettings(env.DB, { email_error: e.message }));
}

async function onFailure(env, settings, err, now) {
  const fails = Number(settings.fails || 0) + 1;
  if (err.status === 401 || err.status === 403) return pause(env, settings, `Waitwhile refused the check (${err.status}).`);
  if (err.status === 429 && fails >= 3) return pause(env, settings, "Waitwhile asked it to slow down 3 times in a row.");
  if (fails >= 6) return pause(env, settings, `6 checks in a row failed. The last problem: ${err.message}.`);
  const wait = err.status === 429 ? Math.max(err.waitMs, 5 * MIN * fails) : Math.max(err.waitMs || 0, MIN * 2 ** (fails - 1));
  await saveSettings(env.DB, { fails, wait_until: now.getTime() + wait, last_error: err.message });
}

/** One check. Returns a word that says what happened. */
export async function check(env, now = new Date()) {
  if (!agreed(env)) return "not agreed";
  const settings = await loadSettings(env.DB);
  if (settings.checker_on !== "1") return "off";
  if (!storeOpen(storeNow(now))) return "store closed";
  if (Number(settings.wait_until || 0) > now.getTime()) return "waiting";
  const requests = await loadRequests(env.DB);
  if (!requests.some((r) => r.status === "waiting")) return "nobody waiting";

  let slots;
  try { slots = await openSlots(env, now); } catch (err) { await onFailure(env, settings, err, now); return "failed"; }
  const t = now.getTime();
  await saveSettings(env.DB, { last_check: t, fails: null, wait_until: null, last_error: null });

  const { results: live } = await env.DB.prepare("SELECT * FROM openings WHERE closed_at IS NULL").all();
  const key = (s) => `${s.date} ${s.time}`;
  const open = new Set(slots.map(key)), known = new Set(live.map(key));
  const todo = [];
  for (const o of live) {
    todo.push(open.has(key(o)) ? env.DB.prepare("UPDATE openings SET seen_at = ? WHERE id = ?").bind(t, o.id)
      : env.DB.prepare("UPDATE openings SET closed_at = ? WHERE id = ?").bind(t, o.id));
  }
  for (const s of slots) {
    if (known.has(key(s)) || !match(requests, s).fits.length) continue;
    // A slot that flickers shows on the site again, but emails at most every 2 minutes.
    todo.push(env.DB.prepare(`INSERT OR IGNORE INTO openings (id, date, time, spotted_at, seen_at, emailed_at)
      VALUES (?1, ?2, ?3, ?4, ?4, (SELECT MAX(emailed_at) FROM openings WHERE date = ?2 AND time = ?3 AND emailed_at > ?4 - 120000))`)
      .bind(crypto.randomUUID(), s.date, s.time, t));
  }
  if (todo.length) await env.DB.batch(todo);

  const { results: unsent } = await env.DB.prepare(
    "SELECT * FROM openings WHERE closed_at IS NULL AND gone = 0 AND emailed_at IS NULL ORDER BY date DESC, time DESC LIMIT 10").all();
  const news = unsent.map((o) => ({ ...o, n: match(requests, o).fits.length })).filter((o) => o.n);
  if (!news.length) return "checked";
  const people = (n) => (n === 1 ? "1 person" : `${n} people`);
  try {
    // No customer names here: they stay on the site.
    await sendMail(env, news.length === 1 ? `OPEN NOW: ${niceSlot(news[0])}` : `OPEN NOW: ${news.length} times`,
      news.map((o) => `${niceSlot(o)}, fits ${people(o.n)}\n${siteLink(settings, `o/${o.id}`)}`).join("\n\n")
      + "\n\nSpots usually go within a minute.");
    await env.DB.batch(news.map((o) => env.DB.prepare("UPDATE openings SET emailed_at = ? WHERE id = ?").bind(t, o.id)));
    await saveSettings(env.DB, { email_error: null });
    return "alerted";
  } catch (e) {
    await saveSettings(env.DB, { email_error: e.message }); // tried again on the next check
    return "email failed";
  }
}
