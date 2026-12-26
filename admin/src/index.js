import page from "./ui/index.html";
import css from "./ui/style.css";
import script from "./ui/client.txt";
import { TIMES, bookingUrl, isDate, match, nextAllowed, preferred, readRequest, storeNow, storeOpen } from "./rules.js";
import { loadRequests, loadSettings, logLine, saveSettings, setUp } from "./db.js";
import { agreed, check, niceSlot } from "./checker.js";
import { sendMail } from "./smtp.js";

const SAFE = {
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
  "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
  "X-Robots-Tag": "noindex",
};
const send = (body, type, status = 200) => new Response(body, { status, headers: { ...SAFE, "Content-Type": `${type}; charset=utf-8` } });
const json = (data, status = 200) => send(JSON.stringify(data), "application/json", status);
class Problem extends Error { constructor(message, status = 400) { super(message); this.status = status; } }

/** Two locks: Cloudflare Access must have logged the person in, and their email must be on our list. */
async function whoIs(env, ctx) {
  if (!ctx.access) return null;
  const email = (await ctx.access.getIdentity())?.email?.trim().toLowerCase();
  const allowed = (env.ALLOWED_EMAILS || "").toLowerCase().split(",").map((e) => e.trim()).filter(Boolean);
  return email && allowed.includes(email) ? email : null;
}
const nameOf = (email) => email.split("@")[0];

async function state(env, me) {
  const [requests, settings, open, logs] = await Promise.all([
    loadRequests(env.DB), loadSettings(env.DB),
    env.DB.prepare("SELECT * FROM openings WHERE closed_at IS NULL AND gone = 0 AND seen_at > ? ORDER BY date DESC, time DESC")
      .bind(Date.now() - 3 * 60000).all(),
    env.DB.prepare("SELECT * FROM log ORDER BY at DESC, rowid DESC LIMIT 1000").all(),
  ]);
  const slots = open.results;
  const now = storeNow();
  return {
    me: nameOf(me), times: TIMES, now: Date.now(),
    checker: {
      agreed: agreed(env), on: settings.checker_on === "1", storeOpen: storeOpen(now),
      lastCheck: Number(settings.last_check) || null, waitUntil: Number(settings.wait_until) || null,
      pausedWhy: settings.paused_why || null, emailError: settings.email_error || null,
      emailReady: Boolean(env.GMAIL_ADDRESS && env.GMAIL_APP_PASSWORD),
    },
    requests: requests.map(({ ownAppts, addedBy, ...r }) => ({
      ...r, addedBy: addedBy === me ? "you" : nameOf(addedBy), slotText: r.slot && niceSlot(r.slot), nextAllowed: nextAllowed(r.appts),
      lastAppt: ownAppts[ownAppts.length - 1] || null, bookingUrl: bookingUrl(r),
      log: logs.results.filter((l) => l.request_id === r.id).map((l) => ({ what: l.what, who: l.who === me ? "you" : nameOf(l.who), at: l.at })),
    })),
    openings: slots.map((o) => {
      const { fits, held } = match(requests, o);
      return {
        id: o.id, date: o.date, time: o.time, text: niceSlot(o), spottedAt: o.spotted_at,
        fits: fits.map((r) => {
          const best = preferred(r, slots);
          return { id: r.id, rather: best && best.id !== o.id ? niceSlot(best) : null };
        }),
        held: held.map((r) => r.id),
        claim: o.claimed_by && o.claimed_at > Date.now() - 5 * 60000
          ? { mine: o.claimed_by === me, by: nameOf(o.claimed_by), forId: o.claimed_for } : null,
      };
    }).filter((o) => o.fits.length),
  };
}

const one = async (env, id) => {
  const r = (await loadRequests(env.DB)).find((x) => x.id === id);
  if (!r) throw new Problem("That request is gone. Someone may have removed it.", 404);
  return r;
};

async function book(env, me, r, slot) {
  const res = await env.DB.prepare("UPDATE requests SET status = 'booked', slot_date = ?, slot_time = ? WHERE id = ? AND status != 'booked'")
    .bind(slot.date, slot.time, r.id).run();
  if (!res.meta.changes) throw new Problem("Someone already marked this person as booked.", 409);
  await env.DB.batch([
    env.DB.prepare("INSERT OR IGNORE INTO appts VALUES (?, ?)").bind(r.id, slot.date),
    logLine(env.DB, r.id, `Booked for ${niceSlot(slot)}`, me),
  ]);
}

async function save(env, me, body, old) {
  const { error, value: v } = readRequest(body);
  if (error) throw new Problem(error);
  const id = old ? old.id : crypto.randomUUID();
  const now = Date.now();
  const fields = [v.first, v.last, v.phone, v.email, v.party, v.guests, v.notes, JSON.stringify(v.days), v.from, v.to, v.pick];
  const todo = [old
    ? env.DB.prepare(`UPDATE requests SET first=?, last=?, phone=?, email=?, party=?, guests=?, notes=?, days=?, t_from=?, t_to=?, pick=? WHERE id=?`).bind(...fields, id)
    : env.DB.prepare(`INSERT INTO requests (first, last, phone, email, party, guests, notes, days, t_from, t_to, pick, id, status, agreed_at, added_by, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'waiting',?,?,?)`).bind(...fields, id, now, me, now)];
  // The form shows only the latest appointment, so a change replaces that one.
  const last = old?.ownAppts[old.ownAppts.length - 1] || null;
  if (last !== v.lastAppt) {
    if (last) todo.push(env.DB.prepare("DELETE FROM appts WHERE request_id = ? AND date = ?").bind(id, last));
    if (v.lastAppt) todo.push(env.DB.prepare("INSERT OR IGNORE INTO appts VALUES (?, ?)").bind(id, v.lastAppt));
  }
  todo.push(logLine(env.DB, id, old ? "Request edited" : "Request added", me));
  await env.DB.batch(todo);
  return { id };
}

async function change(env, me, parts, method, body) {
  const [kind, id, action] = parts;
  if (kind === "requests" && !id && method === "POST") return save(env, me, body);
  if (kind === "requests" && id) {
    const r = await one(env, id);
    if (!action && method === "PUT") return save(env, me, body, r);
    if (!action && method === "DELETE") {
      await env.DB.batch(["DELETE FROM appts WHERE request_id = ?", "DELETE FROM log WHERE request_id = ?",
        "UPDATE openings SET claimed_by = NULL, claimed_for = NULL WHERE claimed_for = ?", "DELETE FROM requests WHERE id = ?"]
        .map((q) => env.DB.prepare(q).bind(id)));
      return {};
    }
    if (action === "status" && method === "POST") {
      const says = { waiting: r.status === "booked" ? "Waiting for another spot" : "Resumed", paused: "Paused" }[body.status];
      if (!says || (body.status === "paused" && r.status !== "waiting")) throw new Problem("That can't be changed right now.");
      await env.DB.batch([
        env.DB.prepare("UPDATE requests SET status = ?, slot_date = NULL, slot_time = NULL WHERE id = ?").bind(body.status, id),
        logLine(env.DB, id, says, me)]);
      return {};
    }
    if (action === "booked" && method === "POST") {
      if (!isDate(body.date) || !TIMES.includes(body.time)) throw new Problem("Pick the date and time of the booking.");
      await book(env, me, r, body);
      return {};
    }
  }
  if (kind === "openings" && id && method === "POST") {
    const o = await env.DB.prepare("SELECT * FROM openings WHERE id = ?").bind(id).first();
    if (!o) throw new Problem("That spot isn't listed any more.", 404);
    if (action === "gone") { await env.DB.prepare("UPDATE openings SET gone = 1 WHERE id = ?").bind(id).run(); return {}; }
    const r = await one(env, body.requestId);
    if (action === "claim") {
      await env.DB.prepare("UPDATE openings SET claimed_by = ?, claimed_for = ?, claimed_at = ? WHERE id = ?").bind(me, r.id, Date.now(), id).run();
      return {};
    }
    if (action === "booked") {
      await book(env, me, r, o);
      await env.DB.prepare("UPDATE openings SET claimed_by = NULL, claimed_for = NULL WHERE id = ?").bind(id).run();
      return { id: r.id };
    }
  }
  if (kind === "checker" && method === "POST") {
    if (body.on && !agreed(env)) throw new Problem("The checker stays off until Waitwhile agrees to it.", 409);
    await saveSettings(env.DB, { checker_on: body.on ? "1" : "0", paused_why: null, fails: null, wait_until: null });
    return {};
  }
  if (kind === "test-email" && method === "POST") {
    try { await sendMail(env, "Test from the booking desk", "Alert emails are working."); } catch (e) { throw new Problem(e.message, 502); }
    await saveSettings(env.DB, { email_error: null });
    return {};
  }
  throw new Problem("Not found", 404);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    try {
      const me = await whoIs(env, ctx);
      if (!me) return send("This site is private. Log in with an email that has access.", "text/plain", 403);
      if (request.method === "GET") {
        if (url.pathname === "/") return send(page, "text/html");
        if (url.pathname === "/style.css") return send(css, "text/css");
        if (url.pathname === "/client.js") return send(script, "text/javascript");
      }
      if (!url.pathname.startsWith("/api/")) return send("Not found", "text/plain", 404);
      await setUp(env.DB);
      if (request.method === "GET" && url.pathname === "/api/state") {
        const settings = await loadSettings(env.DB);
        if (settings.site !== url.origin) await saveSettings(env.DB, { site: url.origin }); // for links in emails
        return json(await state(env, me));
      }
      // Another website can't send this header or type here, so it can't make changes in our name.
      if (request.headers.get("Origin") !== url.origin || !(request.headers.get("Content-Type") || "").startsWith("application/json")) {
        throw new Problem("Reload the page and try again.", 403);
      }
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") throw new Problem("Reload the page and try again.");
      return json(await change(env, me, url.pathname.slice(5).split("/"), request.method, body));
    } catch (e) {
      if (e instanceof Problem) return json({ error: e.message }, e.status);
      console.error("Failed:", e.name); // no details: they could hold customer information
      return json({ error: "Something went wrong. Try again." }, 500);
    }
  },

  async scheduled(event, env) {
    if (!agreed(env)) return;
    await setUp(env.DB);
    await check(env);
    await scheduler.wait(30000);
    await check(env);
  },
};
