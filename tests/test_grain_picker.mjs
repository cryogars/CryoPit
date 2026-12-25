// The grain-type dropdowns (§7 stratigraphy, §8 SSA) stay native <select>s:
// they hold the value, show the code, list the codes under their class names,
// and pick a code typed on the keyboard. A mouse press, or Space, Enter or an
// arrow key, opens the grain picker instead (78_grain_picker.js): every code
// with its symbol and name, and a search field. Touch keeps the system menu.
//
// This drives the real page: the dropdowns' groups, the page's symbols, the
// picker's search, choosing by keyboard and by mouse (and the choice reaching
// the saved pit), Escape and Tab leaving the value alone, closing, and the
// page scrolling or resizing while it is open.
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
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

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

const GRAINS = w.eval("GRAINS"), G = GRAINS.flatMap(([c, , subs]) => [c, ...subs.map(s => s[0])]);
const NAMES = Object.fromEntries(GRAINS.flatMap(([c, n, subs]) => [[c, n], ...subs]));

// A press as the browser sends it: pointerdown, then the compatibility
// mousedown. Returns whether the page kept the system menu from opening.
function press(el, pointerType = "mouse") {
  const pd = new w.MouseEvent("pointerdown", { bubbles: true, cancelable: true });
  Object.defineProperty(pd, "pointerType", { value: pointerType });
  el.dispatchEvent(pd);
  const md = new w.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 });
  el.dispatchEvent(md);
  return md.defaultPrevented;
}
function click(el) { press(el); el.click(); }
function key(el, k) {
  const e = new w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true });
  el.dispatchEvent(e);
  return e.defaultPrevented;
}
const picker = () => doc.querySelector(".gpick");
const search = () => doc.querySelector(".gpick-q");
const active = () => doc.querySelector(".gpick .is-active")?.dataset.v;
const shown = () => [...doc.querySelectorAll(".gpick .gpick-it")]
  .filter(r => !r.hidden && !r.closest(".gpick-grp[hidden]")).map(r => r.dataset.v);
function type(text) {
  search().value = text;
  search().dispatchEvent(new w.Event("input", { bubbles: true }));
}

// --- the page and its dropdowns ------------------------------------------------
check(G.length === 46 && new Set(G).size === 46, "46 grain codes, none twice");
check(same([...doc.querySelectorAll("symbol[id^='g-']")].map(s => s.id.slice(2)), G),
      "the page holds one symbol for each code, once");

const stratRow = w.addRow("s", false), ssaRow = w.addRow("sa", false);
const strat = stratRow.querySelector("select.gsel"), ssa = ssaRow.querySelector("select.gsel");
for (const [label, sel] of [["stratigraphy", strat], ["SSA", ssa]]) {
  check(sel && sel.value === "" && sel.options[0].value === "", `${label}: the grain type starts blank`);
  check(same([...sel.querySelectorAll("optgroup")].map(g => g.label), GRAINS.map(c => c[1])),
        `${label}: one group for each class, under the class's name`);
  check(same([...sel.options].slice(1).map(o => o.value), G), `${label}: every code once, in order`);
  check([...sel.options].every(o => o.textContent === o.value),
        `${label}: the dropdown shows codes only, so it stays narrow`);
}

// --- open by mouse; what the picker lists ----------------------------------------
let changes = 0, inputs = 0;
strat.addEventListener("change", () => changes++);
strat.addEventListener("input", () => inputs++);

check(press(strat) && picker(), "a mouse press opens the picker instead of the system menu");
check(doc.activeElement === search(), "the search field has the focus");
const rows = [...doc.querySelectorAll(".gpick .gpick-it")];
check(rows.length === 47 && rows[0].dataset.v === "", "the picker lists None, then all 46 codes");
check(rows.slice(1).every(r => r.querySelector("use").getAttribute("href") === "#g-" + r.dataset.v),
      "every row draws its own code's symbol");
check(rows.slice(1).every(r => r.querySelector(".gpick-name").textContent === NAMES[r.dataset.v]),
      "every row gives its code's name");
check(doc.querySelectorAll(".gpick-cls").length === 9, "each class's row is marked as a class");
check(doc.querySelector(".gpick [aria-selected='true']") === rows[0],
      "a blank grain type shows None as chosen");

// --- search ------------------------------------------------------------------------
type("hoar");
check(same(shown(), ["DH", "DHch", "DHxr", "SH", "SHsu", "SHcv", "SHxr"]),
      "“hoar” finds every kind of hoar, by name");
check(doc.querySelector(".gpick-lead .gpick-it")?.dataset.v === "DH",
      "the first class shown under the search has no rule above it");
type("fcx");
check(same(shown(), ["FCxr"]) && active() === "FCxr", "“fcx” finds FCxr, by code");
key(search(), "Enter");
check(!picker() && strat.value === "FCxr", "Enter chooses it and closes the picker");
check(changes === 1 && inputs === 1, "the dropdown fires input and change once, as the system menu does");
check(doc.activeElement === strat, "the focus goes back to the dropdown");
stratRow.querySelectorAll("input")[0].value = "100";
stratRow.querySelectorAll("input")[1].value = "90";
check(w.collect().stratigraphy.some(r => r.top === 100 && r.gtype === "FCxr"),
      "the choice reaches the saved pit");

// --- the keyboard ------------------------------------------------------------------
check(key(strat, "ArrowDown") && picker(), "an arrow key on the dropdown opens the picker");
check(active() === "FCxr" && doc.querySelector(".gpick [aria-selected='true']")?.dataset.v === "FCxr",
      "it opens on the current choice");
key(search(), "ArrowDown");
check(active() === "DH", "ArrowDown moves on to the next class's row");
key(search(), "Escape");
check(!picker() && strat.value === "FCxr" && changes === 1, "Escape closes it and changes nothing");
check(doc.activeElement === strat, "Escape gives the focus back to the dropdown");

check(key(strat, " ") && picker(), "Space opens it too");
key(search(), "Tab");
check(!picker() && doc.activeElement === strat,
      "Tab closes it from the dropdown, so the focus moves on from there");

key(strat, "Enter");
type("zzz");
check(shown().length === 0 && !doc.querySelector(".gpick-empty").hidden, "a search that finds nothing says so");
key(search(), "Enter");
check(strat.value === "FCxr" && changes === 1, "Enter with nothing found chooses nothing");

// --- the mouse -----------------------------------------------------------------------
type("");
click(doc.querySelector(".gpick-none"));
check(!picker() && strat.value === "" && changes === 2, "None clears the grain type");

press(strat);
press(strat);
check(!picker(), "a second press on its dropdown closes it");
press(strat);
press(doc.body);
check(!picker(), "a press anywhere else closes it");

check(!press(ssa, "touch") && !picker(), "a touch leaves the system menu to open");
press(ssa);
check(picker() && doc.querySelector(".gpick [aria-selected='true']") === doc.querySelector(".gpick-none"),
      "the SSA grain type opens the picker too");
click(doc.querySelector('.gpick [data-v="MFpc"]'));
check(!picker() && ssa.value === "MFpc", "a click on a row chooses it");

// --- the page moving under it ---------------------------------------------------------
press(strat);
w.dispatchEvent(new w.Event("resize"));
doc.dispatchEvent(new w.Event("scroll"));
check(picker(), "it stays open while the page scrolls or resizes and its dropdown is on screen");
stratRow.remove();
doc.dispatchEvent(new w.Event("scroll"));
check(!picker(), "it closes when its row is deleted");

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(200);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
