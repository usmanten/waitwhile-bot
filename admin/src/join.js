// The customer form: one private link per person. A link works once, for 7 days, until someone cancels it.
import page from "./ui/join.html";
import css from "./ui/style.css";
import common from "./ui/common.txt";
import script from "./ui/join.txt";
import { TIMES, readRequest } from "./rules.js";
import { logLine, saveSettings, setUp } from "./db.js";
import { sendMail } from "./smtp.js";
import { Problem, insertRequest, json, readJson, send } from "./web.js";

const DAY = 864e5, GONE = "This link doesn't work any more. It may have been used already, expired or been cancelled.";
const short = (v, max) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max) : "");

export async function makeLink(db, me, body) {
  const label = short(body.label, 60), sender = short(body.sender, 40);
  if (!label) throw new Problem("Add who the link is for.");
  if (!sender) throw new Problem("Add your name, so they know who is asking.");
  const id = crypto.randomUUID();
  const token = [...crypto.getRandomValues(new Uint8Array(20))].map((b) => b.toString(16).padStart(2, "0")).join("");
  await db.batch([
    db.prepare("DELETE FROM links WHERE expires_at < ?").bind(Date.now() - 14 * DAY),
    db.prepare("INSERT INTO links VALUES (?, ?, ?, ?, ?, ?)").bind(id, token, label, sender, me, Date.now() + 7 * DAY)]);
  return { id };
}
export async function cancelLink(db, id) {
  await db.prepare("DELETE FROM links WHERE id = ?").bind(id).run();
  return {};
}
export async function listLinks(db) {
  const { results } = await db.prepare("SELECT * FROM links ORDER BY expires_at DESC").all();
  return results.map((l) => ({ id: l.id, token: l.token, label: l.label, sender: l.sender, by: l.made_by, expiresAt: l.expires_at, expired: l.expires_at <= Date.now() }));
}

async function tellTeam(env, origin) {
  if (!env.GMAIL_ADDRESS || !env.GMAIL_APP_PASSWORD) return;
  try {
    await sendMail(env, "New request to approve", `Someone filled in their link. Check it and approve it here:\n${origin}/`);
  } catch (e) { await saveSettings(env.DB, { email_error: e.message }); }
}

export async function visitor(request, env, ctx, url) {
  if (request.method === "GET") {
    if (url.pathname === "/join") return send(page, "text/html");
    if (url.pathname === "/join/style.css") return send(css, "text/css");
    if (url.pathname === "/join/common.js") return send(common, "text/javascript");
    if (url.pathname === "/join/form.js") return send(script, "text/javascript");
  }
  const action = { "/join/open": "open", "/join/send": "send" }[url.pathname];
  if (!action || request.method !== "POST") return send("Not found", "text/plain", 404);
  const { success } = await env.JOIN_LIMIT.limit({ key: request.headers.get("CF-Connecting-IP") || "unknown" });
  if (!success) throw new Problem("Too many tries. Wait a minute and try again.", 429);
  const body = await readJson(request, url);
  if (typeof body.token !== "string" || !/^[0-9a-f]{40}$/.test(body.token)) throw new Problem(GONE, 410);
  await setUp(env.DB);
  const now = Date.now();
  const link = await env.DB.prepare("SELECT * FROM links WHERE token = ? AND expires_at > ?").bind(body.token, now).first();
  if (!link) throw new Problem(GONE, 410);
  if (action === "open") return json({ sender: link.sender, contact: env.GMAIL_ADDRESS || null, times: TIMES });

  const { error, value: v } = readRequest(body, true);
  if (error) throw new Problem(error);
  const id = crypto.randomUUID();
  const [saved] = await env.DB.batch([
    insertRequest(env.DB, v, { id, status: "review", addedBy: "the customer", now, token: body.token }),
    env.DB.prepare("DELETE FROM links WHERE token = ?").bind(body.token)]);
  if (!saved.meta.changes) throw new Problem(GONE, 410);
  await env.DB.batch([logLine(env.DB, id, `Filled in the link made for ${link.label}`, "the customer"),
    ...(v.lastAppt ? [env.DB.prepare("INSERT OR IGNORE INTO appts VALUES (?, ?)").bind(id, v.lastAppt)] : [])]);
  ctx.waitUntil(tellTeam(env, url.origin));
  return json({});
}
