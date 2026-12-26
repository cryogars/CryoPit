// The form's Campaign box follows the pit's Date (water year), never
// overwrites a campaign typed by hand, and is fixed when CRYOPIT_CAMPAIGN is
// set. Its water-year rule matches the server's campaign_for() exactly.
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

const ROOT = new URL("..", import.meta.url).pathname;
const PY = process.env.PYTHON || "python3";
const sleep = ms => new Promise(r => setTimeout(r, ms));
let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}
function render(env = {}) {
  const e = { ...process.env, CRYOPIT_ENABLE_EDIT: "0", ...env };
  if (!("CRYOPIT_CAMPAIGN" in env)) delete e.CRYOPIT_CAMPAIGN;
  return execSync(`${PY} -c "import sys; sys.path.insert(0,'.'); from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
    { cwd: ROOT, maxBuffer: 1 << 24, env: e }).toString();
}
async function open(html, draft) {
  const errors = [];
  const vc = new VirtualConsole(); vc.on("jsdomError", e => errors.push(e.message));
  const dom = new JSDOM(html, { runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) { if (draft !== undefined) w.localStorage.setItem("cp-draft", JSON.stringify(draft)); w.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ pits: [], attachments: [] }) }); } });
  await sleep(400);
  const w = dom.window, d = w.document;
  const fire = el => { el.dispatchEvent(new w.Event("input", { bubbles: true })); el.dispatchEvent(new w.Event("change", { bubbles: true })); };
  return {
    w, errors,
    setDate(v) { const el = d.getElementById("date"); el.value = v; fire(el); },
    type(v) { const el = d.getElementById("campaign"); el.value = v; fire(el); },
    get camp() { return d.getElementById("campaign").value; },
    async close() { await sleep(700); w.close(); },
  };
}
const now = new Date();
const todayWY = "WY" + (now.getMonth() + 1 >= 10 ? now.getFullYear() + 1 : now.getFullYear());

// ---- not configured: follows the date -------------------------------------
const html = render();
{
  const f = await open(html);
  check(f.camp === todayWY, `a new pit with no date shows today's water year (${f.camp})`);
  f.setDate("2026-02-10");
  check(f.camp === "WY2026", `a Feb 2026 date gives WY2026 (${f.camp})`);
  f.setDate("2026-10-01");
  check(f.camp === "WY2027", `1 October starts the next water year (${f.camp})`);
  f.setDate("2026-09-30");
  check(f.camp === "WY2026", `30 September is still the earlier one (${f.camp})`);
  f.type("SnowEx2026");
  f.setDate("2027-01-15");
  check(f.camp === "SnowEx2026", `a campaign typed by hand is never overwritten (${f.camp})`);
  f.type("");
  f.setDate("2027-01-16");
  check(f.camp === "WY2027", `clearing the box hands it back to the date (${f.camp})`);
  check(f.w.collect().meta.campaign === "WY2027", "the saved payload carries the shown campaign");
  check(f.errors.length === 0, `no script errors ${f.errors.join(" | ")}`);
  await f.close();
}
{ // it can be emptied: the water year came back with the last letter gone, so no other name could be written
  const f = await open(html), box = f.w.document.getElementById("campaign");
  const key = text => { box.value = text; box.dispatchEvent(new f.w.Event("input", { bubbles: true })); };
  f.setDate("2026-12-16");
  box.focus();
  for (const text of ["WY202", "WY", "W", ""]) key(text);
  await sleep(20);
  check(f.camp === "" && box.placeholder === "WY2027", `erased, it stays empty and shows the water year in gray (got "${f.camp}", "${box.placeholder}")`);
  key("N"); key("NiVAL2"); box.blur(); await sleep(20);
  check(f.camp === "NiVAL2", `another name can be typed then (${f.camp})`);
  box.focus(); key(""); f.w.tick();
  check(f.camp === "", "and erased again");
  box.blur(); await sleep(20);
  check(f.camp === "WY2027" && f.w.collect().meta.campaign === "WY2027", `left empty, it is the water year again (${f.camp})`);
  await f.close();
}
{ // loading a pit: a campaign matching its date keeps following it; any other is kept
  const f = await open(html);
  const base = { meta: { pit_id: "P", location: "Grand Mesa, CO", site: "GM1", date: "2025-03-01", campaign: "WY2025" } };
  f.w.populate(base);
  check(f.camp === "WY2025", `a loaded pit shows its own campaign (${f.camp})`);
  f.setDate("2025-11-01");
  check(f.camp === "WY2026", `...and, matching its date, follows a date correction (${f.camp})`);
  f.w.populate({ meta: { ...base.meta, campaign: "GrandMesa25" } });
  f.setDate("2025-11-02");
  check(f.camp === "GrandMesa25", `a loaded pit's own named campaign is kept (${f.camp})`);
  f.w.populate({ meta: { ...base.meta, campaign: "" } });
  check(f.camp === "WY2025", `a loaded pit with no campaign gets its date's water year (${f.camp})`);
  await f.close();
}
{ // the form's rule and the server's agree on every boundary
  const f = await open(html);
  const dates = ["2025-09-30", "2025-10-01", "2025-12-31", "2026-01-01", "2026-06-15", "2026-09-30", "2026-10-01", "2030-10-31"];
  const server = JSON.parse(execSync(`${PY} -c ${JSON.stringify(
    "import sys,json; sys.path.insert(0,'.'); from cryopit.config import campaign_for; print(json.dumps([campaign_for({'date': d}) for d in json.load(sys.stdin)]))")}`,
    { cwd: ROOT, input: JSON.stringify(dates), env: { ...process.env, CRYOPIT_CAMPAIGN: "" } }).toString());
  const form = dates.map(d => f.w.waterYearCampaign(d));
  check(JSON.stringify(form) === JSON.stringify(server), `form and server agree on ${dates.length} boundary dates (${form.join(", ")})`);
  await f.close();
}

{ // a blank draft from the previous water year is not announced as a restore
  const f = await open(html);
  const blank = JSON.parse(JSON.stringify(f.w.collect()));
  await f.close();
  blank.meta.campaign = "WY" + (Number(todayWY.slice(2)) - 1);   // saved before 1 October
  const g = await open(html, blank);
  const chip = g.w.document.getElementById("toasts")?.textContent || "";
  check(!/Draft restored/.test(chip) && g.camp === todayWY,
        `a blank draft from last water year is ignored and the box shows ${todayWY} (got ${g.camp}; toast "${chip.trim()}")`);
  await g.close();
  // a real draft with no date yet: restored, its auto campaign refreshed
  const k = await open(html, { ...blank, meta: { ...blank.meta, site: "GM9" } });
  check(k.w.document.getElementById("site").value === "GM9" && k.camp === todayWY,
        `a dateless draft is restored with this year's campaign (${k.camp})`);
  await k.close();
  // ...but a typed campaign in a draft IS user data
  const h = await open(html, { ...blank, meta: { ...blank.meta, campaign: "SnowEx2026" } });
  const chip2 = h.w.document.getElementById("toasts")?.textContent || "";
  check(h.camp === "SnowEx2026" && /Draft restored/.test(chip2),
        `a draft whose only content is a typed campaign is restored ("${chip2.trim()}", ${h.camp})`);
  await h.close();
}

// ---- configured: fixed ----------------------------------------------------
{
  const f = await open(render({ CRYOPIT_CAMPAIGN: "GrandMesa26" }));
  check(f.camp === "GrandMesa26", `with CRYOPIT_CAMPAIGN set, a new pit shows it (${f.camp})`);
  f.setDate("2026-10-05");
  check(f.camp === "GrandMesa26", `...and it does not follow the date (${f.camp})`);
  f.type("Other"); f.setDate("2026-10-06");
  check(f.camp === "Other", `a typed campaign is still kept (${f.camp})`);
  await f.close();
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
