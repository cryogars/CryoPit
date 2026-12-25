// The form's pills. Every one is a checkbox, so Tab stops at each and tapping
// the same pill again takes it off. In a pick-one group (§3 ground roughness,
// snow cover, tree canopy, standing water, evidence of melt) choosing one
// takes the other off. Those were radio buttons, which are one Tab stop
// however many there are: Tab went past nine of Ground's choices.
//
// This drives the real page: taps, Return and arrows, a choice restored from a
// saved pit, and what reaches the pill's look, collect() and the saved draft.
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

const tap = el => { el.focus(); el.click(); };
const key = (el, k, more = {}) => {
  el.focus();
  const e = new w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...more });
  el.dispatchEvent(e);
  return e.defaultPrevented;
};
const pills = name => [...doc.querySelectorAll(`.tog > input[name="${name}"]`)];
const isOn = el => el.closest(".tog").classList.contains("on");
const picked = name => pills(name).filter(p => p.checked).map(p => p.value);

const all = [...doc.querySelectorAll(".tog > input")];
check(all.length > 40 && all.every(p => p.type === "checkbox" && p.getAttribute("tabindex") === "0"),
  `every pill is a Tab stop of its own (${all.length})`);
check(!doc.querySelector('input[type="radio"]'), "no radio buttons: Tab goes past all but one of a group");
check(doc.querySelectorAll("[data-pick-one]").length === 5 && doc.querySelectorAll("#s3 [data-pick-one]").length === 5,
  "five pick-one groups, all in Ground");

// Every pick-one group: tap selects, the same pill again unselects, another switches.
for (const name of ["gr", "scc", "tc", "sw", "melt"]) {
  const group = pills(name), [a, b] = group;
  tap(a);
  const chosen = a.checked && isOn(a);
  tap(a);
  check(chosen && !picked(name).length && !group.some(isOn), `${name}: tap selects, tapping it again unselects`);
  tap(a); tap(b);
  check(picked(name).join() === b.value && isOn(b) && !isOn(a), `${name}: tapping another switches the choice`);
  tap(b);
  check(!picked(name).length, `${name}: back to unanswered`);
}

// What reaches collect() and the saved draft.
const [r1, r2, r3] = pills("gr");
tap(r2);
check(w.collect().ground.roughness === r2.value, "a choice reaches collect()");
tap(r2);
check(w.collect().ground.roughness === "", "a group with none reaches collect() as unanswered");
doc.getElementById("site").value = "Ridge"; w.tick();   // a blank form saves no draft
await wait(700);
const saved = JSON.parse(w.localStorage.getItem("cp-draft") || "null");
check(saved && saved.ground.roughness === "", "the saved draft records the group as unanswered");

// Keys. Space is the browser's own; Return does the same.
check(key(r1, "Enter") && r1.checked && isOn(r1), "Return picks a pill");
key(r1, "Enter");
check(!picked("gr").length, "and Return on the chosen one takes it off");
tap(r1);
key(r1, "ArrowRight");
check(r2.checked && !r1.checked && doc.activeElement === r2, "→ moves the choice, and the focus with it");
key(r2, "ArrowUp"); key(r1, "ArrowLeft");
check(r3.checked && picked("gr").length === 1, "← goes round from the first to the last");
check(!key(r3, "ArrowRight", { metaKey: true }) && r3.checked, "⌘→ is left to the browser");
tap(r3);
const [frozen, moist] = pills("gc");
check(!key(frozen, "ArrowRight") && !moist.checked && doc.activeElement === frozen, "arrows do nothing in a pick-several group");

// A choice restored from a saved pit unselects on the first tap.
w.eval("setOne")("tc", pills("tc")[2].value);
w.eval("refreshTogs")();
check(picked("tc").length === 1 && isOn(pills("tc")[2]), "a saved choice is restored");
tap(pills("tc")[2]);
check(!picked("tc").length, "and unselects on the first tap");

// Pick-several groups: tap again unticks, and one leaves the others alone.
for (const sel of ['input[name="pr"]', 'input[name="gc"]', "#vg"]) {
  const box = doc.querySelector(sel);
  tap(box);
  const on = box.checked && isOn(box);
  tap(box);
  check(on && !box.checked && !isOn(box), `${sel}: tap again unticks a pick-several pill`);
}
tap(frozen); tap(moist);
check(picked("gc").length === 2, "ground condition keeps both");
tap(frozen); tap(moist);

// The mark says which kind a group is (a circle or a square, by data-pick-one),
// so no group needs a "Choose one." or "Select all that apply." note.
const cardFor = label => [...doc.querySelectorAll("#s3 .ri")].find(c => c.querySelector(".rl")?.textContent.trim() === label);
for (const [label, one] of [["Ground roughness", true], ["Snow cover condition", true], ["Tree canopy", true], ["Standing water", true],
  ["Evidence of melt resulting in SWE loss?", true], ["Ground condition", false], ["Vegetation", false]]) {
  const card = cardFor(label);
  check(card && !!card.querySelector("[data-pick-one]") === one && !card.querySelector(".hint"),
    `${label}: ${one ? "circles" : "squares"}, and no note`);
}
check(pills("sw").map(r => r.value).join("/") === "Yes/No", "Standing water is Yes or No");

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(700);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
