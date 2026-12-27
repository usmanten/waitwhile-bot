const TABLES = [
  `CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, first TEXT NOT NULL, last TEXT NOT NULL,
    phone TEXT NOT NULL, email TEXT NOT NULL, party INTEGER NOT NULL, guests TEXT NOT NULL, notes TEXT NOT NULL,
    days TEXT NOT NULL, t_from TEXT NOT NULL, t_to TEXT NOT NULL, pick TEXT NOT NULL, status TEXT NOT NULL,
    slot_date TEXT, slot_time TEXT, agreed_at INTEGER NOT NULL, added_by TEXT NOT NULL, created_at INTEGER NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS appts (request_id TEXT NOT NULL, date TEXT NOT NULL, UNIQUE (request_id, date))`,
  `CREATE TABLE IF NOT EXISTS log (request_id TEXT NOT NULL, what TEXT NOT NULL, who TEXT NOT NULL, at INTEGER NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS openings (id TEXT PRIMARY KEY, date TEXT NOT NULL, time TEXT NOT NULL,
    spotted_at INTEGER NOT NULL, seen_at INTEGER NOT NULL, closed_at INTEGER, gone INTEGER NOT NULL DEFAULT 0,
    emailed_at INTEGER, claimed_by TEXT, claimed_for TEXT, claimed_at INTEGER)`,
  `CREATE UNIQUE INDEX IF NOT EXISTS one_live_opening ON openings (date, time) WHERE closed_at IS NULL`,
  `CREATE TABLE IF NOT EXISTS links (id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, label TEXT NOT NULL,
    sender TEXT NOT NULL, made_by TEXT NOT NULL, expires_at INTEGER NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)`,
];
let ready = null;
export function setUp(db) {
  ready ??= db.batch(TABLES.map((t) => db.prepare(t))).catch((e) => { ready = null; throw e; });
  return ready;
}

/** All requests, oldest first. Appointments are shared by requests for the same person,
 * except from requests nobody has approved yet: those could claim to be anyone. */
export async function loadRequests(db) {
  const [rows, appts] = (await db.batch([
    db.prepare("SELECT * FROM requests ORDER BY created_at, id"),
    db.prepare("SELECT request_id, date FROM appts ORDER BY date"),
  ])).map((r) => r.results);
  return rows.map((r) => {
    const same = new Set(rows.filter((x) => x.id === r.id
      || (x.status !== "review" && (x.phone === r.phone || x.email === r.email))).map((x) => x.id));
    return {
      id: r.id, first: r.first, last: r.last, phone: r.phone, email: r.email, party: r.party, guests: r.guests,
      notes: r.notes, days: JSON.parse(r.days), from: r.t_from, to: r.t_to, pick: r.pick, status: r.status,
      slot: r.slot_date ? { date: r.slot_date, time: r.slot_time } : null, agreedAt: r.agreed_at,
      addedBy: r.added_by, createdAt: r.created_at,
      appts: [...new Set(appts.filter((a) => same.has(a.request_id)).map((a) => a.date))],
      ownAppts: appts.filter((a) => a.request_id === r.id).map((a) => a.date),
    };
  });
}

export async function loadSettings(db) {
  const { results } = await db.prepare("SELECT key, value FROM settings").all();
  return Object.fromEntries(results.map((r) => [r.key, r.value]));
}
export const saveSettings = (db, values) => db.batch(Object.entries(values).map(([k, v]) => v === null
  ? db.prepare("DELETE FROM settings WHERE key = ?").bind(k)
  : db.prepare("INSERT INTO settings VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value").bind(k, String(v))));
export const logLine = (db, id, what, who) =>
  db.prepare("INSERT INTO log VALUES (?, ?, ?, ?)").bind(id, what, who, Date.now());
