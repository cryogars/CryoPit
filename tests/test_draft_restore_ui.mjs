// Draft restore must survive a reload for EVERY form section.
//
// restoreDraft() used to restore only drafts carrying a Pit ID, Recorded by,
// temperature rows or stratigraphy rows. A draft holding only density, LWC,
// SSA, weather, ground, instruments or comments was skipped, and the startup
// autosave (scheduled by tick() before restoreDraft() runs) then overwrote it
// with the empty form ~500 ms later: the crew's numbers were simply gone.
//
// Each case below starts from the real blank form, changes ONE section, loads
// a fresh page with that draft in localStorage, and checks that the value is
// back on screen AND still in the saved draft after the autosave has fired.
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24,
    env: { ...process.env, CRYOPIT_ENABLE_EDIT: "0" } }).toString();
html = html.replace(/__[A-Z0-9_]+__/g, "null");

const AUTOSAVE_SETTLE_MS = 900;   // autosave debounce is 500 ms
let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}

async function openPage(draft, { page = html, safari = false, chrome = false } = {}) {
  const errors = [];
  const vc = new VirtualConsole();
  vc.on("jsdomError", e => errors.push(e.message));
  const dom = new JSDOM(page, {
    runScripts: "dangerously", url: "http://localhost:8502/",
    pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      if (draft !== undefined) w.localStorage.setItem("cp-draft", JSON.stringify(draft));
      if (safari) w.GestureEvent = class {};
      if (chrome) w.chrome = {};
      w.fetch = () => Promise.resolve({ ok: true,
        json: () => Promise.resolve({ pits: [], attachments: [] }) });
    },
  });
  await new Promise(r => setTimeout(r, AUTOSAVE_SETTLE_MS));
  const w = dom.window;
  return {
    w, doc: w.document, errors,
    saved: JSON.parse(w.localStorage.getItem("cp-draft") || "null"),
    toast: (w.document.getElementById("toasts") || {}).textContent || "",
    close: () => w.close(),
  };
}

const blankPage = await openPage();
const blank = JSON.parse(JSON.stringify(blankPage.w.collect()));
check(!blankPage.w.formDirty(), "a new form holds nothing to lose");
blankPage.close();

const cases = [
  { name: "density rows only",
    edit: d => { d.density = [{ top: 120, bottom: 110, a: 210, b: 215, c: null }]; },
    shown: doc => doc.querySelectorAll("#db tr").length === 1 &&
                   doc.querySelector("#db tr input").value === "120",
    kept: s => s.density.length === 1 && s.density[0].a === 210 },
  { name: "LWC rows only",
    edit: d => { d.lwc = [{ top: 50, bottom: 45, a: 1.8, b: null }]; },
    shown: doc => doc.querySelectorAll("#lb tr").length === 1,
    kept: s => s.lwc.length === 1 && s.lwc[0].a === 1.8 },
  { name: "SSA rows only",
    edit: d => { d.ssa = [{ height: 30, signal: 0.5, reflectance: 40, ssa: 20, grain_type: "", comments: "" }]; },
    shown: doc => doc.querySelectorAll("#ssab tr").length === 1,
    kept: s => s.ssa.length === 1 && s.ssa[0].ssa === 20 },
  { name: "weather selection only",
    edit: d => { d.weather.precip_rate = ["Light (1 cm/hr)"]; },
    shown: doc => doc.querySelector('input[name="pr"][value="Light (1 cm/hr)"]').checked,
    kept: s => s.weather.precip_rate.includes("Light (1 cm/hr)") },
  { name: "ground condition only",
    edit: d => { d.ground.condition = ["Frozen"]; },
    shown: doc => doc.querySelector('input[name="gc"][value="Frozen"]').checked,
    kept: s => s.ground.condition.includes("Frozen") },
  { name: "bulk SWE sample only",
    edit: d => { d.ground.swe_samples = [{ sample: "A", depth: 40, swe: 120, density: null }]; },
    shown: doc => doc.getElementById("ib-d-a").value === "40",
    kept: s => s.ground.swe_samples.some(r => r.sample === "A" && r.swe === 120) },
  { name: "comment only",
    edit: d => { d.meta.comment_misc = "probe hit an ice lens at 40 cm"; },
    shown: doc => doc.getElementById("cmt-misc").value === "probe hit an ice lens at 40 cm",
    kept: s => s.meta.comment_misc === "probe hit an ice lens at 40 cm" },
  { name: "density resolution method only",
    edit: d => { d.meta.density_resolution_method = "depth_grid_averaging"; },
    shown: doc => doc.getElementById("density-method").value === "depth_grid_averaging",
    kept: s => s.meta.density_resolution_method === "depth_grid_averaging" },
  { name: "instrument answer only",
    edit: d => { d.instruments[0].used = "N"; },
    shown: doc => doc.getElementById("yn0").classList.contains("on"),
    kept: s => s.instruments[0].used === "N" },
  { name: "SSA calibration notes only",
    edit: d => { d.ssa_calibration.notes = "spectralon wiped before use"; },
    shown: doc => doc.getElementById("ssa-notes").value === "spectralon wiped before use",
    kept: s => s.ssa_calibration.notes === "spectralon wiped before use" },
  { name: "Site only",
    edit: d => { d.meta.site = "Upper Ridge"; },
    shown: doc => doc.getElementById("site").value === "Upper Ridge",
    kept: s => s.meta.site === "Upper Ridge" },
  { name: "Date still being typed",
    edit: d => { d.meta.date = "202602"; },
    shown: doc => doc.getElementById("date").value === "202602" && doc.getElementById("date-hint").textContent === "YYYYMMDD",
    kept: s => s.meta.date === "202602" },
  { name: "UTM zone without its letter yet",
    edit: d => { d.meta.utm_zone_number = "13"; },
    shown: doc => doc.getElementById("utmz").value === "13",
    kept: s => s.meta.utm_zone_number === "13" },
  { name: "SSA lists with something that is no number",
    edit: d => { d.ssa_calibration.spectralon = ["99, abc"]; d.ssa_calibration.calib_values = ["x"]; },
    shown: doc => doc.getElementById("ssa-spec").value === "99, abc" && doc.getElementById("ssa-calv").value === "x",
    kept: s => s.ssa_calibration.spectralon[0] === "99, abc" && s.ssa_calibration.calib_values[0] === "x" },
  { name: "Date",
    edit: d => { d.meta.date = "2026-02-10"; },
    shown: doc => doc.getElementById("date").value === "20260210" && doc.getElementById("date-hint").textContent === "Tue 10 Feb 2026",
    kept: s => s.meta.date === "2026-02-10" },
  // Behaviour that already worked must keep working.
  { name: "Recorded by only (previously restored)",
    edit: d => { d.meta.recorded_by = "IA"; },
    shown: doc => doc.getElementById("recby").value === "IA",
    kept: s => s.meta.recorded_by === "IA" },
];

for (const c of cases) {
  const draft = JSON.parse(JSON.stringify(blank));
  c.edit(draft);
  const page = await openPage(draft);
  check(page.errors.length === 0, `${c.name}: page loads without script errors ${page.errors.join(" | ")}`);
  check(page.toast.includes("Draft restored"), `${c.name}: user is told the draft was restored`);
  check(c.shown(page.doc), `${c.name}: value is back on screen after reload`);
  check(page.saved && c.kept(page.saved), `${c.name}: value is still in the saved draft after autosave`);
  // formDirty() decides whether New pit asks first and whether Home offers
  // Continue; it once ignored everything but four fields.
  check(page.w.formDirty(), `${c.name}: the form counts as holding work`);
  page.close();
}

// A draft identical to the blank form (configured campaign, default density
// method and GPS unit included) is not user data and must not be announced.
{
  const page = await openPage(JSON.parse(JSON.stringify(blank)));
  check(!page.toast.includes("Draft restored"), "blank draft: no 'draft restored' message");
  check(!page.w.formDirty(), "blank draft: the form counts as empty");
  check(page.doc.querySelectorAll("#db tr, #lb tr, #ssab tr").length === 0 ||
        [...page.doc.querySelectorAll("#db tr input, #lb tr input, #ssab tr input")].every(i => i.value === ""),
        "blank draft: form stays blank");
  page.close();
}

// Blank values alone ('' / null / [] / false) do not count as user data.
{
  const draft = JSON.parse(JSON.stringify(blank));
  draft.meta.comment_misc = ""; draft.meta.figure_title = null; draft.density = [];
  const page = await openPage(draft);
  check(!page.toast.includes("Draft restored"), "empty-valued draft: no 'draft restored' message");
  page.close();
}

// Every field that is part of the saved form autosaves when edited on its
// own. Autosave used to rely on each field's inline oninput="tick()", and 21
// fields had none (all comment boxes, slope, elevation, GPS, campaign, SSA
// calibration, ...), so text typed there last was lost on a refresh.
{
  const page = await openPage();
  const { w, doc } = page;
  const fields = [...doc.querySelectorAll(".sec input, .sec select, .sec textarea")]
    .filter(el => el.id && !el.closest("tbody") && el.type !== "file" && el.type !== "hidden");
  const missed = [];
  let tested = 0;
  for (const el of fields) {
    w.localStorage.removeItem("cp-draft");
    const before = JSON.stringify(w.collect());
    if (el.type === "checkbox" || el.type === "radio") el.checked = !el.checked;
    else if (el.tagName === "SELECT") { if (el.options.length < 2) continue; el.selectedIndex = (el.selectedIndex + 1) % el.options.length; }
    else el.value = el.type === "number" ? "7" : el.id === "utmz" ? "11N" : el.id === "date" ? "20260105" : "x7";
    if (JSON.stringify(w.collect()) === before) continue;   // not part of the saved form
    tested++;
    el.dispatchEvent(new w.Event("input", { bubbles: true }));
    el.dispatchEvent(new w.Event("change", { bubbles: true }));
    await new Promise(r => setTimeout(r, 650));
    if (!w.localStorage.getItem("cp-draft")) missed.push(el.id);
  }
  check(tested >= 30, `autosave sweep exercised ${tested} saved-form fields`);
  check(missed.length === 0, `every saved-form field autosaves on its own (missed: ${missed.join(", ") || "none"})`);
  page.close();
}

// A draft that cannot be saved (storage full or blocked) must be announced,
// once, instead of being swallowed; and saving working again is announced too.
{
  const page = await openPage();
  const { w, doc } = page;
  const realSet = w.Storage.prototype.setItem;
  w.Storage.prototype.setItem = function () {
    throw new w.DOMException("The quota has been exceeded.", "QuotaExceededError");
  };
  const pitId = doc.getElementById("recby");
  const edit = async v => {
    pitId.value = v;
    pitId.dispatchEvent(new w.Event("input", { bubbles: true }));
    await new Promise(r => setTimeout(r, 650));
  };
  const toasts = () => [...doc.querySelectorAll("#toasts .toast")].map(t => t.textContent);
  await edit("FULL-1");
  const warned = toasts().filter(t => t.includes("can't save a draft"));
  check(warned.length === 1, "a draft that can't be saved is announced");
  check(doc.querySelector('#toasts [data-tid="draft-store"]')?.classList.contains("err"),
    "the announcement is an error toast");
  await edit("FULL-2");
  await edit("FULL-3");
  check(toasts().filter(t => t.includes("can't save a draft")).length === 1,
    "repeated failures do not stack more warnings");
  w.Storage.prototype.setItem = realSet;
  await edit("FULL-4");
  check(toasts().some(t => t.includes("works again")) && !toasts().some(t => t.includes("can't save a draft")),
    "saving working again replaces the warning");
  check(JSON.parse(w.localStorage.getItem("cp-draft") || "{}").meta?.recorded_by === "FULL-4",
    "the draft is saved again once storage allows it");
  page.close();
}

// The draft does not wait for a pause in the typing, nor for its half second when the
// tab is closed; what is discarded is not written again on the way out.
{
  const { w, doc, close } = await openPage(), box = doc.getElementById("comments");
  const kept = () => JSON.parse(w.localStorage.getItem("cp-draft") || "null")?.meta.comments;
  const type = t => { box.value += t; box.dispatchEvent(new w.Event("input", { bubbles: true })); };
  for (let i = 0; i < 7; i++) { type("on "); await new Promise(r => setTimeout(r, 120)); }
  check(kept()?.startsWith("on on on"), "typing on and on is kept too");
  type("the last word"); doc.dispatchEvent(new w.Event("visibilitychange"));
  check(kept()?.endsWith("the last word"), "the last word is kept when the page is closed at once");
  type(", in a tab behind"); w.dispatchEvent(new w.Event("pagehide"));
  check(kept()?.endsWith("in a tab behind"), "and in a tab behind another one, which is told less");
  type("!"); await w.clearForm(true); type("!");
  doc.dispatchEvent(new w.Event("visibilitychange")); w.dispatchEvent(new w.Event("pagehide"));
  check(kept() === undefined, "a pit that is discarded is not written again on the way out");
  close();
}

// What the boxes held when the page was left is put back by the browser: before the
// page's own script in Firefox, after it in Chrome, which only asking prevents.
{
  const at = html.indexOf("<script>", html.indexOf("<body"));
  const left = script => html.slice(0, at) + `<script>${script}</script>` + html.slice(at);
  const none = await openPage(undefined, { page: left(`
    for (const e of document.querySelectorAll("input,select,textarea"))
      if (e.options) e.selectedIndex = e.options.length - 1;
      else if (/checkbox|radio/.test(e.type)) e.checked = !e.checked;
      else if (e.type !== "file") e.value = e.type === "number" ? "7" : "another pit's";`) });
  check(JSON.stringify(none.w.collect()) === JSON.stringify(blank) && !none.w.formDirty() && !none.saved,
    "a new pit takes over nothing from the page that was left");
  none.w.addRow("t");
  await new Promise(r => setTimeout(r));
  const boxes = [...none.doc.querySelectorAll("input,select,textarea")];
  check(boxes.length > 100 && boxes.every(e => e.getAttribute("autocomplete") === "off"),
    "the browser is asked to remember no box, nor one of a new row");
  none.close();
  const typed = JSON.parse(JSON.stringify(blank));
  typed.meta.site = "Half typed"; typed.meta.comments = "Do not lose me";
  const half = await openPage(typed, { page: left(`
    document.getElementById("site").value = "Half typed"; document.getElementById("comments").value = "Do not lose me";`) });
  check(half.w.formDirty() && half.toast.includes("Draft restored") && half.doc.getElementById("comments").value === "Do not lose me",
    "a pit half typed is known as a draft");
  half.close();
  const safari = await openPage(undefined, { safari: true });
  check(!safari.doc.querySelector("#site[autocomplete],#comments[autocomplete]"),
    "Safari is not asked: it would empty the boxes on the way Back");
  safari.close();
  // Names typed for the last pit: Chrome suggests them in a box that it may remember.
  const used = async chrome => {
    const { w, doc, close } = await openPage(undefined, { chrome });
    doc.body.insertAdjacentHTML("beforeend", '<input id="own-list" autocomplete="off">');
    const now = id => doc.getElementById(id).getAttribute("autocomplete"), before = now("recby");
    for (const id of ["recby", "own-list"]) doc.getElementById(id).dispatchEvent(new w.Event("focusin", { bubbles: true }));
    const said = [before, now("recby"), now("surv"), now("own-list")].join();
    close();
    return said;
  };
  check(await used(true) === "off,on,off,off", "Chrome may suggest again in a box that is used, not over a list of our own");
  check(await used(false) === "off,off,off,off", "Firefox may not: it keeps the box as it is left");
}

console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
