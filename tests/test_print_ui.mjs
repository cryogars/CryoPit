// Printing: the sheet built for paper from what the form holds, and Home's
// list, in the real assembled page under jsdom.
// Run:  node tests/test_print_ui.mjs  (needs `npm ci --prefix tests`)
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { pass++; console.log("PASS " + label); }
  else { fail++; console.log("FAIL " + label); }
}
const settle = (ms = 40) => new Promise(r => setTimeout(r, ms));
const html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24 }).toString();

const COMMENT = "Thin crust, breaks cleanly under the ski and again a hand's width lower";
const PIT = {
  meta: { pit_id: "UPPER20260224", location: "Grand Mesa, CO", site: "Upper <img src=x> Bench", date: "2026-02-24", total_depth: 40,
          slope_angle: 2, recorded_by: "Z. Ng", surveyors: "Z. Ng; C. Diaz", comments: "First line.\nSecond line.", campaign: "WY2026", lwc_instrument: "SLF SnowPro-40", lwc_device_sn: "0142" },
  weather: { sky: ["Few (<1/4)"], wind: ["Calm (0 mph)"] }, ground: { condition: ["Frozen"], veg_height: 12 },
  temperature: [{ height: 40, temp: -9.6 }, { height: 0, temp: -0.1 }],
  density: [{ top: 40, bottom: 20, a: 100, b: 110, c: null }, { top: 20, bottom: 0, a: 200, b: 206, c: null }],
  lwc: [{ top: 40, bottom: 20, a: 1.2, b: null }], ssa: [],
  stratigraphy: [{ top: 40, bottom: 20, gtype: "RG", hardness: "1F", wetness: "D", comments: COMMENT },
                 { top: 20, bottom: 0, gtype: "DH", hardness: "4F", wetness: "D", comments: "" }],
  instruments: [{ name: "Digital LWC", used: "Y", sn: "0142" }, { name: "SMP", used: "Y", sn: "17" }, { name: "Lyte Probe", used: "N", sn: "" },
                { name: "Pit pictures", used: "Y", sn: "" }, { name: "Stratigraphy pictures", used: "Y", sn: "" }], ssa_calibration: {},
};
const calls = [];
const vc = new VirtualConsole(), errors = [];
vc.on("jsdomError", e => { if (!/Not implemented/.test(String(e))) errors.push(String(e.detail || e)); });
const dom = new JSDOM(html, { runScripts: "dangerously", pretendToBeVisual: true, url: "http://localhost:8502/", virtualConsole: vc,
  beforeParse(w) {
    w.fetch = async url => {
      const u = new URL(url, "http://localhost:8502"); calls.push(u.pathname);
      const json = body => ({ ok: true, status: 200, headers: { get: () => null }, json: async () => body });
      if (u.pathname === "/api/pits") return json({ pits: [{ site_id: "p1", pit_id: "UPPER20260224", site: "Upper Bench", location: "Grand Mesa, CO",
        date: "2026-02-24", campaign: "WY2026", surveyors: "Z. Ng", total_depth: 40, swe: 61 }], total: 3, has_more: false, offset: 0, limit: 50 });
      if (u.pathname === "/api/load/p1") return json({ ok: true, site_id: "p1", pit_id: "UPPER20260224", revision_id: "r1", pit: PIT });
      if (u.pathname.startsWith("/api/attachments/")) return json({ attachments: [
        { attachment_id: 1, category: "pitwall", filename: "a.jpg", storage_status: "stored" },
        { attachment_id: 2, category: "stratigraphy", filename: "b.jpg", storage_status: "stored", top_cm: 40, bottom_cm: 20 }],
        counts: { pitwall: 1, stratigraphy: 1 }, uploads: [] });
      if (u.pathname === "/api/profile") { await settle(60); return { ok: true, status: 200, headers: { get: () => null }, blob: async () => ({}) }; }
      return json({ ok: true, recovery: [], deleted: 0, missing_attachments: 0, pits: [] });
    };
    w.URL.createObjectURL = () => "blob:figure"; w.URL.revokeObjectURL = () => {};
    w.printed = []; w.print = () => w.printed.push(!!w.document.querySelector("#profile-wrap img"));
    Object.defineProperties(w.HTMLImageElement.prototype, { complete: { get: () => true }, naturalWidth: { get: () => 400 }, naturalHeight: { get: () => 300 } });
    w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
  } });
const { window } = dom, { document } = window, paper = () => document.getElementById("paper");
const text = el => (el?.textContent || "").replace(/\s+/g, " ").trim();
const fire = name => window.dispatchEvent(new window.Event(name));
const facts = () => Object.fromEntries([...paper().querySelectorAll("dl > div")].map(d => [text(d.children[0]), text(d.children[1])]));
const block = title => [...paper().querySelectorAll("section")].find(s => text(s.querySelector("h2")) === title);
const table = title => [...(block(title)?.querySelectorAll("tr") || [])].map(tr => [...tr.cells].map(text));
await settle(80);

// ---- Home -----------------------------------------------------------------
fire("beforeprint");
check(text(paper().querySelector("h1")) === "Pits" && text(block("WY2026")) === "WY2026Upper BenchGrand Mesa, CO · Z. Ng2026-02-2440 cm · 61 mm SWE",
      `Home prints its list, by campaign (${text(block("WY2026"))})`);
check(/the first 1 of 3/.test(text(paper().querySelector("header"))), "and says when it holds only part of the pits");
fire("afterprint");
check(!paper(), "the sheet is gone once it is printed");

// ---- a pit ----------------------------------------------------------------
document.querySelector("#lib-list .lib-row").click(); await settle(400);
fire("beforeprint");
check(text(paper().querySelector("h1")) === "Upper <img src=x> Bench" && !paper().querySelector("h1 img"), "a pit is headed by its site, as text");
check(text(paper().querySelector("header p")) === "UPPER20260224 · Grand Mesa, CO · 24 Feb 2026", `then its ID, place and date (${text(paper().querySelector("header p"))})`);
check(!paper().querySelector("input,select,textarea,button,.ic"), "nothing to press or to fill in is printed");
let f = facts();
check(f["Sky condition"] === "Few <¼" && f.Wind === "Calm" && !/Overcast|Extreme/.test(text(paper())), `of a set of choices, only what was chosen (${JSON.stringify(f).slice(0, 90)})`);
check(f["Total depth"] === "40 cm" && f.Slope === "2°" && f["Veg. height"] === "12 cm" && !("Pit open" in f), "a number carries its unit, and an empty field is left out");
check(!block("SSA") && !block("Interval board SWE"), "a section with nothing in it is left out");
check(paper().querySelector(".p-notes span").textContent === "First line.\nSecond line.", "notes are whole, with their lines");
let rows = table("Density");
check(JSON.stringify(rows) === JSON.stringify([["Top (cm)", "Bottom (cm)", "Profile A (kg/m³)", "Profile B (kg/m³)", "Avg (kg/m³)"], ["40", "20", "100", "110", "105"], ["20", "0", "200", "206", "203"]]),
      `a table has the rows and columns that hold something, and the averages (${JSON.stringify(rows)})`);
rows = table("Stratigraphy");
check(rows.length === 3 && rows[1].at(-1) === COMMENT && !rows[0].includes("Photos"), "a comment is whole, however long");
rows = table("LWC / permittivity");
check(/^1\.2\d* ?\d+\.\d %$/.test(rows[1][2]), `permittivity comes with its LWC (${rows[1][2]})`);
f = facts();
check(f.Used === "Digital LWC (0142), SMP (17)" && f["Not used"] === "Lyte Probe" && f.Done === "Stratigraphy pictures, Pit pictures",
      `the checklist says what was used and what was not (${f.Used} / ${f["Not used"]} / ${f.Done})`);
check(/Pit wall · 1/.test(text(block("Photos"))) && /40–20 cm · 1/.test(text(block("Photos"))), `photos are counted by kind and layer (${text(block("Photos"))})`);
check(block("Photos").querySelectorAll("img").length === 2, "and shown");
check(!paper().querySelector("figure"), "a figure not drawn yet is not printed");
fire("beforeprint");
check(document.querySelectorAll("#paper").length === 1, "a second print does not leave two sheets");
fire("afterprint");

// ---- the figure -----------------------------------------------------------
const press = (o = {}) => { const e = new window.KeyboardEvent("keydown", { key: "p", metaKey: true, bubbles: true, cancelable: true, ...o }); document.dispatchEvent(e); return e.defaultPrevented; };
check(press() === true && window.printed.length === 0, "⌘P waits for the figure");
await settle(600);
check(JSON.stringify(window.printed) === "[true]" && calls.filter(c => c === "/api/profile").length === 1, `then prints once, with it (${JSON.stringify(window.printed)})`);
check(!document.querySelector('[data-tid="print"]'), "and its message is gone");
fire("beforeprint");
check(paper().querySelector("figure img")?.src === "blob:figure", "the figure is on the sheet");
fire("afterprint");
check(press({ altKey: true }) === false && press({ metaKey: false }) === false, "other keys are left alone");
check(press({ metaKey: false, ctrlKey: true }) === false, "with nothing to wait for, the browser prints by itself");

const slope = document.getElementById("slope"); slope.value = "3"; slope.dispatchEvent(new window.Event("input", { bubbles: true })); await settle(400);
fire("beforeprint");
check(/changes not archived$/.test(text(paper().querySelector("header p"))) && facts().Slope === "3°", "an edit is printed, and the sheet says it is not archived");
check(!paper().querySelector("figure"), "a figure the numbers have left behind is not");
fire("afterprint");

// ---- nothing recorded is left out -------------------------------------------
// Every box of the form gets a value of its own, and each must be on the sheet.
const put = (el, v) => { el.value = v; for (const t of ["input", "change"]) el.dispatchEvent(new window.Event(t, { bubbles: true })); };
const boxes = sel => [...document.querySelectorAll(`#main ${sel}`)].filter(el => !/checkbox|radio|file/.test(el.type) && !el.readOnly && !el.disabled
  && !["fig-title", "loc", "loc-c"].includes(el.id) && !el.closest(".fill-every"));
function fill() {
  let n = 11; const want = [];
  for (const el of boxes("input, #main textarea")) {
    const v = el.id === "date" ? "20260224" : el.id === "utmz" ? "12N" : el.type === "number" ? String(n) : el.maxLength === 4 ? "1" + String(n % 60).padStart(3, "0") : "word" + n;
    n++; put(el, v); want.push([el, () => el.value]);
  }
  for (const el of boxes("select")) { put(el, [...el.options].filter(o => o.value).at(-1).value); want.push([el, () => el.selectedOptions[0].textContent.trim(), () => el.value]); }
  for (const g of document.querySelectorAll("#main .toggles")) {
    const i = g.querySelector("input:not(:checked):not(:disabled)");
    if (i && i.id !== "fig-notitle") { i.click(); want.push([i, () => i.closest(".tog").textContent.trim()]); }
  }
  return want;
}
const left = want => { fire("beforeprint"); const all = text(paper()); fire("afterprint");
  return want.filter(([, ...reads]) => !reads.some(r => all.includes(r()))).map(([el, r]) => `${el.id || el.name || el.getAttribute("aria-label")}=${r()}`); };
for (const t of ["tb", "db", "lb", "sb", "ssab"]) document.getElementById(t).replaceChildren();
let want = fill(), gone = left(want);
check(want.length > 45 && !gone.length, `with every table empty, all ${want.length} boxes are on the sheet${gone.length ? ": not " + gone.join(", ") : ""}`);
for (const t of ["t", "d", "l", "s", "sa"]) { window.addRow(t, false); window.addRow(t, false); }
want = fill(); gone = left(want);
check(want.length > 95 && !gone.length, `and all ${want.length} with two rows in each${gone.length ? ": not " + gone.join(", ") : ""}`);

check(errors.length === 0, "no page errors" + (errors.length ? ": " + errors[0].slice(0, 300) : ""));
console.log(`\n${pass} passed, ${fail} failed`);
window.close();
process.exit(fail ? 1 : 0);
