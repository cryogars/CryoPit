// The LWC sensor is chosen once, in §6, and §9 follows it: whichever sensor,
// the Digital LWC row is Yes and locked, its serial is the one typed in §6,
// and clearing the choice gives the row back the answer it had. The Lyte
// Probe, a hardness probe, is a §9 row like any other.
//
// Drives the real page (the assembled form in jsdom): taps on the §6 pills,
// typing in §6, the §9 rows, collect(), populate() and the §6 warning.
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24 }).toString();
html = html.replace(/__[A-Z0-9_]+__/g, "null");

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}
const wait = ms => new Promise(r => setTimeout(r, ms));

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push(e.message));
const dom = new JSDOM(html, {
  runScripts: "dangerously", url: "http://localhost:8502/",
  pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) {
    w.fetch = () => Promise.resolve({ ok: true,
      json: () => Promise.resolve({ pits: [], attachments: [] }) });
  },
});
await wait(700);
const w = dom.window, doc = w.document;

function type(id, value) {
  const el = doc.getElementById(id);
  el.value = value;
  el.dispatchEvent(new w.Event("input", { bubbles: true }));
}
const sel = () => doc.getElementById("lwc-inst");
function choose(value) {                 // as a person picks from the dropdown
  sel().value = value;
  sel().dispatchEvent(new w.Event("change", { bubbles: true }));
}
const idx = name => w.eval(`_rowIndex(${JSON.stringify(name)})`);
const row = name => {
  const i = idx(name), y = doc.getElementById("yy" + i), n = doc.getElementById("yn" + i);
  return { y, n, sn: doc.getElementById("sn" + i),
           state: y.classList.contains("on") ? "Y" : n.classList.contains("on") ? "N" : "",
           locked: y.disabled && n.disabled,
           note: y.closest("tr").querySelector(".lock-note")?.textContent || "" };
};
const collected = () => w.eval("collect()");
const instIn = (p, name) => p.instruments.find(r => r.name === name);

const sensors = JSON.parse(execSync(
  `python3 -c "import sys, json; sys.path.insert(0,'.'); ` +
  `from cryopit.repository import LWC_INSTRUMENTS; print(json.dumps(LWC_INSTRUMENTS))"`,
  { cwd: new URL("..", import.meta.url).pathname }).toString());
const offered = [...sel().options].map(o => o.value).filter(Boolean);
check(JSON.stringify(offered) === JSON.stringify(sensors) && sensors.length === 4,
      `§6 offers the server's four sensors (${offered.join(", ")})`);
check(!offered.includes("Lyte Probe") && !offered.includes("Digital LWC"), "and not the Lyte Probe or Digital LWC");
check(!doc.getElementById("lwc-dev"), "§6 has no Model box: the choice names the sensor");
const ssa = doc.getElementById("ssa-inst");
check(sel().tagName === "SELECT" && ssa.tagName === "SELECT", "as a dropdown, as §8's instrument is");
check(sel().value === "" && sel().options[0].value === "" && sel().options[0].text === ssa.options[0].text,
      `starting on the same blank first option ("${sel().options[0].text}")`);
check(row("Digital LWC").state === "" && !row("Digital LWC").locked, "§9 rows start unanswered and open");

// choose the SnowPro-40, type the serial once
type("lwc-sn", "0119");
choose("SLF SnowPro-40");
let d = row("Digital LWC");
check(d.state === "Y" && d.locked, "choosing a sensor marks §9's Digital LWC row Yes and locks it");
check(/SLF SnowPro-40 chosen in LWC/.test(d.note), `and says which on screen (${d.note})`);
check(d.sn.value === "0119" && d.sn.disabled, "its §9 serial is §6's, not typed again");
type("lwc-sn", "0120");
check(row("Digital LWC").sn.value === "0120", "editing §6's serial updates §9");
let p = collected();
check(p.meta.lwc_instrument === "SLF SnowPro-40" && !("lwc_device" in p.meta),
      "collect() carries the choice, and no model");
check(instIn(p, "Digital LWC").used === "Y" && instIn(p, "Digital LWC").sn === "0120",
      "and §9's Digital LWC row with §6's serial");
check(doc.getElementById("none-inst").disabled, "'No instruments used' is closed while one is chosen");
check(row("Lyte Probe").state === "" && !row("Lyte Probe").locked, "the Lyte Probe row is left alone");

// another sensor: the same row, still Yes and locked, now naming it
choose("A2 Photonic WISe");
d = row("Digital LWC");
check(d.state === "Y" && d.locked && /A2 Photonic WISe chosen in LWC/.test(d.note),
      "switching sensors keeps the row Yes and names the new one");
check(collected().meta.lwc_instrument === "A2 Photonic WISe", "collect() carries the new choice");

// clearing gives the row back its earlier (unanswered) state
choose("");
check(collected().meta.lwc_instrument === "", "the blank first option clears the choice");
d = row("Digital LWC");
check(d.state === "" && !d.locked && !d.note, "and the Digital LWC row is unanswered and open again");
check(!doc.getElementById("none-inst").disabled, "'No instruments used' opens again");

// an earlier N comes back; an earlier Y stays, open
w.eval(`setyn(${idx("Digital LWC")},'N')`);
choose("SLF SnowPro-17");
check(row("Digital LWC").state === "Y", "choosing overrides an earlier N while chosen");
choose("");
check(row("Digital LWC").state === "N", "and clearing the choice puts the N back");
w.eval(`setyn(${idx("Digital LWC")},'Y')`);
choose("SLF SnowPro-30"); choose("");
check(row("Digital LWC").state === "Y" && !row("Digital LWC").locked && !row("Digital LWC").sn.disabled,
      "a row already Yes before the choice stays Yes, unlocked, after it");

// the Lyte Probe is answered in §9 like any instrument
w.eval(`setyn(${idx("Lyte Probe")},'Y')`);
check(row("Lyte Probe").state === "Y" && !row("Lyte Probe").locked, "the Lyte Probe is answered in §9");
w.eval(`setyn(${idx("Lyte Probe")},null)`);

// the warning: readings with no sensor at all
w.eval(`setyn(${idx("Digital LWC")},null)`);
type("lwc-sn", "");
const tr = w.addRow("l", false);
tr.querySelectorAll("input")[0].value = "100"; tr.querySelectorAll("input")[1].value = "80";
tr.querySelectorAll("input")[2].value = "1.3";
const warn = () => { w.eval("densityWarnings()"); return doc.getElementById("l-warn").textContent; };
check(/no sensor is given/.test(warn()), "LWC readings with no sensor warn in §6");
w.eval(`setyn(${idx("Digital LWC")},'Y')`);
check(!/no sensor is given/.test(warn()), "marking Digital LWC in §9 (another sensor) clears it");
w.eval(`setyn(${idx("Digital LWC")},null)`);
choose("SLF SnowPro-40");
check(!/no sensor is given/.test(warn()), "choosing a sensor clears it");

// a saved pit restores the choice and the lock; another pit does not inherit it
type("lwc-sn", "0119");
const saved = collected();
w.eval(`populate(${JSON.stringify({ ...saved, meta: { ...saved.meta, lwc_instrument: "", lwc_device_sn: "" },
                                     instruments: [] })})`);
check(sel().value === "" && row("Digital LWC").state === "" && !row("Digital LWC").locked,
      "loading a pit without a choice leaves nothing locked from the last one");
w.eval(`populate(${JSON.stringify(saved)})`);
await wait(50);
d = row("Digital LWC");
check(sel().value === "SLF SnowPro-40" && d.state === "Y" && d.locked && d.sn.value === "0119",
      "loading a pit with a choice restores it, locked, with its serial");

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(700);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
