// Small helpers shared by the team's site and the customer form.
const SAFE = {
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
  "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
  "X-Robots-Tag": "noindex",
};
export const send = (body, type, status = 200) => new Response(body, { status, headers: { ...SAFE, "Content-Type": `${type}; charset=utf-8` } });
export const json = (data, status = 200) => send(JSON.stringify(data), "application/json", status);
export class Problem extends Error { constructor(message, status = 400) { super(message); this.status = status; } }

/** Another website can't send this header or type, so it can't make changes in someone's name. */
export async function readJson(request, url) {
  if (request.headers.get("Origin") !== url.origin || !(request.headers.get("Content-Type") || "").startsWith("application/json")) {
    throw new Problem("Reload the page and try again.", 403);
  }
  const size = Number(request.headers.get("Content-Length"));
  const body = size > 0 && size <= 10000 ? await request.json().catch(() => null) : null;
  if (!body || typeof body !== "object") throw new Problem("Reload the page and try again.");
  return body;
}

export const requestValues = (v) => [v.first, v.last, v.phone, v.email, v.party, v.guests, v.notes, JSON.stringify(v.days), v.from, v.to, v.pick];
/** With a token, the request is saved only if that link still works. */
export function insertRequest(db, v, { id, status, addedBy, now, token }) {
  const values = [...requestValues(v), id, status, now, addedBy, now];
  return db.prepare(`INSERT INTO requests (first, last, phone, email, party, guests, notes, days, t_from, t_to, pick, id, status, agreed_at, added_by, created_at)
    SELECT ${values.map(() => "?").join(",")}${token ? " FROM links WHERE token = ? AND expires_at > ?" : ""}`).bind(...values, ...(token ? [token, now] : []));
}
