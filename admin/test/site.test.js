// Runs the real site on this computer against a pretend Waitwhile and a pretend Gmail.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { unstable_dev } from "wrangler";

const here = dirname(fileURLToPath(import.meta.url));
const OPEN = "2027-01-04T17:00:00Z"; // a Monday, noon in New York
let slots = [], answer = 200, hits = 0, mails = [], mailWorks = true, dir;
const servers = [], workers = [];

const listen = (server) => new Promise((ok) => { servers.push(server); server.listen(0, "127.0.0.1", () => ok(server.address().port)); });
async function start(name, vars, identity) {
  const file = join(here, `.tmp-${name}.jsonc`);
  writeFileSync(file, JSON.stringify({
    name, main: "worker.js", compatibility_date: "2026-12-01", vars,
    d1_databases: [{ binding: "DB", database_name: name, database_id: name }],
    rules: [{ type: "Text", globs: ["**/*.html", "**/*.css", "**/*.txt"], fallthrough: true }],
    ...(identity ? { access: { dev: { aud: "test", identity } } } : {}),
  }));
  const w = await unstable_dev(join(here, "worker.js"), { config: file, persistTo: join(dir, name), logLevel: "error", experimental: { disableExperimentalWarning: true } });
  workers.push(w); rmSync(file);
  return w;
}
let site;
const base = () => `http://${site.address}:${site.port}`;
const api = async (method, path, body, headers = {}) => {
  const res = await fetch(`${base()}/api/${path}`, method === "GET" ? {} : { method, headers: { "Content-Type": "application/json", Origin: base(), ...headers }, body: JSON.stringify(body || {}) });
  return { status: res.status, ...(await res.json()) };
};
const check = async (at = OPEN, extra = "") => (await fetch(`${base()}/test/check?at=${at}${extra}`)).text();
const maya = { first: "Maya", last: "Torres", phone: "(212) 555-0142", email: "maya@example.com", party: 2, guests: "Leo Torres", notes: "",
  days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], from: "11:00", to: "18:30", pick: "latest", agreed: true };

before(async () => {
  dir = mkdtempSync("/tmp/booking-desk-");
  const ww = await listen(http.createServer((req, res) => {
    hits++;
    res.writeHead(answer, { "Content-Type": "application/json" });
    res.end(JSON.stringify(["2027-01-07T14:00", "2027-01-07T14:30", "2027-01-08T15:00"].map((date) => ({ date, isWithinHours: true, numAvailableSpots: slots.includes(date) ? 1 : 0 }))));
  }));
  const smtp = await listen(net.createServer((s) => {
    let data = null, buf = "";
    s.write("220 hi\r\n");
    s.on("error", () => {});
    s.on("data", (d) => {
      buf += d;
      let i;
      while ((i = buf.indexOf("\r\n")) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 2);
        if (data) { if (line === ".") { mails.push(data.join("\n")); data = null; s.write("250 ok\r\n"); } else data.push(line); }
        else if (line.startsWith("EHLO")) s.write("250-hi\r\n250 AUTH PLAIN\r\n");
        else if (line.startsWith("AUTH")) s.write(mailWorks ? "235 ok\r\n" : "535 no\r\n");
        else if (line === "DATA") { data = []; s.write("354 go\r\n"); }
        else if (line === "QUIT") s.end("221 bye\r\n"); else s.write("250 ok\r\n");
      }
    });
  }));
  site = await start("desk", { WAITWHILE_AGREED: "yes", WAITWHILE_API: `http://127.0.0.1:${ww}`, SMTP_HOST: "127.0.0.1", SMTP_PORT: String(smtp),
    GMAIL_ADDRESS: "desk@example.com", GMAIL_APP_PASSWORD: "abcd efgh", ALLOWED_EMAILS: "Usman@example.com, sam@example.com" }, { email: "usman@example.com" });
});
after(async () => { for (const w of workers) await w.stop(); for (const s of servers) s.close(); rmSync(dir, { recursive: true, force: true }); });

const subject = (m) => Buffer.from(m.match(/Subject: =\?UTF-8\?B\?(.*?)\?=/)[1], "base64").toString();
const text = (m) => Buffer.from(m.split("\n\n").slice(1).join(""), "base64").toString();
let id;

test("nobody gets in without a login, or with an email that isn't on the list", async () => {
  for (const [name, vars, who] of [["nologin", { ALLOWED_EMAILS: "usman@example.com" }, null], ["stranger", { ALLOWED_EMAILS: "usman@example.com" }, { email: "stranger@example.com" }], ["nolist", {}, { email: "usman@example.com" }]]) {
    const w = await start(name, vars, who);
    for (const path of ["/", "/client.js", "/api/state"]) assert.equal((await w.fetch(path)).status, 403, name + path);
  }
});

test("another website can't make changes", async () => {
  assert.equal((await api("POST", "requests", maya, { Origin: "https://evil.example" })).status, 403);
  assert.equal((await api("POST", "requests", maya, { "Content-Type": "text/plain" })).status, 403);
  assert.equal((await api("GET", "state")).requests.length, 0);
});

test("add and edit a request", async () => {
  assert.equal((await api("POST", "requests", { ...maya, agreed: false })).status, 400);
  ({ id } = await api("POST", "requests", maya));
  await api("PUT", `requests/${id}`, { ...maya, notes: "Rings", lastAppt: "2026-12-01" });
  const [r] = (await api("GET", "state")).requests;
  assert.deepEqual([r.phone, r.notes, r.lastAppt, r.addedBy, r.log.length], ["2125550142", "Rings", "2026-12-01", "you", 2]);
});

test("no checks unless agreed, on, open and someone is waiting", async () => {
  assert.equal(await check(), "off");
  await api("POST", "checker", { on: true });
  assert.equal(await check(OPEN, "&agreed=no"), "not agreed");
  assert.equal(await check("2027-01-05T03:00:00Z"), "store closed");
  await api("POST", `requests/${id}/status`, { status: "paused" });
  assert.equal(await check(), "nobody waiting");
  await api("POST", `requests/${id}/status`, { status: "waiting" });
  assert.equal(hits, 0);
});

test("an opening is emailed once, without customer names, and shows on the site", async () => {
  slots = ["2027-01-07T14:00"];
  assert.equal(await check(), "alerted");
  assert.equal(await check("2027-01-04T17:00:30Z"), "checked");
  assert.equal(mails.length, 1);
  assert.equal(subject(mails[0]), "OPEN NOW: Thu, Jan 7 at 2:00 PM");
  assert.match(text(mails[0]), /fits 1 person\nhttp:\/\/[^\s]+\/#\/o\//);
  assert.doesNotMatch(text(mails[0]) + mails[0], /Maya|Torres|555/);
  const [o] = (await api("GET", "state")).openings;
  assert.equal(o.fits[0].id, id);
  assert.equal((await api("POST", `openings/${o.id}/claim`, { requestId: id })).status, 200);
  assert.equal((await api("GET", "state")).openings[0].claim.mine, true);
});

test("an email that fails is tried again", async () => {
  slots = ["2027-01-07T14:00", "2027-01-08T15:00"]; mailWorks = false;
  assert.equal(await check("2027-01-04T17:01:00Z"), "email failed");
  assert.match((await api("GET", "state")).checker.emailError, /535/);
  mailWorks = true;
  assert.equal(await check("2027-01-04T17:01:30Z"), "alerted");
  assert.equal(subject(mails.at(-1)), "OPEN NOW: Fri, Jan 8 at 3:00 PM");
});

test("booking someone takes them off the waiting list, and only once", async () => {
  const o = (await api("GET", "state")).openings.find((x) => x.date === "2027-01-07");
  assert.equal((await api("POST", `openings/${o.id}/booked`, { requestId: id })).status, 200);
  assert.equal((await api("POST", `openings/${o.id}/booked`, { requestId: id })).status, 409);
  const s = await api("GET", "state");
  assert.deepEqual([s.requests[0].status, s.requests[0].slotText, s.requests[0].nextAllowed, s.openings.length], ["booked", "Thu, Jan 7 at 2:00 PM", "2027-01-21", 0]);
});

test("the limit follows the person to a new request", async () => {
  const again = await api("POST", "requests", { ...maya, email: "other@example.com" });
  assert.equal((await api("GET", "state")).requests.find((r) => r.id === again.id).nextAllowed, "2027-01-21");
  await api("DELETE", `requests/${again.id}`);
});

test("a spot that closes and opens again is a new alert after 2 minutes", async () => {
  await api("POST", "requests", { ...maya, first: "Priya", last: "Shah", phone: "7185550156", email: "priya@example.com", party: 1 });
  slots = []; await check("2027-01-04T17:05:00Z");
  slots = ["2027-01-07T14:30"]; assert.equal(await check("2027-01-04T17:05:30Z"), "alerted");
  slots = []; await check("2027-01-04T17:06:00Z");
  slots = ["2027-01-07T14:30"]; assert.equal(await check("2027-01-04T17:06:30Z"), "checked");
  slots = []; await check("2027-01-04T17:07:00Z");
  slots = ["2027-01-07T14:30"]; assert.equal(await check("2027-01-04T17:09:00Z"), "alerted");
});

test("it backs off when Waitwhile has trouble, and pauses with an email when refused", async () => {
  answer = 500;
  assert.equal(await check("2027-01-04T17:20:00Z"), "failed");
  const n = hits;
  assert.equal(await check("2027-01-04T17:20:30Z"), "waiting");
  assert.equal(hits, n);
  answer = 200;
  assert.equal(await check("2027-01-04T17:21:01Z"), "checked");
  answer = 403;
  assert.equal(await check("2027-01-04T17:22:00Z"), "failed");
  assert.equal(subject(mails.at(-1)), "The slot checker paused itself");
  assert.equal(await check("2027-01-04T18:00:00Z"), "off");
  assert.match((await api("GET", "state")).checker.pausedWhy, /403/);
});

test("removing a request removes its details", async () => {
  await api("DELETE", `requests/${id}`);
  const s = await api("GET", "state");
  assert.ok(!JSON.stringify(s).includes("Maya"));
});
