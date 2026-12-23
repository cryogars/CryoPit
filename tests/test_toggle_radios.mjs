// Every pill group in the form follows one rule: tap to select, tap the same
// pill again to unselect. Pick-several groups are checkboxes, where that is
// native. Pick-one groups (§3 ground roughness, snow cover, tree canopy,
// standing water, evidence of melt) are radios, which natively cannot be
// unselected; they used to show a separate "Clear selection" button instead,
// and field crews tapping the pill again saw nothing happen.
//
// This drives the real page: pointer taps, keyboard Space and arrows, a
// selection restored from a saved pit, and checks that the unselected state
// reaches the pill styling, collect() and the saved draft.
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

// A real tap: pointerdown (and the compatibility mousedown) before the click.
function tap(el) {
  el.dispatchEvent(new w.MouseEvent("pointerdown", { bubbles: true }));
  el.dispatchEvent(new w.MouseEvent("mousedown", { bubbles: true }));
  el.focus();
  el.click();
}
function key(el, k) {
  el.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true }));
}
const radios = name => [...doc.querySelectorAll(`input[type="radio"][name="${name}"]`)];
const isOn = el => el.closest(".tog").classList.contains("on");

check(doc.querySelectorAll(".radio-clear").length === 0, "no separate Clear selection buttons");
check(doc.querySelectorAll("[data-toggle-radio]").length === 5, "five pick-one groups are enhanced, all in Ground");

// Every pick-one group: tap selects, tapping the same pill unselects.
const groups = { gr: "roughness", scc: "snow_cover", tc: "canopy", sw: "standing_water", melt: "melt" };
for (const name of Object.keys(groups)) {
  const [a, b] = radios(name);
  tap(a);
  const okSel = a.checked && isOn(a);
  tap(a);
  check(okSel && !a.checked && !isOn(a) && radios(name).every(r => !r.checked),
    `${name}: tap selects, tapping the same pill again unselects`);
  tap(a); tap(b);
  check(b.checked && !a.checked && isOn(b) && !isOn(a),
    `${name}: tapping a different pill switches the choice`);
  tap(b);
  check(radios(name).every(r => !r.checked), `${name}: back to unanswered`);
}

// The unselected state reaches collect() and the saved draft.
const [r1, r2, r3] = radios("gr");
tap(r2);
check(w.collect().ground.roughness === r2.value, "a selection reaches collect()");
tap(r2);
check(w.collect().ground.roughness === "", "an unselected group reaches collect() as unanswered");
doc.getElementById("site").value = "Ridge"; w.tick();   // a blank form saves no draft
await wait(700);
const saved = JSON.parse(w.localStorage.getItem("cp-draft") || "null");
check(saved && saved.ground.roughness === "", "the saved draft records the group as unanswered");

// Keyboard: Space on the selected radio unselects; arrows move the choice.
tap(r1);
key(r1, " "); r1.click();
check(!r1.checked && radios("gr").every(r => !r.checked), "Space on the selected pill unselects it");
tap(r1);
key(r1, "ArrowRight"); r2.focus(); r2.click();
check(r2.checked && !r1.checked, "an arrow key moves the choice instead of clearing it");

// A choice restored from a saved pit (set by code, no tap) still unselects on
// the first tap, rather than needing two.
w.eval("setRadio")("tc", radios("tc")[2].value);
w.eval("refreshTogs")();
tap(radios("tc")[2]);
check(radios("tc").every(r => !r.checked), "a restored choice unselects on the first tap");

// A tap that never completes (focus leaves the group) cannot leave a stale
// note that would make a later click by code unselect.
tap(r3);
r3.dispatchEvent(new w.MouseEvent("pointerdown", { bubbles: true }));
doc.getElementById("vh").focus();
r3.click();
check(r3.checked, "a stale tap does not unselect on a later click by code");

// Pick-several groups are native checkboxes: tap again unticks.
for (const sel of ['input[name="pr"]', 'input[name="gc"]', "#vg"]) {
  const box = doc.querySelector(sel);
  box.click();
  const on = box.checked && isOn(box);
  box.click();
  check(on && !box.checked && !isOn(box), `${sel}: tap again unticks a pick-several pill`);
}

// The pill's mark says which kind each group is (a circle on a radio, a
// square on a checkbox: CSS keyed on the input type), so no group needs a
// "Choose one." or "Select all that apply." note.
const cardFor = label => [...doc.querySelectorAll("#s3 .ri")].find(c => c.querySelector(".rl")?.textContent.trim() === label);
const kinds = card => new Set([...card.querySelectorAll(".tog > input")].map(i => i.type));
for (const label of ["Ground roughness", "Snow cover condition", "Tree canopy", "Standing water",
  "Evidence of melt resulting in SWE loss?"]) {
  const card = cardFor(label);
  check(card && [...kinds(card)].join() === "radio" && !card.querySelector(".hint"),
        `${label}: every pill is a radio (circle), and no note`);
}
for (const label of ["Ground condition", "Vegetation"]) {
  const card = cardFor(label);
  check(card && [...kinds(card)].join() === "checkbox" && !card.querySelector(".hint"),
        `${label}: every pill is a checkbox (square), and no note`);
}
check(radios("sw").map(r => r.value).join("/") === "Yes/No", "Standing water is Yes or No");

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(700);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
