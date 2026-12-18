// The LWC instrument is chosen once, in §6, and §9 follows it: the chosen row
// is Yes and locked, its serial is the one typed in §6, and clearing or
// changing the choice gives the row back the answer it had. A crew using
// another device leaves the choice empty and names it under Model.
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

function tap(el) {
  el.dispatchEvent(new w.MouseEvent("pointerdown", { bubbles: true }));
  el.dispatchEvent(new w.MouseEvent("mousedown", { bubbles: true }));
  el.focus();
  el.click();
}
function type(id, value) {
  const el = doc.getElementById(id);
  el.value = value;
  el.dispatchEvent(new w.Event("input", { bubbles: true }));
}
const pill = v => doc.querySelector(`input[name="lwc-inst"][value="${v}"]`);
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

check(doc.querySelectorAll('#s6 input[name="lwc-inst"]').length === 2
      && pill("Digital LWC") && pill("Lyte Probe"), "§6 offers Digital LWC and Lyte Probe");
check(pill("Digital LWC").closest("[data-toggle-radio]"), "as one choice that taps off again");
check(row("Digital LWC").state === "" && !row("Digital LWC").locked, "§9 rows start unanswered and open");

// choose Digital LWC, type the serial once
type("lwc-sn", "W-114");
tap(pill("Digital LWC"));
let d = row("Digital LWC");
check(d.state === "Y" && d.locked, "choosing Digital LWC marks its §9 row Yes and locks it");
check(/Chosen in §6/.test(d.note), `and says why on screen (${d.note})`);
check(d.sn.value === "W-114" && d.sn.disabled, "its §9 serial is §6's, not typed again");
type("lwc-sn", "W-115");
check(row("Digital LWC").sn.value === "W-115", "editing §6's serial updates §9");
let p = collected();
check(p.meta.lwc_instrument === "Digital LWC", "collect() carries the choice");
check(instIn(p, "Digital LWC").used === "Y" && instIn(p, "Digital LWC").sn === "W-115",
      "and §9's row with §6's serial");
check(doc.getElementById("none-inst").disabled, "'No instruments used' is closed while one is chosen");

// switch to the Lyte Probe: Digital LWC gets its earlier (unanswered) state back
tap(pill("Lyte Probe"));
d = row("Digital LWC"); const l = row("Lyte Probe");
check(d.state === "" && !d.locked && !d.note, "switching gives Digital LWC back its earlier answer, unlocked");
check(l.state === "Y" && l.locked && l.sn.value === "W-115", "and the Lyte Probe row follows instead");

// tap the chosen pill again: no instrument, nothing left marked Yes
tap(pill("Lyte Probe"));
check(collected().meta.lwc_instrument === "", "tapping the chosen pill again clears the choice");
check(row("Lyte Probe").state === "" && !row("Lyte Probe").locked, "and its §9 row is unanswered again");
check(!doc.getElementById("none-inst").disabled, "'No instruments used' opens again");

// an earlier N is restored, not turned into unanswered
w.eval(`setyn(${idx("Digital LWC")},'N')`);
tap(pill("Digital LWC"));
check(row("Digital LWC").state === "Y", "choosing overrides an earlier N while chosen");
tap(pill("Digital LWC"));
check(row("Digital LWC").state === "N", "and clearing the choice puts the N back");

// an earlier Yes stays Yes (it was the crew's own answer)
w.eval(`setyn(${idx("Lyte Probe")},'Y')`);
tap(pill("Lyte Probe")); tap(pill("Lyte Probe"));
check(row("Lyte Probe").state === "Y" && !row("Lyte Probe").locked && !row("Lyte Probe").sn.disabled,
      "a row already Yes before the choice stays Yes, unlocked, after it");

// the warning: readings with no instrument at all
w.eval(`setyn(${idx("Lyte Probe")},null);setyn(${idx("Digital LWC")},null)`);
type("lwc-dev", ""); type("lwc-sn", "");
const tr = w.addRow("l", false);
tr.querySelectorAll("input")[0].value = "100"; tr.querySelectorAll("input")[1].value = "80";
tr.querySelectorAll("input")[2].value = "1.3";
const warn = () => { w.eval("densityWarnings()"); return doc.getElementById("l-warn").textContent; };
check(/no LWC instrument is given/.test(warn()), "LWC readings with no instrument warn in §6");
type("lwc-dev", "Denoth meter");
check(!/no LWC instrument is given/.test(warn()), "naming another device under Model clears it");
type("lwc-dev", "");
tap(pill("Digital LWC"));
check(!/no LWC instrument is given/.test(warn()), "choosing an instrument clears it");

// a saved pit restores the choice and the lock; another pit does not inherit it
type("lwc-sn", "W-200");
const saved = collected();
w.eval(`populate(${JSON.stringify({ ...saved, meta: { ...saved.meta, lwc_instrument: "", lwc_device_sn: "" },
                                     instruments: [] })})`);
check(!pill("Digital LWC").checked && row("Digital LWC").state === "" && !row("Digital LWC").locked,
      "loading a pit without a choice leaves nothing locked from the last one");
w.eval(`populate(${JSON.stringify(saved)})`);
await wait(50);
d = row("Digital LWC");
check(pill("Digital LWC").checked && d.state === "Y" && d.locked && d.sn.value === "W-200",
      "loading a pit with a choice restores it, locked, with its serial");

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(700);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
