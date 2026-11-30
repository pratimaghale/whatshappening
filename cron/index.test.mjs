// Run with: node --test cron/index.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import worker, { pacificHour, dispatch, RUN_HOURS } from "./src/index.js";

const ENV = { REPO: "pratimaghale/whatshappening", WORKFLOW: "update.yml", REF: "main", GITHUB_TOKEN: "test-token" };
const CRONS = ["7 11 * * *", "7 12 * * *", "7 20 * * *", "7 21 * * *"];

// The UTC firing times on a winter (PST) and a summer (PDT) day.
const firings = (day) => CRONS.map((c) => new Date(`${day}T${c.split(" ")[1].padStart(2, "0")}:07:00Z`));

test("exactly one 4 AM and one 1 PM firing per day, summer and winter", () => {
  for (const day of ["2026-12-01", "2027-07-01"]) {
    const hours = firings(day).map(pacificHour).filter((h) => RUN_HOURS.includes(h));
    assert.deepEqual(hours, [4, 13], day);
  }
});

test("scheduled() dispatches only at run times", async () => {
  const calls = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => { calls.push({ url, init }); return new Response(null, { status: 204 }); };
  try {
    for (const t of firings("2026-12-01")) {
      await worker.scheduled({ scheduledTime: t.getTime() }, ENV, {});
    }
  } finally { globalThis.fetch = realFetch; }
  assert.equal(calls.length, 2);
  const { url, init } = calls[0];
  assert.equal(url, "https://api.github.com/repos/pratimaghale/whatshappening/actions/workflows/update.yml/dispatches");
  assert.equal(init.method, "POST");
  assert.equal(init.headers.Authorization, "Bearer test-token");
  assert.deepEqual(JSON.parse(init.body), { ref: "main", inputs: { force: "false" } });
});

test("a failed dispatch is reported, not swallowed", async () => {
  const fake = async () => new Response("Bad credentials", { status: 401 });
  await assert.rejects(dispatch(ENV, fake), /HTTP 401 Bad credentials/);
});

test("a missing token fails loudly at a run time", async () => {
  const fourAmPst = new Date("2026-12-01T12:07:00Z").getTime();
  await assert.rejects(worker.scheduled({ scheduledTime: fourAmPst }, { ...ENV, GITHUB_TOKEN: "" }, {}), /GITHUB_TOKEN/);
});
