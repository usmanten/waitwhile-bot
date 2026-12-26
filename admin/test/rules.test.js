import test from "node:test";
import assert from "node:assert/strict";
import { bookingUrl, isDate, match, nextAllowed, overLimit, preferred, readRequest, storeNow, storeOpen, weekday } from "../src/rules.js";

const ALL = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const person = (o) => ({ id: "a", first: "Maya", last: "Torres", phone: "2125550142", email: "maya@example.com", party: 2, guests: "Leo Torres",
  notes: "", days: ALL, from: "11:00", to: "18:30", pick: "latest", status: "waiting", appts: [], ...o });
const thu = { date: "2027-01-07", time: "14:00" };

test("dates", () => {
  assert.equal(weekday("2027-01-07"), "Thu");
  assert.ok(isDate("2028-02-29"));
  assert.ok(!isDate("2027-02-29") && !isDate("7 Jan") && !isDate(null));
});

test("store time follows New York through the clock change", () => {
  assert.deepEqual(storeNow(new Date("2027-01-07T16:00:00Z")), { date: "2027-01-07", time: "11:00" });
  assert.deepEqual(storeNow(new Date("2027-07-08T15:00:00Z")), { date: "2027-07-08", time: "11:00" });
  assert.deepEqual(storeNow(new Date("2027-01-08T04:30:00Z")), { date: "2027-01-07", time: "23:30" });
  assert.ok(storeOpen({ date: "2027-01-07", time: "11:00" }) && !storeOpen({ date: "2027-01-07", time: "19:00" }));
  assert.ok(!storeOpen({ date: "2027-01-10", time: "11:30" }) && !storeOpen({ date: "2027-01-10", time: "18:00" }));
});

test("store limits: 1 in 2 weeks, 2 in 30 days, in both directions", () => {
  assert.ok(overLimit(["2026-12-26"], "2027-01-07"));
  assert.ok(!overLimit(["2026-12-24"], "2027-01-07"));
  assert.ok(overLimit(["2027-01-20"], "2027-01-07"));
  assert.ok(overLimit(["2026-12-10", "2026-12-24"], "2027-01-07"));
  assert.equal(nextAllowed(["2027-01-07"]), "2027-01-21");
  assert.equal(nextAllowed(["2026-12-24", "2027-01-07"]), "2027-01-23");
  assert.equal(nextAllowed([]), null);
});

test("matching keeps order, and leaves out the wrong day, time, status or limit", () => {
  const { fits, held } = match([person({ id: "1" }), person({ id: "2", days: ["Fri"] }), person({ id: "3", from: "14:30" }),
    person({ id: "4", status: "paused" }), person({ id: "5", appts: ["2026-12-26"] }), person({ id: "6", from: "14:00", to: "14:00" })], thu);
  assert.deepEqual(fits.map((r) => r.id), ["1", "6"]);
  assert.deepEqual(held.map((r) => r.id), ["5"]);
});

test("furthest or soonest", () => {
  const slots = [thu, { date: "2027-01-05", time: "12:00" }];
  assert.equal(preferred(person(), slots).date, "2027-01-07");
  assert.equal(preferred(person({ pick: "earliest" }), slots).date, "2027-01-05");
});

test("the booking link carries only this person's details", () => {
  const q = new URL(bookingUrl(person({ notes: "Rings & chains" }))).searchParams;
  assert.equal(q.get("firstname"), "Maya");
  assert.equal(q.get("phone"), "2125550142");
  assert.equal(q.get("trkVmEJbezpC2ktv61EB"), "Leo Torres");
  assert.equal(q.get("ckN7e73ESupNsDR3jRmM"), "Rings & chains");
  assert.equal(new URL(bookingUrl(person({ party: 1, guests: "" }))).searchParams.get("trkVmEJbezpC2ktv61EB"), "N/A");
});

test("form checks", () => {
  const ok = { ...person(), phone: "+1 (212) 555-0142", agreed: true };
  assert.equal(readRequest(ok).value.phone, "2125550142");
  for (const bad of [{ first: " " }, { phone: "555" }, { email: "x" }, { party: 5 }, { guests: "" }, { days: [] }, { from: "18:00", to: "12:00" }, { from: "14:10" }, { agreed: false }, { agreed: "yes" }, { lastAppt: "soon" }]) {
    assert.ok(readRequest({ ...ok, ...bad }).error, JSON.stringify(bad));
  }
});
