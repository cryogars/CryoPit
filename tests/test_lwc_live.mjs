// §6 shows each permittivity's LWC as it is typed (static/js/22_lwc.js), and
// it must be the number the LWC file will hold. This holds the page's copy of
// the formulas, of the density it pairs with each reading and of Python's
// rounding to cryopit/lwc.py and export.py, digit for digit: first on a grid
// of readings, then on a pit typed into the real form and exported by Python.
import { JSDOM, VirtualConsole } from "jsdom";
import { execFileSync } from "child_process";
import fs from "node:fs";
import vm from "node:vm";

const ROOT = new URL("..", import.meta.url).pathname;
const python = (code, data) => JSON.parse(execFileSync("python3", ["-c", code],
  { cwd: ROOT, input: JSON.stringify(data), maxBuffer: 1 << 26 }).toString());

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}

// -- 1. the formulas and the rounding, on a grid ----------------------------
const ctx = vm.createContext({});
vm.runInContext(fs.readFileSync(ROOT + "cryopit/static/js/22_lwc.js", "utf8"), ctx);
const perms = [], dens = [1, 47.5, 100, 151.3, 182.5, 200, 225.2, 238, 263.7, 300,
                          349.9, 400, 450.5, 500, 612.2, 700, 800, 917];
for (let p = 1.001; p <= 12; p += 0.0937) perms.push(Number(p.toFixed(4)));
const formulas = { wise: "wiseLwc", snowpro: "snowproLwc", snowpro17: "snowpro17Lwc" };
const ours = Object.fromEntries(Object.entries(formulas).map(([k, f]) =>
  [k, perms.map(p => dens.map(d => ctx[f](p, d)))]));
const halves = [0.25, 0.75, 1.25, 2.5, 3.5, 92.5, 93.5, 225.25, 225.75, 0.35, 0.05,
                0.15, 2.675, 0.45, 1.45, 917, 0, 449.95, 182.5, 183.5, 1e-9];
const xs = [...halves, ...Object.values(ours).flat(2)];
const theirs = python(`
import sys, json; sys.path.insert(0, '.')
from cryopit.lwc import snowpro17_lwc, snowpro_lwc, wise_lwc
g = json.load(sys.stdin)
f = {'wise': wise_lwc, 'snowpro': snowpro_lwc, 'snowpro17': snowpro17_lwc}
out = {k: [[fn(p, d) for d in g['dens']] for p in g['perms']] for k, fn in f.items()}
out['round0'] = [round(x) for x in g['xs']]
out['round1'] = [round(x, 1) for x in g['xs']]
print(json.dumps(out))`, { perms, dens, xs });
for (const k of Object.keys(formulas)) {
  const off = ours[k].flat().filter((v, i) => v !== theirs[k].flat()[i]).length;
  check(off === 0, `${formulas[k]} gives lwc.py's numbers exactly (${perms.length * dens.length} readings, ${off} differ)`);
}
const off0 = xs.filter((x, i) => ctx.pyRound(x, 0) !== theirs.round0[i]);
const off1 = xs.filter((x, i) => ctx.pyRound(x, 1) !== theirs.round1[i]);
check(!off0.length && !off1.length,
      `pyRound rounds as Python's round(), exact halves included (${xs.length} numbers; differ: ${[...off0, ...off1].slice(0, 5)})`);

// -- 2. the real form, and what Python exports from it ----------------------
let html = execFileSync("python3", ["-c",
  "import sys; sys.path.insert(0,'.'); from cryopit.web import _render_form; sys.stdout.write(_render_form())"],
  { cwd: ROOT, maxBuffer: 1 << 24 }).toString().replace(/__[A-Z0-9_]+__/g, "null");
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push(e.message));
const dom = new JSDOM(html, {
  runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) {
    w.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ pits: [], attachments: [] }) });
  },
});
await new Promise(r => setTimeout(r, 700));
const w = dom.window, doc = w.document;
const typeIn = (input, value) => {
  input.value = value;
  input.dispatchEvent(new w.Event("input", { bubbles: true }));
};
const choose = value => {
  const sel = doc.getElementById("lwc-inst");
  sel.value = value;
  sel.dispatchEvent(new w.Event("change", { bubbles: true }));
};
const row = (t, values) => {
  const tr = w.addRow(t, false);
  tr.querySelectorAll("input:not([readonly])").forEach((input, k) => {
    if (values[k] !== undefined && values[k] !== "") typeIn(input, String(values[k]));
  });
  return tr;
};

// §5: an average on an exact half (225.25 → 225.2), a top half a centimetre
// from the reading's, two tops as near to one (40.4, 39.6: the lower one's),
// and two that round alike (10.5, 9.5: each reading takes its own)
for (const r of [[100, 90, 180, 185], [92.5, 85, 220, 230.5], [80, 70, 300], [10.5, 9.5, 200], [9.5, 0, 400],
                 [40.4, 39.6, 250], [39.6, 30, 260], [60, 50, 280], [70, 60, 400]]) row("d", r);
// §6: a missing B, a reading with no density, readings outside 1–12, and
// one beyond every sensor's 0–20 % (9.5 at 400 kg/m3)
const lwcRows = [[100, 90, 1.452, 1.6], [92, 85, 2.1, 2.6], [80, 70, 1.3, ""],
                 [40, 30, 1.9, 3.4], [20, 10, 1.5, 2.2], [60, 50, 0.95, 12.5],
                 [70, 60, 9.5, 2.0], [10.5, 9.5, 1.6, 1.7], [9.5, 0, 2.1, 2.3]];
const trs = lwcRows.map(r => row("l", r));
const shown = () => trs.map(tr => [...tr.querySelectorAll(".lwc-out")].map(o => o.textContent));

check(shown().flat().every(s => s === "") && !doc.querySelector("td.perm.has-lwc"),
      "with no sensor chosen, §6 shows no LWC and keeps no room for it");

const sensors = [...doc.getElementById("lwc-inst").options].map(o => o.value).filter(Boolean);
for (const sensor of sensors) {
  choose(sensor);
  const p = w.eval("collect()");
  const file = python(`
import sys, json, csv, io; sys.path.insert(0, '.')
from cryopit.export import export_from_payload
g = json.load(sys.stdin)
p = {'meta': {'pit_id': 'LIVE20260210', 'campaign': 'WY2026', 'date': '2026-02-10',
              'location': 'Test', 'site': 'Test', 'total_depth': 110,
              'density_resolution_method': 'interval_precedence', 'lwc_instrument': g['sensor']},
     'weather': {}, 'ground': {}, 'temperature': [], 'density': g['density'], 'lwc': g['lwc'],
     'stratigraphy': [], 'ssa': [], 'instruments': [], 'ssa_calibration': {}}
text = next(t for n, t in export_from_payload(p).items() if n.endswith('_LWC_v01_0.csv'))
lines = list(csv.reader(io.StringIO(text)))
start = next(i for i, r in enumerate(lines) if len(r) > 2)
print(json.dumps({r[0]: r[5:7] for r in lines[start + 1:] if r}))`,
    { sensor, density: p.density, lwc: p.lwc });
  const got = shown(), problems = [];
  lwcRows.forEach((r, i) => [0, 1].forEach(k => {
    const reading = r[2 + k], s = got[i][k], inFile = file[String(r[0])][k];
    if (reading === "" || reading <= 1 || reading > 12) {
      if (s !== "") problems.push(`${r[0]} cm ${"AB"[k]}: shows "${s}" for ${reading || "no reading"}`);
    } else if ((s === "—" || s === "> 20 %" ? "-9999" : s.replace(" %", "")) !== inFile) {
      problems.push(`${r[0]} cm ${"AB"[k]}: shows "${s}", the file has ${inFile}`);
    }
  }));
  const over = trs[6].querySelector("td.perm .lwc-out");
  check(over.textContent === "> 20 %" && over.classList.contains("over") &&
        /sensor's range/.test(over.parentElement.title) && file["70"][0] === "-9999",
        `${sensor}: a value beyond the sensor's 0–20 % shows "> 20 %", flagged, and the file has -9999 (${
          over.textContent}, ${file["70"][0]})`);
  check(!problems.length, `${sensor}: every value §6 shows is the LWC file's (${got.flat().filter(Boolean).join(", ")})${
        problems.length ? " — " + problems.join("; ") : ""}`);
}

choose("SLF SnowPro-40");
const noDensity = trs[4].querySelector("td.perm");
check(noDensity.querySelector(".lwc-out").textContent === "—" && /a density interval with the same top/.test(noDensity.title),
      "a reading with no §5 density at its top shows — and says why");
const before = shown()[0][0];
typeIn(doc.querySelectorAll("#db tr")[0].querySelectorAll("input")[2], "380");
check(shown()[0][0] !== before, `typing a §5 density changes the LWC beside it at once (${before} → ${shown()[0][0]})`);
doc.querySelectorAll("#db tr")[0].querySelector(".del").click();
check(shown()[0][0] === "—", "deleting that density interval leaves —");
check(trs[0].querySelector("td.perm").classList.contains("has-lwc"), "a cell with a value keeps room for it");

const saved = w.eval("collect()");
choose("");
check(shown().flat().every(s => s === ""), "clearing the sensor clears every value");
w.eval(`populate(${JSON.stringify(saved)})`);
await new Promise(r => setTimeout(r, 50));
const restored = [...doc.querySelectorAll("#lb .lwc-out")].map(o => o.textContent);
check(restored.some(s => / %$/.test(s)), `loading a pit shows its values (${restored.filter(Boolean).join(", ")})`);
w.eval("copyDensityIntervals()");
check(doc.querySelectorAll("#lb td.perm .lwc-out").length === 2 * doc.querySelectorAll("#lb tr").length,
      "rows from Copy intervals from density have the same cells");

check(errors.length === 0, `no page errors (${errors.join("; ") || "none"})`);
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
