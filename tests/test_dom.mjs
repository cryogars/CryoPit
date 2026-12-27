// CryoPit DOM smoke test — loads the ACTUAL assembled page in jsdom,
// executes the inline scripts, and checks the behaviors that must work:
// instrument Y/N toggles, checklist, live rail, layer-density toggle,
// attachments UI. Run:  node tests/test_dom.mjs  (needs `npm ci --prefix tests`)
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";
import { readFileSync } from "fs";

// Build the page through _render_form() — the SAME function the / route uses —
// rather than re-implementing its substitutions here. The hand-rolled version
// silently went stale every time a new placeholder was added: it knew nothing
// about __LIM_JSON__, so the page under test carried a literal placeholder into
// the JS and every later assertion failed for an unrelated reason.
let html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24,
    // Home's pit list calls fetch() on load, which jsdom has no server for.
    // Turn reopening off through the SAME config switch a deployment would
    // use, rather than editing the rendered HTML. test_pit_list_ui.mjs runs
    // the list against a stub server.
    env: { ...process.env, CRYOPIT_ENABLE_EDIT: "0" } }).toString();

// Nothing may reach the browser unsubstituted. Record this as a real failure,
// but continue the suite so one token cannot hide hundreds of later checks.
// Replacing with `null` is syntactically safe both for bare JS values and for
// quoted/HTML/CSS contexts; the final failure still preserves the guard.
const unsubstituted = [...new Set(html.match(/__[A-Z0-9_]+__/g) || [])];
html = html.replace(/__[A-Z0-9_]+__/g, 'null');

// Queue removal is asynchronous now that the outbox is backed by IndexedDB, so
// the DOM updates a tick after the click rather than during it. Assertions that
// fire immediately after dispatching are testing the state BEFORE the handler
// has run.
const settle = () => new Promise(r => setTimeout(r, 30));

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message)));
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));

const dom = new JSDOM(html, {
  runScripts: "dangerously",
  url: "http://localhost:8502/",
  virtualConsole: vc,
  pretendToBeVisual: true,
});
const { window } = dom;
const { document } = window;
window.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ pits: [], attachments: [] }), blob: () => Promise.resolve(new window.Blob()) });
window.File.prototype.arrayBuffer = async () => new Uint8Array([0xff, 0xd8, 0xff, 0xd9]).buffer;   // jsdom reads no files: each is a small photo
// jsdom draws no dialogs: the page's question box is answered by reply(what it
// says), true for its button (the red one when it has both) and false for Cancel.
let reply = () => true, saidArchived = "";
window.HTMLDialogElement.prototype.showModal = function () {
  const el = id => document.getElementById(id);
  // "PIT is archived": kept open here, and what it said is kept
  if (/ is archived$/.test(el("ask-new-title").textContent)) {
    saidArchived = el("ask-new-title").textContent + "\n" + el("ask-new-text").textContent;
    this.returnValue = "cancel"; this.dispatchEvent(new window.Event("close")); return;
  }
  const yes = reply(el("ask-new-title").textContent + "\n" + el("ask-new-text").textContent);
  this.returnValue = !yes ? "cancel" : el("ask-new-discard").hidden ? "archive" : "discard";
  this.dispatchEvent(new window.Event("close"));
};
window.addEventListener("error", e => errors.push("window.onerror: " + e.message + " @ line " + e.lineno));

// let scripts finish (they run synchronously on parse; timers may follow)
await new Promise(r => setTimeout(r, 300));

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}

check(unsubstituted.length === 0, "page contains no unsubstituted placeholders" +
  (unsubstituted.length ? " -> " + unsubstituted.slice(0, 5).join(", ") : ""));

check(errors.length === 0, "no runtime errors on load" + (errors.length ? " -> " + errors.slice(0, 3).join(" | ") : ""));

// instruments & tasks: rows built with Y/N toggles
const ynBtns = document.querySelectorAll('[id^="yy"], [id^="nn"]');
check(ynBtns.length >= 10, `instrument Y/N toggles built (${ynBtns.length})`);

// checklist populated
const cl = document.getElementById("cl-items");
check(cl && cl.children.length > 3, `checklist populated (${cl ? cl.children.length : 0} items)`);

// live rail drew something
const rail = document.querySelector(".rail");
const railSvg = rail && rail.querySelector("svg");
check(!!railSvg, "live rail rendered an SVG");

// layer-density toggle: click adds the column to a stratigraphy row
window.addRow && window.addRow("s", false);
const before = document.querySelectorAll("#sb .s-den").length;
window.toggleLayerDensity && window.toggleLayerDensity();
const after = document.querySelectorAll("#sb .s-den").length;
check(after === 3, `layer-density toggle adds THREE columns: rhoA, rhoB, mean (got ${after})`);
const th = document.getElementById("s-den-th");
check(th && th.style.display !== "none", "layer-density header visible after toggle");
check(!!document.querySelector("#ld-toggle .ic-minus"),
      "ρ toggle shows − when active");
// physical-bounds validation: a 2000 kg/m3 density is a named error
{
  const din = document.querySelectorAll("#db tr");
  if (!din.length) window.addRow("d", false);
  const ins = document.querySelector("#db tr").querySelectorAll("input[type=number]");
  ins[0].value = "50"; ins[1].value = "40"; ins[2].value = "2000";
  const errs = window._physicalBounds();
  check(errs.some(e => /2000.*917/.test(e)), "2000 kg/m³ blocked with named error");
  ins[2].value = "0";
  check(window._physicalBounds().some(e => /outside 1–917/.test(e)), "0 density blocked");
  ins[2].value = "300";
}
// soft warnings: profile disagreement flagged non-blockingly
{
  const ins = document.querySelector("#db tr").querySelectorAll("input[type=number]");
  ins[2].value = "250"; ins[3].value = "700";
  const w = window.densityWarnings();
  check(w.some(x => /disagree/.test(x)), "A=250/B=700 raises a disagreement warning");
  check(document.getElementById("d-warn").style.display !== "none", "warning shown in §5");
  ins[3].value = "260"; window.densityWarnings();
}
// out-of-range intervals never feed the live SWE/bulk numbers
{
  document.getElementById("depth").value = "47";
  const body = document.getElementById("db");
  body.innerHTML = ""; window.addRow("d", false);
  const ins = body.querySelector("tr").querySelectorAll("input[type=number]");
  ins[0].value = "70"; ins[1].value = "50"; ins[2].value = "300";   // beyond HS=47
  window.drawMini();
  check(document.getElementById("mc-den").textContent.trim() === "—"
        || !/\d/.test(document.getElementById("mc-den").textContent),
        "rail ignores an interval beyond total depth");
  check(ins[0].classList.contains("inp-bad"), "over-depth top cell outlined red");
  ins[0].value = "40"; ins[1].value = "30"; window.drawMini();
  check(/\d/.test(document.getElementById("mc-den").textContent),
        "rail resumes with a valid interval");
  body.innerHTML = ""; window.addRow("d", false); document.getElementById("depth").value = "";
}

// a stale attachment error clears on the next selection
{
  const msg = document.getElementById("attach-msg");
  msg.textContent = "Error: old"; msg.className = "attach-msg err";
  const f2 = new window.File([new Uint8Array([137,80,78,71])], "ok.png", { type: "image/png" });
  const inp2 = document.getElementById("att-pitwall");
  Object.defineProperty(inp2, "files", { value: [f2], configurable: true });
  await window.uploadAttachment("att-pitwall", "pitwall");
  await new Promise(r => setTimeout(r, 30));
  check(!/old/.test(msg.textContent), "stale attach error cleared by a new selection");
  check(msg.textContent.trim() === "", "successful local queueing does not show a success message");
  window.removePending("pitwall", 0);   // leave the queue as we found it
}

// sort actually reorders rows surface->ground (regression: onclick escaping)
{
  const body = document.getElementById("tb");
  body.innerHTML = "";
  window.addRow("t", false); window.addRow("t", false);
  const rows = body.querySelectorAll("tr");
  rows[0].querySelector("input").value = "10";
  rows[1].querySelector("input").value = "90";
  window.sortRows("t");
  check(body.querySelector("tr input").value === "90", "sortRows puts surface first");
  const btn = [...document.querySelectorAll("button")].find(b => b.textContent.trim() === "Sort");
  check(btn && !btn.getAttribute("onclick").includes("\\"), "sort button onclick has no stray backslashes");
}

// Enter moves vertically through existing profile-table rows. It must not
// create rows, move horizontally, or submit the form at the final row.
{
  const cases = [["t","tb"],["d","db"],["l","lb"],["s","sb"],["sa","ssab"]];
  for (const [kind,id] of cases) {
    const body = document.getElementById(id);
    const saved = body.innerHTML;
    body.innerHTML = "";
    window.addRow(kind, false); window.addRow(kind, false);
    const rows = body.querySelectorAll("tr");
    const first = rows[0].querySelectorAll("input:not([readonly])")[1] ||
                  rows[0].querySelector("input:not([readonly])");
    const second = rows[1].cells[first.closest("td").cellIndex]
                       .querySelector("input:not([readonly])");
    first.focus();
    const down = new window.KeyboardEvent("keydown",
      {key:"Enter",bubbles:true,cancelable:true});
    first.dispatchEvent(down);
    check(down.defaultPrevented, `${id} Enter is consumed instead of submitting`);
    check(document.activeElement === second, `${id} Enter moves to the same next-row column`);
    check(body.rows.length === 2, `${id} Enter does not create a row`);
    const last = new window.KeyboardEvent("keydown",
      {key:"Enter",bubbles:true,cancelable:true});
    second.dispatchEvent(last);
    check(last.defaultPrevented && document.activeElement === second,
          `${id} final-row Enter stays in place`);
    body.innerHTML = saved;
  }
}

// §10 draws itself (no render button); the rail click-through targets s10.
// Asserted by BEHAVIOUR, not by the onclick attribute's text: the handler was
// extracted into openFullProfile() so the click path and the keyboard path run
// identical code, and a string match on the attribute would fail on a refactor
// that changed nothing a user can observe.
check(![...document.querySelectorAll("#s10 button")].some(b => /render/i.test(b.textContent)),
      "§10 has no render button: the figure draws itself");
{
  const s10 = document.getElementById("s10");
  s10.classList.add("collapsed");                       // start from closed
  document.querySelector(".rail").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
  check(!s10.classList.contains("collapsed"), "rail click opens Profile (s10)");
  s10.classList.add("collapsed");                       // and again from the keyboard
  document.querySelector(".rail").dispatchEvent(
    new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  check(!s10.classList.contains("collapsed"), "rail Enter key opens Profile (s10)");
  check(document.querySelector(".rail").getAttribute("tabindex") === "0",
        "rail is reachable by keyboard");
}
// permittivity bounds
{
  const body = document.getElementById("lb");
  if (!body.children.length) window.addRow("l", false);
  const ins = body.querySelector("tr").querySelectorAll("input[type=number]");
  ins[0].value = "50"; ins[1].value = "40"; ins[2].value = "15";
  check(window._physicalBounds().includes(
          "Permittivity 15 in profile A at 50–40 cm is outside snow's range: above 1 (air), up to 12 (slush)"),
        "permittivity 15 blocked, named by value, profile and interval");
  ins[2].value = "1.5";
  check(!window._physicalBounds().some(e => /Permittivit/.test(e)), "permittivity 1.5 accepted");
}
// zero density is visible LIVE (blocking line in the §5 box), not only at action time
{
  const ins = document.querySelector("#db tr").querySelectorAll("input[type=number]");
  ins[2].value = "0";
  window.densityWarnings();
  check(/Blocks archive/.test(document.getElementById("d-warn").textContent),
        "0 density shows a live blocking line in §5");
  check(ins[2].classList.contains("inp-bad"), "offending cell outlined red");
  ins[2].value = "300"; window.densityWarnings();
}

// attachments UI: inputs exist, allow multiple, and the SHEET input is
// enabled even before archiving (files queue and travel with Archive)
for (const id of ["att-sheet", "att-pitwall", "att-strat"]) {
  const el = document.getElementById(id);
  check(!!el, `attachment input ${id} present`);
  if (el) check(el.multiple, `${id} allows multiple selection`);
}
check(!document.getElementById("att-sheet").disabled, "sheet input enabled pre-archive");
// The checklist now REFLECTS evidence, so this gate only holds with no photos
// AND the row set to N. Earlier blocks leave both dirty. Note that clearing the
// photos does NOT reset the row to N — a Yes with nothing attached is a
// legitimate answer ("photographed, files on a separate camera"), so the sync
// only ever unlocks the row, it never overrides what was chosen.
window.eval("_pendingAttach").pitwall.length = 0;
window.eval("_pendingAttach").stratigraphy.length = 0;
window.eval("_attachInfo").counts = {};
window.eval("refreshAttachUI()");
// The §9 checklist no longer gates the photo inputs — it reflects them. It
// could not do both: requiring a Yes before you may attach, while the
// attachment is what sets the Yes, is a loop (and it silently broke the §7
// camera buttons, since .click() on a disabled file input does nothing).
// A row marked N closes its own input (see below), so start from a state where
// nothing has been declared absent.
window.eval("setyn")(window.eval("_rowIndex")("Pit pictures"), "Y");
window.eval("setyn")(window.eval("_rowIndex")("Stratigraphy pictures"), "Y");
window.eval("refreshAttachUI()");
check(!document.getElementById("att-pitwall").disabled,
      "photo inputs are NOT gated by the checklist any more");
{
  const nt = document.getElementById("none-task");
  nt.checked = true; window.eval("onNoneGroup('task', false)");
  check(document.getElementById("att-pitwall").disabled,
        "an explicit 'No tasks done' DOES close them");
  nt.checked = false; window.eval("onNoneGroup('task', true)");
  check(!document.getElementById("att-pitwall").disabled, "and unticking reopens them");
}
// The standing §11 banner was removed: a queued file already shows as a
// pending chip, and the archive toast reports the outcome then disappears.
check(!document.getElementById("attach-state"), "no standing attachment banner");

// queueing: a selected file becomes a pending chip and counts toward limits
if (window.uploadAttachment) {
  const f = new window.File([new Uint8Array([137,80,78,71])], "wall1.png", { type: "image/png" });
  const inp = document.getElementById("att-sheet");
  Object.defineProperty(inp, "files", { value: [f], configurable: true });
  await window.uploadAttachment("att-sheet", "sheet");
  await new Promise(r => setTimeout(r, 50));
  const chips = document.querySelectorAll("#attach-list .photo.pending");
  check(chips.length === 1 && /^wall1\.png/.test(chips[0].title), "queued file shown as a pending picture");
  check(!/safely queued/.test(chips[0].textContent + chips[0].title), "normal queued picture has no redundant success label");
  check(!/⏳/.test(chips[0].textContent), "no hourglass on pending chips");
  check(!document.getElementById("attach-state"),
        "no banner even with a queued file — the chip and §11 counter carry it");
  // The name of a photo in someone's ZIP is text, also where the page has script.
  {
    const kept = window.askFirst, asked = [], name = "x');window.ranIt=1;('.jpg", box = document.getElementById("attach-list");
    window.askFirst = async q => { asked.push(q.text); return false; };
    window.eval("_loaded_site_id='s1'"); const made = document.createElement("div");
    made.innerHTML = window._storedTile({ attachment_id: 7, filename: name, v: "v" }); box.append(made);
    made.querySelector(".att-x").click(); await new Promise(r => setTimeout(r, 0));
    check(!window.ranIt && asked.join() === `${name} is removed from the pit for good.`, `a quote in a photo's name runs nothing (${asked})`);
    made.remove(); window.askFirst = kept; window.eval("_loaded_site_id=null");
  }
  // queued files are removable — the × chip control
  const x = document.querySelector("#attach-list .photo.pending .att-x");
  check(!!x, "pending chip has a remove control");
  check(/1 attached|1 to upload/.test(document.getElementById("att-cnt").textContent),
        "section meta shows the live count");

  // sheet XOR at selection: a PDF after a queued image is refused locally
  const pdf = new window.File([new Uint8Array([0x25,0x50,0x44,0x46])], "sheet.pdf", { type: "application/pdf" });
  Object.defineProperty(document.getElementById("att-sheet"), "files", { value: [pdf], configurable: true });
  await window.uploadAttachment("att-sheet", "sheet");
  await new Promise(r => setTimeout(r, 50));
  const msg = document.getElementById("attach-msg");
  check(/Not added: the pit sheet is one PDF or up to three photos\./.test(msg.textContent), "sheet XOR enforced at selection, locally");
  check(document.querySelectorAll("#attach-list .photo.pending").length === 1,
        "refused PDF was not queued");
}

// §7 layer densities get the unusual-value screen, shown locally
{
  const ld = document.querySelector("#sb .s-den input");
  if (ld) {
    ld.value = "800"; window.densityWarnings();
    check(/unusual for snow/.test(document.getElementById("s-warn").textContent),
          "800 layer density warns in the §7 box");
    ld.value = "275"; window.densityWarnings();
    check(!/unusual for snow/.test(document.getElementById("s-warn").textContent),
          "§7 warning clears at a normal value");
  }
}

// messages are toasts; the top bar says only how the pit stands
window.setst("test message", "ok");
await new Promise(r => setTimeout(r, 30));
const toastEl = document.querySelector("#toasts .toast.ok");
check(!!toastEl && /test message/.test(toastEl.textContent), "setst produces a toast");
check(!/test message/.test(document.getElementById("tb-st").textContent),
      "what the top bar says is untouched by messages");

// collapsible sections: header click folds, nav click unfolds
// section order: profile §10, attachments §11 and last. The checklist is no
// longer a section: the top bar's % opens it (tested below).
const order = [...document.querySelectorAll("section.sec")].map(s => s.id);
check(order.length === 11 && order[9] === "s10" && order[10] === "s11",
      "eleven sections, ids sequential");
const lbls = [...document.querySelectorAll(".idx-lbl")].map(e => e.textContent);
check(lbls.length === 11 && lbls[9] === "Profile" && lbls[10] === "Attachments",
      "nav order: Profile, then Attachments last");

// The top bar's % opens the required items; each row goes to its section.
{
  const btn = document.getElementById("tb-progress");
  const panel = document.getElementById("todo-panel");
  check(btn && btn.tagName === "BUTTON" && btn.contains(document.getElementById("tb-pct")),
        "the top bar's % is a button");
  check(panel && panel.hidden && panel.contains(document.getElementById("cl-items")),
        "the required items sit in a closed panel");
  btn.click();
  check(!panel.hidden && btn.getAttribute("aria-expanded") === "true", "clicking the % opens them");
  document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  check(panel.hidden && btn.getAttribute("aria-expanded") === "false", "Escape closes them");
  btn.click();
  document.getElementById("main").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
  check(panel.hidden, "a click elsewhere closes them");
  btn.click();
  const row = document.querySelector('#cl-items .ci[data-t="s4"]');
  row.click();
  check(panel.hidden && document.querySelector('.idx-item[data-t="s4"]').classList.contains("active"),
        "choosing a row closes the panel and goes to that section");
  btn.click(); window.openWorkspace({ focus: false });
  check(panel.hidden, "going Home closes them");
  window.openRecord({ focus: false });
}
const sec2 = document.getElementById("s2");
sec2.querySelector(".sec-hd").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
check(sec2.classList.contains("collapsed"), "header click collapses the section");
window.expandSection("s2");
check(!sec2.classList.contains("collapsed"), "expandSection reopens it");
// the §7 toggle button must NOT collapse its section
const sec7 = document.getElementById("s7");
// click twice: proves the button doesn't collapse the section AND leaves the
// layer-density state exactly as it was for the tests that follow
document.getElementById("ld-toggle").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
document.getElementById("ld-toggle").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
check(!sec7.classList.contains("collapsed"), "§7 ρ-toggle click does not collapse the section");

// collect() round-trips a layer density value
if (window.collect) {
  const input = document.querySelector("#sb .s-den input");
  const tops = document.querySelectorAll("#sb tr:first-child input");
  if (tops[0]) tops[0].value = "50";
  if (tops[1]) tops[1].value = "40";
  if (input) input.value = "275";
  const p = window.collect();
  check(p.stratigraphy && p.stratigraphy[0] && p.stratigraphy[0].layer_density === 275,
        "collect() captures layer_density");
}

// Pasted control characters never reach the server; tabs and the comment
// box's line breaks do.
if (window.collect) {
  const site = document.getElementById("site"), comments = document.getElementById("comments");
  const was = [site.value, comments.value];
  site.value = "\ufeffRidge\u0000 North\u001b\tB";
  comments.value = "line one\nline two\u0007";
  const p = window.collect();
  check(p.meta.site === "Ridge North\tB", "collect() drops control characters but keeps a tab");
  check(p.meta.comments === "line one\nline two", "collect() keeps a comment's line break");
  [site.value, comments.value] = was;
}

// Chrome can translate a page. These two are read from the words on screen.
check(["pitid", "loc"].every(id => document.getElementById(id).getAttribute("translate") === "no"),
  "a translated page keeps the Pit ID and the Location as they were typed");

// Text limits: a field takes its maxlength when it first takes focus, rows
// added later included; the Pit ID, which is not an input, gets a ✖ in §1.
{
  const L = window.eval("TEXT_LIMITS");
  check(L && L.name === 24 && L.text === 200 && L.note === 5000, "the page carries the server's text limits");
  const focus = el => el.dispatchEvent(new window.FocusEvent("focusin", { bubbles: true }));
  const site = document.getElementById("site"), campaign = document.getElementById("campaign");
  const comments = document.getElementById("comments");
  [site, campaign, comments].forEach(focus);
  check(site.maxLength === 200 && campaign.maxLength === 24 && comments.maxLength === 5000,
        "one-line fields, the campaign and comment boxes get their limits on focus");
  const added = window.addRow ? window.addRow("s", false) : null;
  const cell = added && added.querySelector("input");
  if (cell) focus(cell);
  check(!cell || cell.maxLength === 200, "a row added later gets the one-line limit");
  const pid = document.getElementById("pitid"), was = pid.textContent;
  pid.textContent = "P".repeat(25);
  check(window.siteChecks().hard.includes("Pit ID is longer than 24 characters"), "§1 blocks a Pit ID over 24 characters");
  pid.textContent = "P".repeat(24);
  check(!window.siteChecks().hard.some(x => x.startsWith("Pit ID")), "a 24-character Pit ID is fine");
  // An automatic Pit ID keeps the date and as much of the site as fits.
  const date = document.getElementById("date"), before = [site.value, date.value, window.eval("_pe")];
  window.eval("_pe=false");
  site.value = "North Ridge Snow Stake Transect ".repeat(3);
  date.value = "2026-02-10";
  window.updateId();
  check(pid.textContent === "NORTHRIDGESNOWST20260210", "an automatic Pit ID is cut to 24 characters, keeping the date");
  [site.value, date.value] = before;
  window.eval(`_pe=${before[2]}`);
  pid.textContent = was;
  if (added) added.remove();
}

// §1's date is typed YYYYMMDD, whatever the computer's region, and read back
// under the field. The form keeps YYYY-MM-DD, as the files do.
{
  const date = document.getElementById("date"), hint = document.getElementById("date-hint");
  const site = document.getElementById("site"), pid = document.getElementById("pitid");
  const before = [site.value, date.value, window.eval("_pe")];
  window.eval("_pe=false");
  site.value = "Skyway";
  const type = v => { date.value = v; date.dispatchEvent(new window.Event("input", { bubbles: true })); };
  type("");
  check(date.type === "text" && date.inputMode === "numeric" && hint.textContent === "YYYYMMDD",
        "the date is a plain field with a number keypad, saying it takes YYYYMMDD");
  type("20260210");
  check(hint.textContent === "Tue 10 Feb 2026" && hint.classList.contains("read"),
        `20260210 reads back as Tue 10 Feb 2026 (got "${hint.textContent}")`);
  check(window.collect().meta.date === "2026-02-10" && pid.textContent === "SKYWAY20260210",
        "the form keeps it as 2026-02-10, and the Pit ID takes it");
  type("2026-02-10");
  check(date.value === "20260210", "a pasted 2026-02-10 becomes 20260210");
  type("2026/02/10");
  check(date.value === "20260210", "and so does 2026/02/10");
  type("202602");
  check(hint.textContent === "YYYYMMDD" && !hint.classList.contains("bad"), "half typed, it says what it takes");
  type("20260230");
  check(hint.textContent === "not a date: YYYYMMDD" && hint.classList.contains("bad")
        && window.collect().meta.date === "", "20260230 is not a date, and is not kept");
  check(window.validate().e.includes("Date (20260230) must be a real date, typed YYYYMMDD such as 20260210"),
        "Archive names it, as §1's box does");
  [site.value, date.value] = before;
  window.eval(`_pe=${before[2]}`);
  window.eval("dateHint()");
}

// A GPS shows the UTM zone with its latitude band ("11T" in Idaho). It used to
// be dropped without a word; it is taken as its hemisphere, and the hint says so.
{
  const ids = ["utme", "utmn", "utmz", "lat", "lon"], before = ids.map(id => document.getElementById(id).value);
  const hint = document.getElementById("utmz-hint");
  const put = (id, v) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  ids.forEach(id => { document.getElementById(id).value = ""; });
  put("utme", "570125"); put("utmn", "4846312"); put("utmz", "11T");
  const m = window.collect().meta;
  check(m.utm_zone_number === 11 && m.utm_hemisphere === "N", "11T is kept as zone 11, north");
  check(hint.textContent === "band T: north of the equator", `and the hint says why (got "${hint.textContent}")`);
  check(Math.abs(Number(document.getElementById("lat").value) - 43.7665) < 1e-3, "and it converts to latitude and longitude");
  put("utmz", "11N");
  check(hint.textContent === "", "11N needs no note");
  ids.forEach((id, i) => { document.getElementById(id).value = before[i]; });
  window.eval("zoneHint()");
}

// §1's coordinates are done when they place the pit: a latitude alone does not.
{
  const ids = ["utme", "utmn", "utmz", "lat", "lon"], before = ids.map(id => document.getElementById(id).value);
  const put = (id, v) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const clear = () => ids.forEach(id => { document.getElementById(id).value = ""; });
  const done = () => [...document.querySelectorAll("#cl-items .ci")].find(x => /Coordinates/.test(x.textContent))
    .querySelector(".cd").classList.contains("done");
  clear(); put("lat", "39.03");
  check(!done(), "a latitude alone does not complete Coordinates");
  put("lon", "-108.06");
  check(done(), "latitude and longitude do");
  put("lon", "");
  check(!done(), "clearing the longitude undoes it");
  clear(); put("lon", "-108.06");
  check(!done(), "nor does a longitude alone");
  clear(); put("utme", "754496"); put("utmn", "4324220");
  check(!done(), "easting and northing with no zone do not");
  put("utmz", "12N");
  check(done(), "with the zone they do");
  clear(); put("lat", "39.03"); put("lon", "west");
  check(!done(), "a longitude that is not a number does not count");
  window.eval("[...LATLON,...UTM].forEach(id=>_coordNote(id,''))");   // as a loaded pit's are
  ids.forEach((id, i) => { document.getElementById(id).value = ["754495.6", "4324219.5", "12N", "39.03", "-108.06"][i]; });
  put("lon", "");
  check(document.getElementById("utme").value === "754495.6" && !done(), "a loaded pit's UTM stays when its longitude is cleared, but half a pair is unfinished");
  ids.forEach((id, i) => { document.getElementById(id).value = before[i]; });
  window.eval("zoneHint(); tick()");
}

// One set of coordinates fills in the other from the whole number typed. At
// typing speed the converter used to miss the last digits, and the UTM saved
// was that of a longitude cut short.
{
  const ids = ["utme", "utmn", "utmz", "lat", "lon"], before = ids.map(id => document.getElementById(id).value);
  const el = id => document.getElementById(id), note = id => el(id + "-note").textContent;
  const fire = id => el(id).dispatchEvent(new window.Event("input", { bubbles: true }));
  // key by key, with no pause at all: faster than anyone types. A number field
  // reads as empty while it holds only a minus, so the text is kept here.
  const type = (id, text) => { for (let n = 0; n <= text.length; n++) { el(id).value = text.slice(0, n); fire(id); } };
  const erase = id => { for (let n = el(id).value.length, text = el(id).value; n-- > 0;) { el(id).value = text.slice(0, n); fire(id); } };
  const clear = () => { ids.forEach(id => { el(id).value = ""; }); window.eval("[...LATLON,...UTM].forEach(id=>_coordNote(id,''))"); };
  const utm = () => { const m = window.collect().meta; return `${m.utm_easting}, ${m.utm_northing}, ${m.utm_zone_number}${m.utm_hemisphere}`; };
  for (const [lat, lon, want] of [["39.03", "-108.06", "754495.6, 4324219.5, 12N"], ["-43.5312", "172.6362", ""], ["44.3042", "-115.2341", ""]]) {
    clear(); type("lat", lat); type("lon", lon);
    const u = window.latLonToUtm(+lat, +lon), whole = `${u.e}, ${u.n}, ${u.zn}${u.hemisphere}`;
    check(utm() === whole && (!want || whole === want), `typed ${lat}, ${lon}: the UTM saved is that of the whole number (got ${utm()})`);
  }
  check(note("utme") === "from lat/lon" && note("lat") === "", "and is noted as converted");
  clear(); type("utmz", "12N"); type("utme", "754495.6"); type("utmn", "4324219.5");
  check(el("lat").value === "39.03" && el("lon").value === "-108.06" && note("lat") === "from UTM",
        `typed UTM gives the whole number's latitude and longitude (got ${el("lat").value}, ${el("lon").value})`);
  type("lat", "39.04");
  check(note("lat") === "" && note("utme") === "from lat/lon" && utm() !== "754495.6, 4324219.5, 12N",
        "correcting the latitude then makes the UTM the converted one");
  erase("lon");
  check(utm() === "null, null, null" && note("utme") === "", "erasing the longitude empties the UTM it gave, not leaves that of its last digit");
  type("lon", "-108.06");
  check(window.collect().meta.utm_zone_number === 12, "typing it again brings the UTM back");
  clear(); type("utme", "754495.6"); type("utmn", "4324219.5"); type("utmz", "12N"); erase("utme");
  check(el("lat").value === "" && el("lon").value === "", "nor does erasing the easting leave a latitude and longitude");
  clear(); type("utme", "754495.6"); type("utmn", "4324219.5"); type("utmz", "12N");
  el("lon").value = ""; fire("lon");
  check(utm() === "754495.6, 4324219.5, 12N", "a UTM that was typed stays when the longitude it gave is cleared");
  clear(); ids.forEach((id, i) => { el(id).value = before[i]; });
  window.eval("zoneHint(); refreshPlace(); tick()");
}

// §1's place readout: where the coordinates are, what looks wrong in §1's
// box, and the one change that puts it right, a button away.
{
  const data = JSON.parse(readFileSync(new URL("../cryopit/static/places.json", import.meta.url), "utf8"));
  window.__places = data;
  window.eval("_places=__places.places.map(p=>_placeFrom(p,__places.scale));_placeMemo={}");
  const ids = ["loc", "utme", "utmn", "utmz", "lat", "lon"], before = ids.map(id => document.getElementById(id).value);
  const put = (id, v) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const box = document.getElementById("place"), where = () => document.getElementById("place-where").textContent;
  const fix = document.getElementById("place-fix");
  ["utme", "utmn", "utmz", "lat", "lon"].forEach(id => { document.getElementById(id).value = ""; });
  window.eval("refreshPlace()");
  check(box.hidden, "no coordinates, no readout");
  document.getElementById("loc").value = "Grand Mesa, CO"; window.onLoc();
  put("utme", "754496"); put("utmn", "4324220"); put("utmz", "12S");
  check(!box.hidden && where() === "At sea" && box.classList.contains("off")
        && document.getElementById("place-at").textContent === "51.1767° S, 107.3588° W",
        `a GPS's 12S on Grand Mesa reads "${where()} · ${document.getElementById("place-at").textContent}", in amber`);
  check(window.siteChecks().soft.includes("Coordinates are 10,031 km from Grand Mesa, CO. Check their order and signs, or the Location"),
        "§1's box says what looks wrong");
  check(!fix.hidden && fix.textContent === "In zone 12N, it is under 1 km from Grand Mesa, CO.Use 12N",
        `and the readout offers the fix (got "${fix.textContent}")`);
  fix.querySelector("button").click();
  check(document.getElementById("utmz").value === "12N" && Math.abs(Number(document.getElementById("lat").value) - 39.03) < 1e-3,
        "Use 12N sets the zone, and the coordinates convert again");
  check(where() === "Colorado, United States" && !box.classList.contains("off") && fix.hidden
        && !window.siteChecks().soft.some(x => x.startsWith("Coordinates")), "then it reads Colorado, and the warning is gone");
  check(document.activeElement === document.getElementById("utmz"), "with the cursor in the field it changed");
  ids.forEach((id, i) => { document.getElementById(id).value = before[i]; });
  window.onLoc();
}

// Recently Deleted: Delete Pit, Home's row only when it holds something, and
// its page.
{
  const del = document.getElementById("pit-delete");
  const was = [window.eval("_loaded_site_id"), window.eval("_loaded_pit_id")];
  // This page is a server's without edits (test_pit_list_ui has edits on).
  window.setRecordMode(null, null);
  check(del.hidden, "a new form has no Delete Pit");
  window.setRecordMode("11111111-2222-3333-4444-555555555555", "SKYWAY20261002");
  check(del.hidden, "nor has an archived pit on a server without edits");
  check(window.eval("TRASH_DAYS") === 30, "the page has the server's 30 days");
  let asked = "", posted = false;
  const realPost = window.post;
  reply = m => { asked = m; return false; };
  window.post = () => { posted = true; return Promise.resolve({ json: () => ({ ok: true }) }); };
  await window.deleteThisPit();
  check(asked.startsWith("Delete SKYWAY20261002?") && asked.includes("Recently Deleted, with its photos and files, for 30 days"),
        `Delete Pit asks first: "${asked.split("\n")[0]}"`);
  check(!posted, "and Cancel deletes nothing");
  reply = () => true; window.post = realPost;
  window.setRecordMode(was[0], was[1]);

  const entry = document.getElementById("lib-trash");
  window.renderTrashEntry(0);
  check(entry.hidden, "Home has no Recently Deleted row when it is empty");
  window.renderTrashEntry(2);
  check(!entry.hidden && document.getElementById("lib-trash-count").textContent === "2", "and shows it, with its count, when not");
  check(document.querySelector(".page-note").textContent.includes("deleted for good 30 days after"), "its page says how long");

  window.renderTrash([
    { site_id: "a", pit_id: "SKYWAY20261002", site: "Skyway", location: "Grand Mesa, CO", date: "2026-10-02", days_left: 30 },
    { site_id: "b", pit_id: "BOGUS20260115", site: "", location: "Mores Creek, ID", date: "2026-01-15", days_left: 1 },
  ]);
  const rows = [...document.querySelectorAll("#trash-list .trash-row")];
  check(rows.length === 2 && rows[0].querySelector("strong").textContent === "Skyway"
        && rows[1].querySelector("strong").textContent === "BOGUS20260115", "each pit is named as the list names it");
  check(rows[0].querySelector(".trash-left").textContent === "30 days" && rows[1].querySelector(".trash-left").textContent === "1 day",
        "with the days it has left");
  check(rows[0].querySelector(".trash-restore").getAttribute("aria-label") === "Restore SKYWAY20261002"
        && rows[0].querySelector(".trash-delete").getAttribute("aria-label") === "Delete SKYWAY20261002 now",
        "its buttons say which pit");
  window.renderTrash([]);
  check(document.getElementById("trash-list").hidden && document.getElementById("trash-status").textContent === "Nothing in Recently Deleted.",
        "an empty page says so");
  const realFetch = window.fetch;
  window.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ pits: [] }) });
  window.openTrash();
  const ws = document.getElementById("workspace");
  check(ws.classList.contains("in-trash") && !document.getElementById("trash-view").hidden, "the row opens the page");
  window.closeTrash();
  check(!ws.classList.contains("in-trash") && document.getElementById("trash-view").hidden, "and ‹ Pits goes back");
  await new Promise(r => setTimeout(r, 0));
  window.fetch = realFetch;
}

// populate round-trip: what collect() produces must survive populate()
if (window.collect && window.populate) {
  const before = window.collect();
  before.meta.date = "2025-12-31";
  before.meta.figure_title = "My Custom Title";
  before.meta.lwc_device_sn = "0119";
  before.ground.swe_samples = [{ sample: "A", depth: 12, swe: 30, density: 250 }];
  window.populate(before);
  await new Promise(r => setTimeout(r, 300));
  const after = window.collect();
  check(document.getElementById("date").value === "20251231"
        && document.getElementById("date-hint").textContent === "Wed 31 Dec 2025"
        && after.meta.date === "2025-12-31", "populate shows the date as 20251231 and reads it back");
  check(after.meta.figure_title === "My Custom Title", "populate restores figure title");
  check(after.meta.lwc_device_sn === "0119", "populate restores the LWC sensor's serial");
  check((after.ground.swe_samples || []).some(x => x.depth === 12 && x.swe === 30),
        "populate restores interval-board SWE");
  check(after.stratigraphy.length === before.stratigraphy.length
        && after.stratigraphy[0].layer_density === before.stratigraphy[0].layer_density,
        "populate restores stratigraphy incl. layer density");
  check(after.density.length === before.density.length, "populate restores density rows");
}

// ---------------------------------------------------------------------------
// REGRESSION: instrument checklist round-trip.
// collect() omits the blank write-in ("Other") row, so a saved payload can be
// shorter than the checklist. populate() used to restore BY ARRAY POSITION,
// which shifted every row after the write-in by one: a pit saved with
// "Pit pictures = Y" came back as "Stratigraphy pictures = Y", and the photo
// inputs those rows gate stayed locked. Restoration is by NAME now.
// ---------------------------------------------------------------------------
{
  const rows = window.eval("INST").filter(x => !x.g);
  const nameAt = i => rows[i].n || "(write-in)";
  const wIdx = rows.findIndex(x => x.w);
  const lastIdx = rows.length - 1;              // "Pit pictures"

  // start clean, then mark ONLY the last row + one before the write-in
  for (let i = 0; i < rows.length; i++) window.eval("setyn")(i, "N");
  document.getElementById("on" + wIdx).value = "";
  window.eval("setyn")(2, "Y");
  document.getElementById("sn2").value = "SMP-99";
  window.eval("setyn")(lastIdx, "Y");

  const saved = window.collect();
  const savedY = saved.instruments.filter(x => x.used === "Y").map(x => x.name);
  check(savedY.includes(nameAt(lastIdx)), "collect() records the last checklist row");
  check(saved.instruments.length < rows.length,
        "blank write-in row is omitted from the payload (the shift's cause)");

  // wipe the board, then restore
  for (let i = 0; i < rows.length; i++) window.eval("setyn")(i, "N");
  window.populate(JSON.parse(JSON.stringify(saved)));

  const isY = i => document.getElementById("yy" + i).classList.contains("on");
  check(isY(lastIdx), "populate restores the LAST checklist row (was off by one)");
  check(!isY(lastIdx - 1), "populate does NOT flip its neighbour (the shifted row)");

  // A saved null must restore as neither button lit; explicit N must remain N.
  const tri = JSON.parse(JSON.stringify(saved));
  const firstName = nameAt(0);
  const secondName = nameAt(1);
  const first = tri.instruments.find(x => x.name === firstName);
  const second = tri.instruments.find(x => x.name === secondName);
  if(first){first.used=null;first.sn='STALE-U';}
  if(second){second.used='N';second.sn='STALE-N';}
  window.populate(tri);
  const firstY=document.getElementById('yy0'), firstN=document.getElementById('yn0');
  const secondY=document.getElementById('yy1'), secondN=document.getElementById('yn1');
  check(!firstY.classList.contains('on') && !firstN.classList.contains('on'),
        "populate restores null as unanswered");
  check(!secondY.classList.contains('on') && secondN.classList.contains('on'),
        "populate preserves explicit N");
  check(document.getElementById('sn0').value==='' &&
        document.getElementById('sn1').value==='',
        "populate drops serial numbers for unanswered and N rows");
  check(isY(2) && document.getElementById("sn2").value === "SMP-99",
        "populate restores serial numbers with their instrument");
  check(window.eval("_checklistYes('Pit pictures')"),
        "photo-upload gate reads correctly after a round-trip");
}
// write-in instrument survives the round-trip (its name was dropped entirely)
{
  const rows = window.eval("INST").filter(x => !x.g);
  const wIdx = rows.findIndex(x => x.w);
  window.eval("setyn")(wIdx, "Y");
  document.getElementById("on" + wIdx).value = "Avalanche probe";
  document.getElementById("sn" + wIdx).value = "AP-7";
  const saved = window.collect();
  document.getElementById("on" + wIdx).value = "";
  window.eval("setyn")(wIdx, "N");
  window.populate(JSON.parse(JSON.stringify(saved)));
  check(document.getElementById("on" + wIdx).value === "Avalanche probe",
        "populate restores the write-in instrument name");
  check(document.getElementById("sn" + wIdx).value === "AP-7",
        "populate restores the write-in serial");
}

// ---------------------------------------------------------------------------
// REGRESSION: every CSS custom property used must be defined.
// --panel / --panel2 / --green / --amber were used but never declared, so each
// fell back to a hardcoded light-theme literal. .toast took background
// var(--panel,#fff) with no colour of its own, inheriting near-white --ink in
// dark mode: white-on-white. Toasts carry every Archive result.
// ---------------------------------------------------------------------------
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent).join("\n");
  const used = new Set([...css.matchAll(/var\((--[\w-]+)/g)].map(m => m[1]));
  const declared = new Set([...css.matchAll(/(--[\w-]+)\s*:/g)].map(m => m[1]));
  const missing = [...used].filter(v => !declared.has(v));
  check(missing.length === 0, "no CSS variable is used without being defined" +
        (missing.length ? " -> " + missing.join(", ") : ""));

  // and both themes must declare the same token set, or one theme silently
  // falls back to the other's literals
  // The stylesheet the page serves is every static/css/*.css concatenated, so a
  // chrome option layered on top contributes a SECOND :root and dark block.
  // Collect them all — reading only the first would let a later block's tokens
  // go unchecked, which is precisely the drift this test exists to catch.
  const blocks = sel => [...css.matchAll(new RegExp(sel + "\\s*\\{([^}]*)\\}", "g"))]
    .map(m => m[1]).join("\n");
  const varsIn = s => new Set([...s.matchAll(/(--[\w-]+)\s*:/g)].map(m => m[1]));
  const rootVars = varsIn(blocks(":root"));
  const darkVars = varsIn(blocks('html\\[data-theme="dark"\\]'));

  // Which tokens need a dark value is decided from their VALUE, not from a
  // hand-kept list. The list was a maintenance trap: every new token had to be
  // remembered, and --lifecycle-banner-h (42px) and --ring (a box-shadow built
  // from var(--acc)) were both reported as missing dark values when neither
  // could sensibly have one.
  //
  // A token needs its own dark value only if it hard-codes a colour. If its
  // value is pure geometry, or is composed entirely from other tokens, it
  // already follows whatever those tokens do.
  const declaredValue = name => {
    const m = blocks(":root").match(new RegExp(name + "\\s*:([^;]*)"));
    return m ? m[1] : "";
  };
  const hardCodesColour = v => {
    const withoutVars = v.replace(/var\(--[\w-]+[^)]*\)/g, "");
    // "transparent" is not a colour that can differ between themes — it is the
    // absence of one — so a token like --ring, which is a box-shadow built from
    // var(--acc) fading to transparent, follows --acc and needs no dark value.
    return /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(|\b(white|black|grey|gray|red|green|blue)\b/i
      .test(withoutVars);
  };

  // The chrome (command bar, section spine, live column) ships in one of three
  // configurations, and two of them are legitimate:
  //   SHARED — the surround is one dark instrument frame in both themes, so its
  //            tokens are declared once, in :root.
  //   THEMED — the surround follows the theme, so EVERY chrome token has a dark
  //            value, like any other colour.
  // What is not legitimate is half of each: a chrome that is partly themed has
  // some tokens silently falling back to the other theme's literals. So the
  // chrome is checked for internal consistency rather than for one fixed shape.
  const rootChrome = [...rootVars].filter(v => v.startsWith("--chrome"));
  const darkChrome = [...darkVars].filter(v => v.startsWith("--chrome"));
  const chromeShared = darkChrome.length === 0;
  const chromeThemed = rootChrome.every(v => darkVars.has(v));

  const isExempt = v =>
    !hardCodesColour(declaredValue(v)) || (chromeShared && v.startsWith("--chrome"));
  const undarked = [...rootVars].filter(v => !isExempt(v) && !darkVars.has(v));
  check(undarked.length === 0, "every themeable token has a dark-mode value" +
        (undarked.length ? " -> " + undarked.join(", ") : ""));

  const chromeGaps = rootChrome.filter(v => !darkVars.has(v));
  check(chromeShared || chromeThemed,
        "the chrome is either wholly shared or wholly themed, not half of each" +
        (chromeShared || chromeThemed ? "" : " -> themed but missing in dark: " +
         chromeGaps.join(", ")));
  check(rootChrome.length >= 5,
        `:root declares the chrome palette (got ${rootChrome.length} tokens)`);

  check(/\.toast\{[^}]*color:var\(--ink\)/.test(css.replace(/\s+/g, "")),
        "toasts set their own text colour (not inherited onto a literal bg)");
}

// REGRESSION: filenames reach innerHTML, so they are escaped.
check(window.eval("esc")('<img src=x onerror=alert(1)>') === "&lt;img src=x onerror=alert(1)&gt;",
      "esc() neutralises HTML in untrusted filenames");
check(window.eval("esc")('a&b"c') === "a&amp;b&quot;c", "esc() handles & and quotes");

// sortRows covers every measurement table (SSA was missing and threw)
for (const t of ["t", "d", "l", "s", "sa"]) {
  let threw = false;
  try { window.sortRows(t); } catch (e) { threw = true; }
  check(!threw, `sortRows('${t}') does not throw`);
}

// ---------------------------------------------------------------------------
// ACCESSIBILITY: controls that were mouse-only are now reachable and stateful.
// ---------------------------------------------------------------------------
check(document.querySelectorAll("nav.index button.idx-item").length > 5,
      "nav entries are real buttons (were div+onclick, so unfocusable)");
check(document.querySelector(".sec-hd").getAttribute("tabindex") === "0" &&
      document.querySelector(".sec-hd").getAttribute("aria-expanded") !== null,
      "section headers are keyboard-operable and expose expanded state");
{
  const hd = document.querySelector("#s4 .sec-hd");
  hd.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  check(document.getElementById("s4").classList.contains("collapsed") &&
        hd.getAttribute("aria-expanded") === "false",
        "Enter collapses a section and updates aria-expanded");
  window.expandSection("s4");
  check(hd.getAttribute("aria-expanded") === "true", "expandSection resets aria-expanded");
}
check(document.getElementById("tb-prog").getAttribute("role") === "progressbar" &&
      document.getElementById("tb-prog").getAttribute("aria-valuenow") !== null,
      "completion bar exposes progressbar semantics");
{
  const y = document.getElementById("yy0");
  window.eval("setyn")(0, "Y");
  check(y.getAttribute("aria-pressed") === "true", "Y/N toggles report pressed state");
  window.eval("setyn")(0, "N");
  check(y.getAttribute("aria-pressed") === "false", "Y/N pressed state clears");
}
// A row starts with NEITHER lit. N used to ship pre-selected and styled in
// var(--bg) — near-identical to the row behind it — so clicking N changed
// nothing on screen and an untouched row looked answered.
{
  const lit = id => document.getElementById(id).classList.contains("on");
  const rows = window.eval("INST").filter(x => !x.g);
  for (let i = 0; i < rows.length; i++) {
    document.getElementById("yy" + i).classList.remove("on");
    document.getElementById("yn" + i).classList.remove("on");
  }
  check(!lit("yy0") && !lit("yn0"), "a fresh row has neither Y nor N lit");
  window.eval("setyn")(0, "N");
  check(lit("yn0") && !lit("yy0"), "clicking N lights N — the click is visible");
  window.eval("setyn")(0, "Y");
  check(lit("yy0") && !lit("yn0"), "clicking Y moves the light across");
  window.eval("pickyn")(0, "Y");
  check(!lit("yy0") && !lit("yn0"),
        "clicking an already-selected answer retracts it to unanswered");
  // Collection preserves all three states; silence is never converted to N.
  const usedOf = name => window.collect().instruments.find(x => x.name === name)?.used;
  window.eval("setyn")(0, null);
  check(usedOf(rows[0].n) === null, "an unanswered row exports null");
  check(document.getElementById("yy0").getAttribute("aria-pressed") === "false" &&
        document.getElementById("yn0").getAttribute("aria-pressed") === "false",
        "unanswered exposes neither button as pressed");
  window.eval("setyn")(0, "N");
  check(usedOf(rows[0].n) === "N", "an explicit N exports N");
  window.eval("setyn")(0, "Y");
  check(usedOf(rows[0].n) === "Y", "an explicit Y exports Y");
  window.eval("setyn")(0, null);
}
{
  const sk = document.querySelector("a.skip");
  check(!!sk, "skip link present");
  const target = sk && document.querySelector(sk.getAttribute("href"));
  check(!!target, "skip link target exists");
  // a skip link that lands on a non-focusable element scrolls but leaves
  // keyboard focus behind in the nav
  check(target && (target.hasAttribute("tabindex") ||
        /^(A|BUTTON|INPUT|SELECT|TEXTAREA)$/.test(target.tagName)),
        "skip link target can actually receive focus");
}
window.setst("hello", "ok");
check(document.getElementById("toasts").getAttribute("aria-live") !== null,
      "toast region is a live region (Archive feedback was silent)");

// The four controls that were genuinely NOT keyboard-reachable (everything
// else in the app was already native and focusable — this is the real list).
{
  const nonNative = [
    [".idx-item", "nav entry"],
    [".sec-hd",   "section header"],
    [".rail",     "profile rail"],
  ];
  for (const [sel, label] of nonNative) {
    const el = document.querySelector(sel);
    const focusable = el && (el.tagName === "BUTTON" || el.getAttribute("tabindex") === "0");
    check(focusable, `${label} is focusable (was a non-focusable element)`);
  }
  // and the remove-from-queue "x": role + tabindex is not enough, it must ACT
  window.eval("_pendingAttach").pitwall.push({ name: "a.jpg", type: "image/jpeg" });
  window.eval("refreshAttachUI")();
  const x = document.querySelector(".att-x");
  check(!!x && x.getAttribute("tabindex") === "0", "remove-from-queue x is focusable");
  check(!!x && !!x.getAttribute("onkeydown"), "remove-from-queue x responds to Enter/Space");
  if (x) {
    // earlier tests leave files queued, so assert the DELTA, not an absolute
    const before = window.eval("_pendingTotal")();
    x.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    await settle();
    check(window.eval("_pendingTotal")() === before - 1, "Enter actually removes the queued file");
  }
}
// the focus rule must not be dead code: :where() contributes zero specificity,
// so an earlier draft lost the cascade to `.ri input{outline:none}`
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent).join("\n");
  check(!/:where\([^)]*input[^)]*\):focus-visible/.test(css),
        "focus rule does not rely on zero-specificity :where() against outline:none");
  check(/button:focus-visible/.test(css), "buttons get an explicit focus ring");
}

// ---------------------------------------------------------------------------
// Attachment limits: sheet 3 images (or one PDF), pitwall 6, stratigraphy 20.
// The whole-pit cap must be the SUM, or a category gets cut off under its own
// limit (a hardcoded 12 stopped stratigraphy at roughly its sixth photo).
// ---------------------------------------------------------------------------
{
  const lim = window.eval("_attachInfo").limits;
  check(lim.sheet === 3, `sheet limit is 3 (got ${lim.sheet})`);
  check(lim.pitwall === 6, `pitwall limit is 6 (got ${lim.pitwall})`);
  check(lim.stratigraphy === 20, `stratigraphy limit is 20 (got ${lim.stratigraphy})`);

  // queue 20 stratigraphy files: none may be refused by a stale cap
  const P = window.eval("_pendingAttach");
  P.sheet.length = 0; P.pitwall.length = 0; P.stratigraphy.length = 0;
  for (let i = 0; i < 20; i++) P.stratigraphy.push({ name: `s${i}.jpg`, type: "image/jpeg" });
  window.eval("refreshAttachUI")();
  check(window.eval("_pendingTotal")() === 20, "20 stratigraphy photos can be queued at once");
  const row = [...document.querySelectorAll(".att-row")].find(r => /Stratigraphy/.test(r.textContent));
  // The count is shown WITHOUT a denominator. 20 is the per-LAYER cap, and the
  // server applies no per-category limit to stratigraphy at all — the only
  // ceiling on the pit is the 150-file total. "20/20" claimed a limit that does
  // not exist and read as full at the 20th photo of a pit allowed 150.
  check(row && /Stratigraphy\s*20(?!\s*\d)/.test(row.textContent.replace(/\s+/g, " ")),
        `UI shows the stratigraphy count (got ${row && JSON.stringify(row.textContent.trim())})`);
  check(row && !/20\s*\/\s*20/.test(row.textContent),
        "and does not claim a 20-file category cap");
  P.stratigraphy.length = 0; window.eval("refreshAttachUI")();
}
// 20 photos on EACH layer. The page counted them for all the layers together,
// so a second layer was refused; and it said so in Attachments, out of sight.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const P = window.eval("_pendingAttach"), sb = document.getElementById("sb"), inp = document.getElementById("att-strat");
  let n = 0;
  const F = () => new window.File([new Uint8Array([9, 9, ++n])], `many${n}.jpg`, { type: "image/jpeg" });
  sb.innerHTML = "";
  for (const [a, b] of [["90", "60"], ["60", "30"]]) { const i = window.addRow("s", false).querySelectorAll("input[type=number]"); type(i[0], a); type(i[1], b); }
  const pick = async (row, count) => {
    window.eval("pickLayerPhotos")(sb.rows[row].querySelector(".cam"));
    Object.defineProperty(inp, "files", { value: Array.from({ length: count }, F), configurable: true });
    await window.eval("uploadAttachment")("att-strat", "stratigraphy");
  };
  const said = () => document.querySelector('#toasts [data-tid="photos"]')?.textContent || "";
  await pick(0, 20); await pick(1, 19);
  check(P.stratigraphy.length === 39 && !said(), `each layer has its own 20 (${P.stratigraphy.length} of 39; ${said()})`);
  await pick(1, 2);
  check(P.stratigraphy.length === 39 && said() === "Not added: 2 chosen, room for 1 more (20 photos per layer).",
        `one too many is refused where it was chosen (${said()})`);
  document.querySelector('#toasts [data-tid="photos"]').remove();
  const info = window.eval("_attachInfo"), total = info.total; info.total = 40;
  await pick(1, 1); check(P.stratigraphy.length === 40, "the 20th fits");
  type(sb.rows[1].querySelectorAll("input")[1], "31"); await pick(1, 1);
  check(P.stratigraphy.length === 40 && /room for 0 more \(20 photos per layer\)/.test(said()), `a corrected depth makes no room: they are its own (${said()})`);
  document.querySelector('#toasts [data-tid="photos"]').remove();
  { const i = window.addRow("s", false).querySelectorAll("input[type=number]"); type(i[0], "31"); type(i[1], "0"); }
  await pick(2, 1);
  check(P.stratigraphy.length === 40 && /room for 0 more \(40 files per pit\)/.test(said()), `and the pit has its own limit (${said()})`);
  info.total = total; P.stratigraphy.length = 0; sb.innerHTML = "";
  document.querySelectorAll("#toasts .toast").forEach(t => t.remove());
  window.eval("refreshAttachUI")(); window.eval("tick()");
}

// ---------------------------------------------------------------------------
// Dark mode: .tog is the only button class that declared no background, so the
// sort / render-profile / rho-toggle buttons fell back to the UA's light
// ButtonFace with --ink2 text on it.
// ---------------------------------------------------------------------------
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent).join("\n");
  const flat = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const togBody = (flat.match(/\.tog\{([^}]*)\}/) || [, ""])[1];
  check(/background\s*:/.test(togBody),
        ".tog declares its own background (UA ButtonFace is light even in dark mode)");
  check(/html\[data-theme="dark"\]\{[^}]*color-scheme\s*:\s*dark/.test(flat.replace(/\s*\n\s*/g, "")),
        "dark theme declares color-scheme so native widgets follow it");

  // Every <button> must end up with a background — asked per BUTTON, not per
  // class. Buttons here are composed ("tb-csv tb-new", "workspace-link
  // workspace-photo-action") where one class carries the look and the other
  // carries a modifier, so a class-wise test flags the modifier and reports a
  // bug on a button that is perfectly styled. What matters is that no BUTTON
  // falls through to the UA's ButtonFace, which stays light in dark mode.
  // its own rules, and those it shares: ".tb-theme,.nav-toggle{…}"
  const rules = c => [...flat.matchAll(new RegExp("\\." + c + "(?:,[^{}]*)?\\{([^}]*)\\}", "g"))];
  const declares = c => rules(c).some(m => /background/.test(m[1]));
  const styled = c => rules(c).length > 0;
  const missing = [];
  document.querySelectorAll("button").forEach(b => {
    const cs = [...b.classList];
    if (!cs.length || !cs.some(styled)) return;      // unstyled/utility buttons
    if (!cs.some(declares)) missing.push(cs.join("."));
  });
  check(missing.length === 0,
        "no button class relies on the UA default background" +
        (missing.length ? " -> " + missing.join(", ") : ""));
}

// ---------------------------------------------------------------------------
// Pit-sheet rule matrix: ONE PDF, or up to THREE images, never a mix.
// Enforced twice — at selection (below) and again server-side. Raising the cap
// from 2 to 3 broke the server check, which tested `counts == 1` (only ever
// correct at a cap of 2) and so let a PDF through as the THIRD sheet file.
// ---------------------------------------------------------------------------
{
  const F = (n, t) => new window.File([new Uint8Array([1, 2, 3])], n, { type: t });
  const img = n => F(n || "photo.jpg", "image/jpeg");
  const pdf = n => F(n || "sheet.pdf", "application/pdf");
  const savedPending = window.eval("_pendingAttach").sheet.slice();
  const savedInfo = { ...window.eval("_attachInfo") };

  // returns true when the batch sequence ends with everything accepted
  const attempt = async batches => {
    window.eval("_pendingAttach").sheet.length = 0;
    window.eval("_attachInfo").counts = {};
    window.eval("_attachInfo").sheetPdf = false;
    let blocked = false;
    for (const b of batches) {
      document.getElementById("attach-msg").textContent = "";
      Object.defineProperty(document.getElementById("att-sheet"), "files",
                            { value: b, configurable: true });
      await window.eval("uploadAttachment")("att-sheet", "sheet");
      if (document.getElementById("attach-msg").classList.contains("err")) blocked = true;
    }
    return !blocked;
  };

  // await, every time. attempt() is async, and `!promiseOrValue` on a pending
  // Promise is always false — so before these awaits were added, every NEGATIVE
  // case here failed unconditionally and every POSITIVE one passed without
  // testing anything. The pit-sheet rule was reported as broken in six ways
  // while actually being intact, and untested in the other six.
  check(await attempt([[img("a.jpg")]]), "sheet: 1 image accepted");
  check(await attempt([[img("a.jpg")], [img("b.jpg")]]), "sheet: 2 images accepted");
  check(await attempt([[img("a.jpg")], [img("b.jpg")], [img("c.jpg")]]),
        "sheet: 3 images accepted (the new cap)");
  check(await attempt([[img("a.jpg"), img("b.jpg"), img("c.jpg")]]),
        "sheet: 3 images in ONE selection accepted");
  check(!await attempt([[img("a.jpg"), img("b.jpg"), img("c.jpg"), img("d.jpg")]]),
        "sheet: 4 images in one selection refused");
  check(!await attempt([[img("a.jpg"), img("b.jpg"), img("c.jpg")], [img("d.jpg")]]),
        "sheet: 4th image refused");
  check(await attempt([[pdf()]]), "sheet: 1 PDF accepted");
  check(!await attempt([[pdf("one.pdf")], [pdf("two.pdf")]]), "sheet: 2nd PDF refused");
  check(!await attempt([[pdf()], [img()]]), "sheet: image after a PDF refused");
  check(!await attempt([[img()], [pdf()]]), "sheet: PDF after an image refused (mix)");
  check(!await attempt([[pdf(), img()]]), "sheet: PDF+image in one selection refused");
  check(!await attempt([[pdf("one.pdf"), pdf("two.pdf")]]), "sheet: 2 PDFs in one selection refused");

  // restore so later assertions see the state they expect
  window.eval("_pendingAttach").sheet.length = 0;
  savedPending.forEach(f => window.eval("_pendingAttach").sheet.push(f));
  Object.assign(window.eval("_attachInfo"), savedInfo);
  document.getElementById("attach-msg").textContent = "";
  window.eval("refreshAttachUI")();
}

// ---------------------------------------------------------------------------
// REGRESSION: the toggle pills (§2 Weather, §3 Ground, §1 density cutter) hid
// their radio/checkbox with display:none. That does not just hide it — it
// removes it from the tab order and the accessibility tree, so all 46 pills
// were unreachable by keyboard and silent to a screen reader. Precipitation,
// sky, wind, ground condition, vegetation and melt evidence could not be
// entered without a mouse at all.
// ---------------------------------------------------------------------------
{
  const inputs = [...document.querySelectorAll(".tog input")];
  check(inputs.length > 40, `toggle pills found (${inputs.length})`);
  const hidden = inputs.filter(i => window.getComputedStyle(i).display === "none");
  check(hidden.length === 0,
        `no toggle input is display:none (${hidden.length} still hidden)`);

  // Weather is a native checkbox group: each option remains focusable, and
  // several observed conditions may reach the scientific payload together.
  const pr = [...document.querySelectorAll('input[name="pr"]')];
  pr[1].focus();
  check(document.activeElement === pr[1], "a weather pill can take focus");
  pr[1].checked = true;
  pr[1].dispatchEvent(new window.Event("change", { bubbles: true }));
  pr[2].checked = true;
  pr[2].dispatchEvent(new window.Event("change", { bubbles: true }));
  check(pr[1].closest(".tog").classList.contains("on") &&
        pr[2].closest(".tog").classList.contains("on"),
        "multiple weather observations can stay selected");
  check(JSON.stringify(window.collect().weather.precip_rate)===
        JSON.stringify([pr[1].value,pr[2].value]),
        "multiple weather observations reach collect() as an array");
  pr[0].checked=true;
  pr[0].dispatchEvent(new window.Event("change",{bubbles:true}));
  check(pr[0].checked && pr.slice(1).every(r=>!r.checked),
        "precipitation None clears specific observations");
  pr[2].checked=true;
  pr[2].dispatchEvent(new window.Event("change",{bubbles:true}));
  check(!pr[0].checked && pr[2].checked,
        "a specific precipitation observation clears None");

  // the ring is drawn on the PILL, because the input itself is invisible
  const css = [...document.querySelectorAll("style")].map(s => s.textContent)
                .join("\n").replace(/\/\*[\s\S]*?\*\//g, "");
  check(/\.tog:has\(input:focus-visible\)/.test(css),
        "focus ring targets the pill via :has(input:focus-visible)");

  // still visually hidden, but the native focus/hit target must fill the
  // pill. A 1 × 1 px target can make Safari scroll the field card to reveal it.
  const st = window.getComputedStyle(inputs[0]);
  check(st.opacity === "0" && st.position === "absolute",
        "toggle input stays visually hidden (opacity 0, out of flow)");
  check(st.width === "100%" && st.height === "100%",
        "toggle input fills the complete pill instead of a 1px focus target");
  check(st.pointerEvents !== "none",
        "toggle input receives the click directly without label focus indirection");

  // populate() restores each choice's list of selections.
  window.eval("setChecks")("pr", [pr[1].value,pr[3].value]);
  window.eval("refreshTogs")();
  check(pr[1].closest(".tog").classList.contains("on") &&
        pr[3].closest(".tog").classList.contains("on"),
        "populate/refreshTogs restores multiple weather observations");
  window.eval("setChecks")("pr", [pr[2].value]);
  window.eval("refreshTogs")();
  check(pr[2].checked && pr.filter(r=>r!==pr[2]).every(r=>!r.checked),
        "and a single one, clearing the others");
  check(!pr[0].closest('[data-pick-one]'),
        "weather checkboxes are pick-several pills, not a pick-one group");

  // Pick-one groups unselect by tapping the selected pill again too; the full
  // behaviour is in test_pills.mjs.
  const gc=[...document.querySelectorAll('input[name="gr"]')];
  window.eval("setOne")("gr",gc[1].value);
  window.eval("refreshTogs")();
  check(!document.querySelector('.radio-clear'),
        "no separate clear-selection button");
  gc[1].click();
  check(gc.every(r=>!r.checked),
        "tapping the selected pick-one pill returns the group to unanswered");
  check(window.collect().ground.roughness==='',
        "an unanswered group reaches collect() without inventing a value");
  window.eval("setOne")("gr",gc[1].value);
  window.eval("refreshTogs")();
}

// The density cutter's pills: each is its own tab stop, several may be on at
// once, and one can be turned back off.
{
  const ids = ["dc100", "dc250", "dc1000"];
  const els = ids.map(i => document.getElementById(i));
  check(els.every(e => e && e.type === "checkbox"),
        "density cutter is checkboxes (multi-select), not radios");
  els.forEach(e => { e.checked = false; e.dispatchEvent(new window.Event("change", { bubbles: true })); });

  els[0].focus();
  check(document.activeElement === els[0], "each checkbox pill is its own tab stop");

  els.forEach(e => { e.checked = true; e.dispatchEvent(new window.Event("change", { bubbles: true })); });
  check(els.every(e => e.closest(".tog").classList.contains("on")),
        "every selected checkbox pill lights up");
  check(window.collect().meta.density_cutter === "100 cc; 250 cc; 1000 cc",
        `all three cutters reach collect() (got ${JSON.stringify(window.collect().meta.density_cutter)})`);

  els[1].checked = false;
  els[1].dispatchEvent(new window.Event("change", { bubbles: true }));
  check(window.collect().meta.density_cutter === "100 cc; 1000 cc",
        "a checkbox can be turned back off");
  check(!els[1].closest(".tog").classList.contains("on"),
        "deselected pill goes dark again");

  // Opening a pit restores the boxes from its one text.
  const saved = window.collect();
  els.forEach(e => { e.checked = false; });
  window.populate(JSON.parse(JSON.stringify(saved)));
  check(els.map(e => e.checked).join() === "true,false,true",
        `opening a pit restores its cutters from ${JSON.stringify(saved.meta.density_cutter)}`);

  els.forEach(e => { e.checked = false; e.dispatchEvent(new window.Event("change", { bubbles: true })); });
}

// Density resolution is a pit-level scientific setting. The compact select is
// the third density setup control and its stable identifier must reach collect().
{
  const method = document.getElementById("density-method");
  check(!!method, "density resolution method control exists");
  check([...method.options].map(o => o.textContent.trim()).join("|") ===
        "Interval precedence|Depth-grid averaging",
        "density method options contain no development/recommendation noise");
  check(method.value === "interval_precedence", "interval precedence is the form's default");
  method.value = "depth_grid_averaging";
  method.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(window.collect().meta.density_resolution_method === "depth_grid_averaging",
        "selected density method reaches collect()");
  method.value = "interval_precedence";
  method.dispatchEvent(new window.Event("change", { bubbles: true }));
}

// A card clips at its edges, and its corners are round: a ring at the edge of
// what touches them is cut there. Fields and the buttons at a table's foot have
// theirs inside. It is as round as the card at the corners they share, and
// square at the others. The Y/N pill clips its two halves, so the pill has the
// ring.
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent)
                .join("\n").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s*\n\s*/g, "");
  check(/\.pw\{[^}]*overflow-x:auto;overflow-y:hidden/.test(css), ".pw still clips (the constraint this guards)");
  check(/\.row\{[^}]*overflow:hidden/.test(css), "and so does .row");
  check(/\.add:focus-visible,\.tbl-act:focus-visible\{outline-offset:-4px;border-radius:var\(--corners,var\(--round\)\)\}/.test(css),
        "a table's foot has its rings inside");
  check(/\.ri:focus-within::after\{[^}]*inset:4px;border-radius:var\(--corners,var\(--round\)\)/.test(css), "a field too");
  check(/\.lib-row:focus-visible[^}]*border-radius:var\(--corners/.test(css) && /\.bk-press:focus-visible\{[^}]*border-radius:var\(--corners/.test(css),
        "and the rows of Home's cards");
  // Two lines of two cells in a card with a line of 1 px around it, then one line of four.
  const cells = [...document.querySelectorAll("#s1 .row")][1].querySelectorAll(".ri"), card = cells[0].parentElement;
  const place = (el, left, top, right, bottom) => { el.getBoundingClientRect = () => ({ left, top, right, bottom }); };
  const corners = i => { const f = cells[i].querySelector("input,.pitid"); f.blur(); f.focus();
    return cells[i].style.getPropertyValue("--corners").replace(/var\(--round\)/g, "round").replace(/0px/g, "-"); };
  place(card, 0, 0, 402, 202);
  [[1, 1, 200, 100], [201, 1, 401, 100], [1, 101, 200, 201], [201, 101, 401, 201]].forEach((r, i) => place(cells[i], ...r));
  check([0, 1, 2, 3].map(corners).join(" | ") === "round - - - | - round - - | - - - round | - - round -",
        `a field's ring is round at the card's corner only (${[0, 1, 2, 3].map(corners).join(" | ")})`);
  place(card, 0, 0, 802, 102);
  [1, 201, 401, 601].forEach((x, i) => place(cells[i], x, 1, x + (i === 3 ? 200 : 199), 101));
  window.dispatchEvent(new window.Event("resize"));
  check(cells[3].style.getPropertyValue("--corners") === "0px var(--round) var(--round) 0px", "and follows when the width changes");
  check([0, 1, 2].map(corners).join(" | ") === "round - - round | - - - - | - - - -", `so a field in the middle has a square one (${[0, 1, 2].map(corners).join(" | ")})`);
  [card, ...cells].forEach(el => { delete el.getBoundingClientRect; }); document.activeElement.blur();
  check(/\.ri:has\([^{]*\.tog,\.pick-btn,\.pt[^{]*::after\{content:none\}/.test(css), "one ring at a time: not around a pill, a button or a table's cell as well");
  check(/\.yn:has\(button:focus-visible\)\{outline:2px/.test(css), "and the Y/N pill has it whole");
}

// A table too wide for its card scrolls by itself: its buttons used to scroll
// off with it, leaving a blank strip where they had been. It is the last resort:
// a table follows the room its card has, and on a phone a layer or an SSA
// reading becomes a card of its own, its fields in the table's order.
{
  const boxes = [...document.querySelectorAll(".pw")].filter(pw => pw.querySelector(".table-actions"));
  check(boxes.length === 5 && boxes.every(pw =>
          pw.querySelector(".pt").parentElement.classList.contains("pw-scroll")
          && pw.querySelector(".table-actions").parentElement === pw),
        "each table scrolls on its own, and its buttons sit outside the scroll (§4–§8)");
  const css = [...document.querySelectorAll("style")].map(s => s.textContent)
                .join("\n").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s*\n\s*/g, "");
  check(/\.pw-scroll\{overflow-x:auto/.test(css), "the table's own box is what scrolls sideways");
  check(/\.pw\{container:card\/inline-size/.test(css) && /@container card \(max-width:690px\)\{\.by-row,/.test(css)
        && !/\.pt\{[^}]*min-width:\d/.test(css), "a table is laid out by the room its card has, with no fixed width");
  check([...document.querySelectorAll(".pt.by-row tbody")].map(b => b.id).join() === "sb,ssab",
        "the two wide tables, §7 and §8, become a card for each row");
  check(!/\.s-cam\{[^}]*(?:grid-|order:)/.test(css) && /\.by-row tbody tr:not\(\.lp-row\) td:last-child\{grid-area:1\/-2/.test(css),
        "Photos comes last in a card, as in the table; only the × moves, to the corner");
  check([...document.querySelectorAll("#s7 th.rest,#s8 th.rest")].map(h => h.textContent).join() === "Comments,Comments"
        && ["s7", "s8"].every(id => css.includes(`#${id} .pt th:not(.rest,.x){width:`)),
        "their numbers take the room they need, and Comments the rest");
  const labels = (t, id) => { const tr = window.eval(`addRow('${t}',false)`);
    return new Promise(r => setTimeout(() => { const l = [...tr.cells].map(c => c.dataset.h ?? "-"); tr.remove(); r(l.join("|")); }, 20)); };
  if (window.eval("_layerDensityOn")) window.eval("toggleLayerDensity()");
  check(await labels("s") === "Top (cm)|Bottom (cm)|Grain min (mm)|Grain max (mm)|Grain avg (mm)|Grain type|Hardness|Wetness|Comments|Photos|-",
        `each field of a layer carries its label (${await labels("s")})`);
  check(await labels("sa") === "Height (cm)|Signal (V)|Reflectance (%)|SSA (m²/kg)|Grain type|Comments|-",
        `and each field of a reading (${await labels("sa")})`);
}

// On a phone a table shrinks to its headings (a cell's input adds no width),
// and "Avg" is narrower than the density under it: 185 showed as 18.
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent)
                .join("\n").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s*\n\s*/g, "");
  check(/\.pt\{--cell:13px;--fit:2\.9em/.test(css) && /\.pt td input,\.pt td select\{[^}]*min-width:calc\(var\(--fit\) \+ 2\*var\(--cell\)\)/.test(css)
        && /#s5 \.pt th:nth-child\(6\)\{width:56px\}/.test(css), "every number cell keeps room for 168.5, §5's Avg too");
  // On an iPad held upright the grain sizes give way first: with the room of a
  // depth each, the table was 25 px wider than its card and the × out of sight.
  const narrow = css.slice(css.indexOf("@container card (max-width:800px){"));
  check(/^[^}]*\}\s*#s7 \.pt\{--cell:8px\}\s*#s7 \.pt td:is\(:nth-child\(3\),:nth-child\(4\),:nth-child\(5\)\)\{--fit:2\.2em\}/.test(narrow)
        && css.includes("@container card (max-width:740px){#s7 .pt td:nth-child(-n+2){--fit:2.9em}"),
        "a layer's row fits an iPad held upright, its × included");
}

// Selecting a photo must never upload it, even on an archived pit. Everywhere
// else nothing reaches the server until Archive; photos used to be the one
// exception, and there is no delete route to undo a mistaken upload.
{
  const before = window.eval("_pendingAttach").pitwall.length;
  document.getElementById("site").value = "GM1";
  document.getElementById("date").value = "2026-02-10";
  window.eval("updateId()");
  const pid = document.getElementById("pitid").textContent.trim();
  window.eval(`_loaded_site_id='site-test';_loaded_pit_id=${JSON.stringify(pid)}`);
  const ids = window.eval("INST").filter(x => !x.g).map(x => x.n);
  window.eval("setyn")(ids.indexOf("Pit pictures"), "Y");
  window.eval("refreshAttachUI()");
  check(window.eval("attachmentsEnabled()"), "test setup: pit reads as archived and loaded");

  let sent = 0;
  const realFetch = window.fetch;
  window.fetch = (u, o) => { if (String(u).includes("/api/attach/")) sent++; return realFetch(u, o); };
  const f = new window.File([new Uint8Array([9, 9, 9])], "onedit.jpg", { type: "image/jpeg" });
  Object.defineProperty(document.getElementById("att-pitwall"), "files",
                        { value: [f], configurable: true });
  await window.eval("uploadAttachment")("att-pitwall", "pitwall");
  check(sent === 0, "selecting a photo on an archived pit sends nothing");
  check(window.eval("_pendingAttach").pitwall.length === before + 1,
        "the photo is queued instead");
  window.fetch = realFetch;
  window.eval("_pendingAttach").pitwall.length = before;
  window.eval("_loaded_site_id=null;_loaded_pit_id=null");
  window.eval("refreshAttachUI()");
}

// A phone's number pad has big keys and no minus sign: every number gets it but
// the ones that go below zero.
{
  window.eval("addRow")("t"); window.eval("addRow")("d"); window.eval("addRow")("s");
  await new Promise(r => setTimeout(r, 0));
  const pad = q => [...document.querySelectorAll(q)].map(e => e.getAttribute("inputmode"));
  check(["#db", "#sb"].every(b => { const c = pad(b + " tr:last-child input[type=number]"); return c.length > 3 && c.every(x => x === "decimal"); })
        && pad("#depth, #slope, #vh, #ib-d-a").every(x => x === "decimal"), "densities, layers and depths get the number pad");
  check(pad("#tb input, #elev, #lat, #lon").every(x => x === null), "temperatures, soil heights, elevation and coordinates keep the minus");
  for (const b of ["tb", "db", "sb"]) document.querySelector("#" + b + " tr:last-child").remove();
}

// A picked file is looked at at once: the server would refuse what is no photo
// only at Archive, and would keep one that was copied halfway.
{
  const fault = async (...parts) => {
    const bytes = Uint8Array.from(parts.flatMap(x => typeof x === "string" ? [...x].map(c => c.charCodeAt(0)) : x));
    return window.eval("_photoFault")({ arrayBuffer: async () => bytes.buffer });
  };
  // a JPEG whose Exif segment holds a small JPEG of its own, end mark and all
  const exif = [0xff, 0xe1, 0, 8, 0xff, 0xd8, 1, 1, 0xff, 0xd9], scan = [0xff, 0xda, 0, 4, 1, 1, 7, 7, 0xff, 0, 7, 0xff, 0xd0, 7];
  const start = [0xff, 0xd8, ...exif, ...scan], end = [0xff, 0xd9];
  check(await fault(start, end) === "" && await fault(start, end, "more, as some cameras add") === "", "a whole JPEG is fine");
  check(await fault(start) === "cut", "a JPEG with no end is cut short, whatever its thumbnail holds");
  const heic = [0, 0, 0, 16, ..."ftypheic\0\0\0\0"].map(c => typeof c === "string" ? c.charCodeAt(0) : c);
  check(await fault(heic, [0, 0, 0, 10], "mdat", [1, 2]) === "" && await fault(heic, [0, 0, 0, 99], "mdat", [1, 2]) === "cut",
        "an iPhone's HEIC, whole and cut short");
  check(await fault("%PDF-1.7") === "" && await fault("\x89PNG") === "" && await fault("RIFF    WEBP") === "", "PDF, PNG and WebP pass");
  check(await fault() === "none" && await fault("this is text") === "none" && await fault([0, 0, 0, 16], "ftypqt  ") === "none",
        "an empty file, text and a video are no photo");
}

// The §11 notice is informational only. An "upload now" link used to sit here,
// duplicating what Archive does — a second path invites the question of which
// button to press, when Archive is the one that saves a pit.
{
  const ids = window.eval("INST").filter(x => !x.g).map(x => x.n);
  window.eval("setyn")(ids.indexOf("Pit pictures"), "Y");
  document.getElementById("site").value = "GM1";
  document.getElementById("date").value = "2026-02-10";
  window.eval("updateId()");
  window.eval(`_loaded_site_id='site-test';_loaded_pit_id=${JSON.stringify(document.getElementById("pitid").textContent.trim())}`);
  const f = new window.File([new Uint8Array([4, 5, 6])], "queued.jpg", { type: "image/jpeg" });
  Object.defineProperty(document.getElementById("att-pitwall"), "files",
                        { value: [f], configurable: true });
  await window.eval("uploadAttachment")("att-pitwall", "pitwall");
  // (the chip itself is asserted earlier, synchronously; here the pit reads as
  // archived so the list re-renders via fetch and is not ready on this tick)
  check(!document.getElementById("attach-state"),
        "no standing notice — the pending chip is the only indicator");
  check(window.eval("_pendingAttach").pitwall.length === 1,
        "the photo sits in the queue rather than uploading");
  window.eval("_pendingAttach").pitwall.length = 0;
  window.eval("_loaded_site_id=null;_loaded_pit_id=null");
  window.eval("refreshAttachUI()");
}

// "No title" hides the title box rather than disabling it, and the three
// states must stay distinguishable in the payload.
{
  const row = document.getElementById("fig-title-row");
  const cb = document.getElementById("fig-notitle");
  check(!!cb && !!row, "§10 has a No-title checkbox and a title row");
  check(row.style.display !== "none", "title box visible by default");
  cb.checked = true; window.eval("toggleFigTitle()");
  check(row.style.display === "none", "ticking No title hides the box");
  check(window.collect().meta.figure_title === "", 'No title sends "" (not null)');
  cb.checked = false; window.eval("toggleFigTitle()");
  check(row.style.display !== "none", "unticking brings the box back");
  document.getElementById("fig-title").value = "Transect 3";
  check(window.collect().meta.figure_title === "Transect 3", "a typed title is sent verbatim");
  document.getElementById("fig-title").value = "";
  check(window.collect().meta.figure_title === null, "blank sends null = auto title");
}

// Changing the Pit ID of a loaded pit remains an edit of the same immutable
// site_id. CryoPit does not support templating or silent forking.
{
  const hint = document.getElementById("pidhint");
  const pid = document.getElementById("pitid");
  window.eval("_loaded_site_id='site-test';_loaded_pit_id='GM120260210'");
  pid.textContent = "GM120260210"; window.eval("onPitEdit()");
  check(hint.textContent === "", "same ID → nothing to say: the top bar names the pit");
  pid.textContent = "GM220260210"; window.eval("onPitEdit()");
  check(/renames/.test(hint.textContent), "changed ID → hint says it renames the pit");
  check(/same pit/.test(hint.textContent), "and explicitly rules out a new record");
  check(hint.classList.contains("pid-new"), "the hint is highlighted when it changes meaning");
  window.eval("_loaded_site_id=null;_loaded_pit_id=null"); window.eval("onPitEdit()");
  check(!hint.classList.contains("pid-new"), "highlight clears for an unloaded form");
}

// Loading a pit must show the photos it ALREADY has. populate() refreshes the
// panel itself, but it runs before _loaded_pid is set — so attachmentsEnabled()
// was false and the list rendered empty until something else happened to
// refresh it (picking a new file). The counters are the answer to "can I still
// add photos to this pit?", so they have to be right on arrival.
{
  const realFetch = window.fetch;
  window.fetch = (u) => {
    const s = String(u);
    if (s.includes("/api/load/"))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, site_id: "site-load", pit_id: "LOADTEST", pit: {
        meta: { pit_id: "LOADTEST", location: "GM", site: "GM1", campaign: "WY2026",
                date: "2026-02-10", total_depth: 100, recorded_by: "Ana",
                surveyors: "Ana" },
        weather: {}, ground: {}, temperature: [], density: [], lwc: [], ssa: [],
        stratigraphy: [], ssa_calibration: {},
        instruments: [{ name: "Pit pictures", sn: "", used: "Y" }] } }) });
    if (s.includes("/api/attachments/"))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        counts: { pitwall: 3 },
        limits: { sheet: 3, pitwall: 6, stratigraphy: 20 },
        attachments: [1, 2, 3].map(n => ({ category: "pitwall",
          filename: `WY2026_LOADTEST_20260210_pitwall_0${n}.jpg` })) }) });
    return realFetch(u);
  };
  window.eval("loadPit")("site-load","LOADTEST");
  await new Promise(r => setTimeout(r, 150));
  const row = [...document.querySelectorAll(".att-row")].find(r => /Pit wall/.test(r.textContent));
  check(!!row && /3\/6/.test(row.textContent),
        `loaded pit shows its existing photo count (got ${row && row.textContent.trim()})`);
  check(document.querySelectorAll("#attach-list .photo").length === 3,
        "and lists the photos themselves");
  check(/3 attached/.test(document.getElementById("att-cnt").textContent),
        "§11 header reports them too");
  window.fetch = realFetch;
  window.eval("_loaded_site_id=null;_loaded_pit_id=null"); window.eval("refreshAttachUI()");
}

// §10 draws itself: an edit while the figure is off screen only marks it out
// of date; on screen, a burst of edits gives ONE redraw once typing pauses
// (the server takes about 2 s a figure). jsdom has no IntersectionObserver, so
// on/off screen is set directly. drawProfile is stubbed so this stays
// independent of the empty-profile and validation rules inside it.
{
  let renders = 0;
  const realDrawProfile = window.drawProfile;
  window.drawProfile = () => { renders++; window.eval("_profileStale=false"); };
  const ms = window.eval("PROFILE_REDRAW_MS");
  window.eval("_profileOnScreen=false");
  window.eval("tick()");
  await new Promise(r => setTimeout(r, ms + 200));
  check(renders === 0 && window.eval("_profileStale"), "off screen, an edit only marks the figure out of date");
  window.eval("_profileOnScreen=true");
  window.eval("tick()"); window.eval("tick()");
  const cb = document.getElementById("fig-notitle");
  cb.checked = true; cb.dispatchEvent(new window.Event("change", { bubbles: true }));
  check(renders === 0, "on screen, nothing is drawn while edits keep coming");
  await new Promise(r => setTimeout(r, ms + 200));
  check(renders === 1, "and one redraw follows once they pause (No title included)");
  cb.checked = false; window.eval("toggleFigTitle()");
  window.eval("_profileOnScreen=false;clearTimeout(_profileTimer)");
  window.drawProfile = realDrawProfile;
}

// Duplicate photos must be REPORTED, not merely refused. The server always
// refused them; the archive toast only mentioned stored / rejected / pending,
// so three identical images read as "1 photo attached" with no account of the
// other two — and the only way to find out was to open the folder.
{
  const realFetch = window.fetch;
  let nth = 0;
  // The archive response must echo the pit id the FORM generated: after
  // archiving binds the form to the returned immutable site_id before photos flush.
  const loc0 = document.getElementById("loc");
  loc0.value = [...loc0.options].map(o => o.value).find(v => v && v !== "__c");
  const set0 = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
  set0("site", "GM1"); set0("date", "2026-02-10"); set0("depth", "100");
  set0("recby", "Ana"); set0("surv", "Ana");
  window.eval("_pe=false"); window.eval("updateId()");
  const formPid = document.getElementById("pitid").textContent.trim();
  window.fetch = (u, o) => {
    const s = String(u);
    if (s.includes("/api/archive"))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        ok: true, site_id: "site-archive", pit_id: formPid, updated: false, csv_count: 7, figure_count: 2, has_png: true, has_pdf: true,
        folder: "/data/exports/" + formPid }) });
    if (s.includes("/api/attach/")) {
      nth++;
      return Promise.resolve({ ok: true, json: () => Promise.resolve(
        nth === 1 ? { ok: true, filename: "DUPTOAST_sheet_01.jpg", category: "sheet" }
                  : { ok: true, duplicate: true, filename: "DUPTOAST_sheet_01.jpg",
                      category: "sheet" }) });
    }
    if (s.includes("/api/attachments/"))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        counts: { sheet: 1 }, limits: { sheet: 3, pitwall: 6, stratigraphy: 20 },
        attachments: [{ category: "sheet", filename: "DUPTOAST_sheet_01.jpg" }] }) });
    return realFetch(u, o);
  };
  const F = n => new window.File([new Uint8Array([1, 2, 3])], n, { type: "image/jpeg" });
  const q = window.eval("_pendingAttach");
  q.sheet.length = 0; q.pitwall.length = 0; q.stratigraphy.length = 0;
  q.sheet.push(F("s.jpg"), F("s.jpg"), F("s.jpg"));   // the same image three times
  window.eval("doArchive()");
  await new Promise(r => setTimeout(r, 400));
  // A pit archived for the first time says so in the box that asks what is next.
  const toasts = saidArchived;
  check(toasts.split("\n")[0] === formPid + " is archived", `a first archive asks what is next, naming the pit (got ${JSON.stringify(toasts.split("\n")[0])})`);
  // (this page is served with editing off, where leaving the pit is final)
  check(toasts.split("\n").slice(-2).join() === `…/exports/${formPid},Once you leave it, it cannot be opened again here.`, `with the folder last (${toasts})`);
  check(!document.querySelector('#toasts [data-tid="archive"]'), "and no message says it a second time");
  check(![...document.querySelectorAll("#toasts .toast")].some(t => /^Archiving/.test(t.textContent)),
        "the outcome replaces the Archiving… toast instead of joining it");
  check(/CSVs: 7 · profile figure: PNG \+ PDF/.test(toasts),
        "CSV count and both figure formats are named separately");
  check(/Photos: 1 attached; 2 skipped \(duplicate\)/.test(toasts),
        "photo line reports stored and skipped separately");
  const msg = document.getElementById("attach-msg").textContent;
  check(/Pit sheet: 1 uploaded, 2 skipped \(already on/.test(msg),
        `§11 attributes skipped files to their category (got ${JSON.stringify(msg.trim())})`);
  window.fetch = realFetch;
  q.sheet.length = 0; window.eval("_loaded_site_id=null;_loaded_pit_id=null"); window.eval("refreshAttachUI()");
}

// Aggregate in the toast, per-category in §11. A bare "4 skipped" across three
// categories does not tell you which pile to look at.
{
  const realFetch = window.fetch;
  const seen = new Set();
  const loc = document.getElementById("loc");
  loc.value = [...loc.options].map(o => o.value).find(v => v && v !== "__c");
  const set = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
  set("site", "GM1"); set("date", "2026-02-10"); set("depth", "100");
  set("recby", "Ana"); set("surv", "Ana");
  window.eval("_pe=false"); window.eval("updateId()");
  const formPid = document.getElementById("pitid").textContent.trim();
  window.fetch = (u, o) => {
    const s = String(u);
    if (s.includes("/api/archive"))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        ok: true, site_id: "site-archive", pit_id: formPid, updated: false, csv_count: 7, figure_count: 2, has_png: true, has_pdf: true,
        folder: "/data/exports/" + formPid }) });
    if (s.includes("/api/attach/")) {
      const cat = o.body.get("category"), f = o.body.get("file");
      const key = cat + ":" + f.name.replace(/^dup-/, "");
      const isDup = seen.has(key); seen.add(key);
      return Promise.resolve({ ok: true, json: () => Promise.resolve(
        isDup ? { ok: true, duplicate: true, filename: key, category: cat }
              : { ok: true, filename: key, category: cat }) });
    }
    if (s.includes("/api/attachments/"))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        counts: {}, limits: { sheet: 3, pitwall: 6, stratigraphy: 20 }, attachments: [] }) });
    return realFetch(u, o);
  };
  const F = n => new window.File([new Uint8Array([1, 2, 3])], n, { type: "image/jpeg" });
  const q = window.eval("_pendingAttach");
  q.sheet.length = 0; q.pitwall.length = 0; q.stratigraphy.length = 0;
  q.sheet.push(F("s.jpg"), F("dup-s.jpg"), F("dup-s.jpg"));                  // 3 identical
  q.pitwall.push(F("w1.jpg"), F("w2.jpg"), F("w3.jpg"), F("dup-w3.jpg"));    // 4, last repeats
  q.stratigraphy.push(F("t1.jpg"), F("t2.jpg"), F("t3.jpg"), F("dup-t3.jpg"));
  window.eval("refreshAttachUI()");   // as choosing them does: marks the picture rows in Instruments
  window.eval("doArchive()");
  await new Promise(r => setTimeout(r, 700));

  const toast = saidArchived;
  check(/Photos: 7 attached; 4 skipped \(duplicate\)/.test(toast),
        `toast aggregates across categories (got ${JSON.stringify(toast)})`);

  const msg = document.getElementById("attach-msg").textContent;
  check(/Pit sheet: 1 uploaded, 2 skipped \(already on/.test(msg), "§11: pit sheet line");
  check(/Pit wall: 3 uploaded, 1 skipped \(already on/.test(msg), "§11: pit wall line");
  check(/Stratigraphy: 3 uploaded, 1 skipped \(already on/.test(msg), "§11: stratigraphy line");
  // the aggregate must equal the sum of the parts, or one of them is lying
  const per = [...msg.matchAll(/(\d+) uploaded/g)].reduce((n, m) => n + +m[1], 0);
  const skip = [...msg.matchAll(/(\d+) skipped/g)].reduce((n, m) => n + +m[1], 0);
  check(per === 7 && skip === 4, `§11 lines sum to the toast totals (${per}/${skip})`);
  check(per + skip === 11, "every queued file is accounted for");

  window.fetch = realFetch;
  q.sheet.length = 0; q.pitwall.length = 0; q.stratigraphy.length = 0;
  window.eval("_loaded_site_id=null;_loaded_pit_id=null"); window.eval("refreshAttachUI()");
}

// After the first archive, with editing off: New pit is a new form, Keep editing
// nothing (test_record_workflow_ui.mjs has it with editing on). Changes archived
// later are only said, and so is an archive on the way to another pit.
{
  const realFetch = window.fetch, kept = {};
  for (const n of ["ask", "newPit", "showArchivedPit"]) kept[n] = window.eval(n);
  let asked = [], did = [], next = "", updated = false;
  window.ask = async q => { asked.push(q); return next; };
  window.newPit = async () => { did.push("new"); }; window.showArchivedPit = () => { did.push("home"); };
  const pid = document.getElementById("pitid").textContent.trim();
  window.fetch = (u, o) => String(u).includes("/api/archive") ? Promise.resolve({ ok: true, json: async () => ({
    ok: true, site_id: "site-next", pit_id: pid, revision_id: "r", updated, csv_count: 7, folder: "/d/exports/" + pid }) }) : realFetch(u, o);
  const go = async (arg = "") => { asked = []; did = []; document.querySelectorAll("#toasts .toast").forEach(t => t.remove());
    await window.eval(`doArchive(${arg})`); await new Promise(r => setTimeout(r, 60)); };
  for (const [answer, does] of [["archive", "new"], ["", ""]]) {
    window.eval("setRecordMode(null,null)"); next = answer; await go();
    check(asked.length === 1 && asked[0].main === "New pit" && !asked[0].other && asked[0].stay === "Keep editing" && did.join() === does,
          `first archive, "${answer || "Keep editing"}": ${did.join() || "stays"}`);
  }
  check(!window.eval("_archiveBusy"), "Archive is free again when it asks");
  const note = document.getElementById("comments"), was = note.value; note.value = was + " more";
  updated = true; await go();
  check(!asked.length && /^Changes archived/.test(document.querySelector('#toasts [data-tid="archive"]')?.textContent || ""), "changes archived later are only said");
  const btn = document.getElementById("archive-btn");
  check(btn.dataset.state === "done" && /Archived$/.test(btn.textContent), "and the button says Archived");
  await go();
  check(/^Archived again/.test(document.querySelector('#toasts [data-tid="archive"]')?.textContent || ""), "pressed again with nothing changed, it does not speak of changes");
  note.value = was;
  updated = false; window.eval("setRecordMode(null,null)"); await go("{leaving:true}");
  check(!asked.length && /^Pit archived/.test(document.querySelector('#toasts [data-tid="archive"]')?.textContent || ""), "nor does an archive on the way to another pit ask");
  for (const n in kept) window[n] = kept[n];
  window.fetch = realFetch; document.querySelectorAll("#toasts .toast").forEach(t => t.remove());
  window.eval("setRecordMode(null,null)");
}

// A failed archive also turns "Archiving…" into its outcome. The opening
// line had no toast id, so it stayed up beside the error for six seconds,
// saying both at once.
{
  const realFetch = window.fetch;
  const answer = body => Promise.resolve({ ok: false, status: 400, json: () => Promise.resolve(body) });
  for (const [name, reply, said] of [
    ["refused", () => answer({ ok: false, msg: "synthetic refusal" }), /^Not archived: synthetic refusal/],
    ["already exists", () => answer({ ok: false, exists: true }), /^Not archived: that Pit ID already exists/],
    ["unreachable", () => Promise.reject(new TypeError("Failed to fetch")), /^CryoPit is not answering\. Nothing typed is lost\./],
  ]) {
    document.querySelectorAll("#toasts .toast").forEach(t => t.remove());
    window.fetch = (u, o) => String(u).includes("/api/archive") ? reply() : realFetch(u, o);
    window.eval("doArchive()");
    await new Promise(r => setTimeout(r, 300));
    const shown = [...document.querySelectorAll("#toasts .toast")].map(t => t.textContent);
    check(!shown.some(t => /^Archiving/.test(t)) &&
          said.test(document.querySelector('#toasts [data-tid="archive"]')?.textContent || ""),
          `${name}: the outcome replaces "Archiving…" (shown: ${JSON.stringify(shown)})`);
  }
  // It may have been archived all the same: it is sent again as the same new pit,
  // also after a reload. The next new pit is another one.
  const kept = window.eval("ask"), sends = []; window.ask = async () => "";
  const tries = async reply => { window.fetch = (u, o) => String(u).includes("/api/archive") ? (sends.push(JSON.parse(o.body)), reply()) : realFetch(u, o);
    await window.eval("doArchive()"); };
  const lost = () => Promise.reject(new TypeError("Failed to fetch"));
  await tries(lost); const drafted = JSON.parse(window.localStorage.getItem("cp-draft"));
  await tries(lost); window.eval("_newSiteId=null;restoreDraft()"); await tries(lost);
  const [a, b, c] = sends.map(p => p.new_site_id);
  check(/^[0-9a-f-]{36}$/.test(a) && a === b && b === c && drafted.new_site_id === a, `a pit whose answer got lost is sent again as the same pit (${[a, b, c]})`);
  const asks = []; window.ask = async q => { asks.push(q.title); return "discard"; };
  await tries(() => Promise.resolve({ ok: sends.length > 4, json: async () => sends.length > 4 ? { ok: true, site_id: a, pit_id: "P", revision_id: "r2" }
    : { ok: false, changed: true, site_id: a, pit_id: "P", revision_id: "r1", msg: "P was archived at 10:42, and this form has changed since." } }));
  check(asks[0] === "Replace the archived version?" && sends[4]?.site_id === a && sends[4].base_revision_id === "r1", `and when it has changed since, CryoPit asks (${asks})`);
  check(window.eval("_newSiteId") === null && window.eval("_loaded_site_id") === a, "from then on it is an archived pit like any other");
  window.ask = kept; window.fetch = realFetch; window.eval("setRecordMode(null,null)");
}

// The Pit ID is an editable box, so Enter, bold and pasted formatting reached
// it, and from there the record's name.
{
  const box = document.getElementById("pitid"), was = box.textContent;
  const sends = (type, init) => { const e = new window.Event(type, { bubbles: true, cancelable: true }); Object.assign(e, init); box.dispatchEvent(e); return e.defaultPrevented; };
  check(sends("keydown", { key: "Enter" }) && !sends("keydown", { key: "a" }), "Enter adds no line to the Pit ID");
  check(sends("beforeinput", { inputType: "formatBold" }) && sends("beforeinput", { inputType: "insertParagraph" }) &&
        !sends("beforeinput", { inputType: "insertText" }), "the Pit ID holds plain text on one line");
  let put = "";
  document.execCommand = (_c, _u, text) => { put = text; return true; };
  check(sends("paste", { clipboardData: { getData: t => t === "text/plain" ? " MY\nPIT  1 " : "<b>MY</b>" } }) && put === "MY PIT 1",
        `a paste brings its words only (${put})`);
  delete document.execCommand;
  box.textContent = was;
}

// A pit is archived in the form, and its copy is sent from Home: there is one
// way for each. Phones have the rest at the foot of the section list.
{
  const bar = [...document.querySelectorAll(".tb-right button.tb-form-only")].map(b => b.id);
  check(bar.join() === "tb-new,tb-progress,archive-btn", `the form's bar has New pit, how complete it is, and Archive (${bar})`);
  const phone = [...document.querySelectorAll(".idx-actions button")].map(b => b.textContent.trim());
  check(phone.join() === "New pit,Print,Light or dark", `a phone's list has what its bar has no room for (${phone})`);
}

// Two clicks on Archive sent it twice.
{
  const realFetch = window.fetch; let sent = 0;
  window.fetch = (u, o) => /api\/archive/.test(String(u)) ? (sent++, new Promise(r => setTimeout(() => r({
    ok: false, status: 400, headers: { get: () => "application/json" }, json: async () => ({ ok: false, msg: "no" }) }), 30))) : realFetch(u, o);
  window.eval("doArchive();doArchive();doArchive()"); await new Promise(r => setTimeout(r, 120));
  check(sent === 1, `three clicks on Archive send once (${sent})`);
  window.fetch = realFetch;
}

// Blocking errors and soft warnings must not look alike: one stops Archive,
// the other is advice. They shared the amber .soft-warn box, so
// "Blocks archive: top (120) exceeds total depth (100)" read as a suggestion.
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent)
                .join("\n").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s*\n\s*/g, "");
  check(/\.warn-block\{[^}]*color:var\(--red\)/.test(css), "blocking lines are red");
  check(/\.warn-soft\{[^}]*color:var\(--amber\)/.test(css), "advisory lines stay amber");
  check(/\.warn-box\.has-block\{/.test(css), "the box itself changes when it holds a blocker");

  // drive a real blocker: a density top above the pit's total depth
  document.getElementById("depth").value = "100";
  const body = document.getElementById("db");
  body.innerHTML = "";
  window.addRow("d");
  const ins = body.querySelectorAll("tr input");
  ins[0].value = "120"; ins[1].value = "90";
  ins[0].dispatchEvent(new window.Event("input", { bubbles: true }));
  if (typeof window.densityWarnings === "function") window.densityWarnings();
  const box = document.getElementById("d-warn");
  check(/Blocks archive/.test(box.innerHTML), "the blocker is reported");
  check(box.querySelector(".warn-block"), "and carries the blocking style");
  check(box.classList.contains("has-block"), "the box is marked as holding a blocker");
  body.innerHTML = "";
}

// One button for the section list, at every width: the top bar's ☰. On a wide
// screen it shrinks the list to its numbers; below 960px it opens the drawer.
// The sidebar has no control of its own (the « row is gone).
{
  const btn = document.getElementById("nav-toggle");
  check(!document.getElementById("idx-collapse") && !document.querySelector(".index button.idx-collapse"),
        "the sidebar has no collapse row");
  check(btn && btn.closest(".topbar") && btn.getAttribute("aria-controls") === "section-index",
        "the top bar's ☰ controls the section list");
  check(!document.body.classList.contains("index-collapsed"), "expanded by default");
  btn.click();
  check(document.body.classList.contains("index-collapsed"), "on a wide screen ☰ collapses it");
  check(btn.getAttribute("aria-expanded") === "false" && /Expand the section list/.test(btn.getAttribute("aria-label")),
        "and reports the state");
  document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "\\", ctrlKey: true, bubbles: true }));
  check(!document.body.classList.contains("index-collapsed"), "Ctrl + \\ does the same");
  window.eval("toggleIndex()");
  check(document.querySelectorAll(".idx-item").length === 11,
        "every section is still reachable while collapsed");
  check(document.querySelectorAll(".idx-pip").length === 10 && !document.getElementById("p10"),
        "completion pips survive the collapse; Profile, which only shows, has none");
  window.eval("toggleIndex()");
  check(!document.body.classList.contains("index-collapsed"), "expands again");

  const realMM = window.matchMedia;
  window.matchMedia = q => ({ matches: /max-width:960px/.test(q), addEventListener() {} });
  window.eval("_syncSectionsButton()");
  check(btn.getAttribute("aria-expanded") === "false" && /Show the section list/.test(btn.getAttribute("aria-label")),
        "below 960px the list is a closed drawer");
  btn.click();
  check(document.body.classList.contains("nav-open") && !document.body.classList.contains("index-collapsed")
        && btn.getAttribute("aria-expanded") === "true", "and ☰ opens the drawer instead of collapsing");
  btn.click();
  check(!document.body.classList.contains("nav-open"), "and closes it");
  window.matchMedia = realMM;
  window.eval("_syncSectionsButton()");
}

// §9 completeness: unanswered is distinct from N, so silence cannot mean
// "nothing was used". Each of the two groups — kit carried, work done — needs
// either a Yes or an explicit "none".
{
  const done = () => window.eval("instChecklistDone()");
  const rows = window.eval("INST").filter(x => !x.g);
  for (let i = 0; i < rows.length; i++) window.eval("setyn")(i, "N");
  document.getElementById("none-inst").checked = false;
  document.getElementById("none-task").checked = false;
  window.eval("onNoneGroup('inst')"); window.eval("onNoneGroup('task')");
  check(!done(), "an untouched checklist is NOT complete");

  window.eval("setyn")(2, "Y");
  check(!done(), "one group answered is not enough");
  document.getElementById("none-task").checked = true; window.eval("onNoneGroup('task')");
  check(done(), "Yes in one group + 'none' in the other completes it");

  window.eval("setyn")(2, "N");
  check(!done(), "removing the only Yes makes that group unanswered again");
  document.getElementById("none-inst").checked = true; window.eval("onNoneGroup('inst')");
  check(done(), "an all-empty pit CAN be complete once both groups are affirmed");

  // the affirmation and a Yes must not be able to contradict each other
  const btn = document.querySelector('table.it[data-group="inst"] .yn button');
  const row = btn.closest("tr"), said = el => el.getAttribute("aria-label");
  check(!document.querySelector(".it thead") && said(btn) === "Yes" && said(btn.nextElementSibling) === "No"
        && said(btn.parentElement) === "Digital LWC used" && said(row.querySelector(".sn")) === "Digital LWC serial number",
        "the checklist needs no headings: each answer and serial number says what it is");
  check(btn.disabled, "ticking 'none' locks that group's rows");
  const p = window.collect();
  check(p.meta.no_instruments === true && p.meta.no_tasks === true,
        "both affirmations reach the payload");
  check(p.instruments.every(i => i.used !== "Y"),
        "and no instrument is left marked Yes underneath");

  // round-trip
  document.getElementById("none-inst").checked = false;
  document.getElementById("none-task").checked = false;
  window.eval("onNoneGroup('inst')"); window.eval("onNoneGroup('task')");
  window.populate(JSON.parse(JSON.stringify(p)));
  check(document.getElementById("none-inst").checked &&
        document.getElementById("none-task").checked,
        "affirmations survive a save/load round-trip");
  check(document.querySelector('table.it[data-group="inst"] .yn button').disabled,
        "and the lock is reapplied on load");

  document.getElementById("none-inst").checked = false;
  document.getElementById("none-task").checked = false;
  window.eval("onNoneGroup('inst')"); window.eval("onNoneGroup('task')");
}

// A warning should sit on screen as insistently as an error until it is fixed.
{
  const css = [...document.querySelectorAll("style")].map(s => s.textContent)
                .join("\n").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s*\n\s*/g, "");
  check(/\.warn-box,\.soft-warn\{[^}]*background:/.test(css) && /\.warn-box\.has-block\{[^}]*background:/.test(css),
        "a box holding warnings is tinted, like an error box");
}

// Completion must reflect DATA, not the existence of a row, and the
// denominator must reflect what THIS pit declares it needs.
{
  document.getElementById("tb").innerHTML = "";
  window.eval("tick()");
  const green = id => document.getElementById(id).classList.contains("done");
  window.addRow("t");
  window.eval("tick()");
  check(!green("p4"), "an empty row does not turn the section green");
  const ins = document.querySelectorAll("#tb tr input");
  ins[0].value = "100"; ins[1].value = "-8";
  window.eval("tick()");
  check(green("p4"), "typing the measurement does");

  const lbl = () => document.getElementById("cl-lbl").textContent;
  const ids = window.eval("INST").filter(x => !x.g).map(x => x.n);
  const base = +lbl().match(/of (\d+)/)[1];
  window.eval("setyn")(ids.indexOf("Digital LWC"), "Y"); window.eval("tick()");
  check(+lbl().match(/of (\d+)/)[1] === base + 1, "declaring an LWC instrument adds LWC to the denominator");
  window.eval("setyn")(ids.indexOf("SSA / NIR Box"), "Y"); window.eval("tick()");
  check(+lbl().match(/of (\d+)/)[1] === base + 2, "declaring the SSA box adds SSA");
  window.eval("setyn")(ids.indexOf("Digital LWC"), "N");
  window.eval("setyn")(ids.indexOf("SSA / NIR Box"), "N"); window.eval("tick()");
  check(+lbl().match(/of (\d+)/)[1] === base,
        "a pit that declares neither is not marked down for omitting them");
  document.getElementById("tb").innerHTML = "";
  window.eval("tick()");
}

// Section headers carry status, and keep carrying it while collapsed — the
// header is the only part of a folded section that remains on screen.
{
  const glyph = id => document.querySelector("#" + id + " .sec-status");
  document.getElementById("depth").value = "100";
  document.getElementById("db").innerHTML = "";
  window.addRow("d");
  const di = document.querySelectorAll("#db tr input");
  di[0].value = "120"; di[1].value = "90"; di[2].value = "250";   // top above total depth
  di[0].dispatchEvent(new window.Event("input", { bubbles: true }));
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
  check(glyph("s5") && glyph("s5").textContent === "✖", "a blocking section shows ✖");
  check(glyph("s5").classList.contains("is-block"), "styled as a blocker");
  check(/blocks archive/.test(glyph("s5").getAttribute("aria-label") || ""),
        "and says so to a screen reader, not by colour alone");
  check(document.getElementById("p5").classList.contains("block"),
        "the sidebar pip agrees with the header");

  document.getElementById("s5").classList.add("collapsed");
  check(!!document.querySelector("#s5 .sec-hd .sec-status"),
        "the glyph survives a collapse (the whole point of putting it here)");
  document.getElementById("s5").classList.remove("collapsed");
  document.getElementById("db").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// The checklist is the "what's left" panel: it must count §9, name the section
// to go to, sort in form order, and mark a section that BLOCKS archive
// differently from one that is merely unfilled.
{
  const lbl = () => document.getElementById("cl-lbl").textContent;
  const ids = window.eval("INST").filter(x => !x.g).map(x => x.n);
  ["inst", "task"].forEach(g => {
    const cb = document.getElementById("none-" + g);
    if (cb) { cb.checked = false; window.eval(`onNoneGroup('${g}')`); }
  });
  for (let i = 0; i < ids.length; i++) window.eval("setyn")(i, "N");
  window.eval("tick()");
  check(/of 7 recorded/.test(lbl()),
        `a pit has 7 things to record, who and where aside (got ${JSON.stringify(lbl())})`);
  window.eval("setyn")(ids.indexOf("Digital LWC"), "Y"); window.eval("tick()");
  check(/of 8 recorded/.test(lbl()), "declaring LWC makes it 8");
  window.eval("setyn")(ids.indexOf("SSA / NIR Box"), "Y"); window.eval("tick()");
  check(/of 9 recorded/.test(lbl()), "declaring SSA too makes it 9");

  const rows = [...document.querySelectorAll("#cl-items .ci")];
  check(rows.length === 9, "every counted item has a row");
  check(rows.every(r => r.tagName === "BUTTON" && r.dataset.t),
        "each row is a button that navigates to its section");
  const nums = rows.map(r => r.querySelector(".cl-num").textContent);
  check(nums.join(",") === [...nums].sort().join(","),
        `rows are in form order (got ${nums.join(",")})`);
  check(rows.some(r => /Instruments & tasks/.test(r.textContent)),
        "§9 appears in the list now that it counts");

  // an item can hold data AND block the archive — red must win over green
  document.getElementById("depth").value = "100";
  document.getElementById("db").innerHTML = "";
  window.addRow("d");
  const di = document.querySelectorAll("#db tr input");
  di[0].value = "120"; di[1].value = "90"; di[2].value = "250";
  di[0].dispatchEvent(new window.Event("input", { bubbles: true }));
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
  const dRow = [...document.querySelectorAll("#cl-items .ci")]
    .find(r => /Density/.test(r.textContent));
  check(dRow && dRow.querySelector(".cd.bad"),
        "a blocking section is marked bad in the checklist, not ticked");
  document.getElementById("db").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  for (let i = 0; i < ids.length; i++) window.eval("setyn")(i, "N");
  window.eval("tick()");
}

// The status glyph must track validation IMMEDIATELY, in both directions.
// It used to be painted by tick(), which reads the warning boxes — but those
// were recomputed 300 ms later by densityWarnings() via scheduleMini(), so a
// tick() saw the state from BEFORE the keystroke that triggered it. A new error
// appeared only on the next unrelated edit, and a corrected one stayed red.
{
  const g = () => {
    const e = document.querySelector("#s5 .sec-status");
    return e ? e.textContent : "(none)";
  };
  const type = (el, v) => {
    el.value = v;
    el.dispatchEvent(new window.Event("input", { bubbles: true }));
  };
  document.getElementById("depth").value = "100";
  document.getElementById("db").innerHTML = "";
  window.addRow("d");
  const di = document.querySelectorAll("#db tr input");
  type(di[1], "90"); type(di[2], "250");

  type(di[0], "120");                       // top above the pit's total depth
  check(g() === "✖", `blocker shows at once, with no debounce (got ${JSON.stringify(g())})`);
  type(di[0], "95");                        // valid
  check(g() !== "✖", "and clears at once when corrected");
  type(di[0], "150");
  check(g() === "✖", "reappears when broken again");
  type(di[0], "99");
  check(g() !== "✖", "and clears again — not a one-shot");

  // placement: it describes the section, so it sits with the name, not with
  // the controls
  // The title may be wrapped (.sec-heading surrounds the title and
  // its subtitle), so this asks WHERE the glyph sits relative to the naming
  // block rather than assuming the title is a direct child. The intent is
  // unchanged: the glyph describes the section, so it belongs with the name and
  // ahead of the controls.
  const hd = document.querySelector("#s5 .sec-hd");
  const kids = [...hd.children];
  const names = kids.map(c => c.className.split(" ")[0]);
  const namingBlock = kids.findIndex(c => c.querySelector(".sec-title") ||
                                          c.classList.contains("sec-title"));
  check(namingBlock !== -1, `the header names the section (got ${names.join(" | ")})`);
  check(names.indexOf("sec-status") === namingBlock + 1,
        `glyph sits directly after the title (got ${names.join(" | ")})`);
  // Sort and the column switches live in the table footer now, not here: in
  // the header they stacked over the title on a phone.
  check(!hd.querySelector("button"),
        `and the header holds no buttons (got ${names.join(" | ")})`);
  check(!!document.querySelector("#s5 .table-actions .tbl-act"),
        "density's Sort sits in its table footer");

  document.getElementById("db").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// BATCH 2 — per-layer photos and the evidence-driven checklist.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const F = n => new window.File([new Uint8Array([1, 2, 3])], n, { type: "image/jpeg" });
  const ids = window.eval("INST").filter(x => !x.g).map(x => x.n);
  const q = window.eval("_pendingAttach");
  q.sheet.length = 0; q.pitwall.length = 0; q.stratigraphy.length = 0;
  window.eval("_attachInfo").counts = {};
  // PRECONDITION. An earlier block sets every checklist row to N, and a row
  // marked N now closes its own photo input and the §7 cameras with it. That
  // used to have no effect here, so this block inherited the state without
  // noticing. Say what it needs instead of depending on test order.
  window.eval("setyn")(ids.indexOf("Stratigraphy pictures"), "Y");
  window.eval("setyn")(ids.indexOf("Pit pictures"), "Y");
  window.eval("refreshAttachUI()");
  document.getElementById("sb").innerHTML = "";
  window.addRow("s"); window.addRow("s");
  const rows = [...document.querySelectorAll("#sb tr")];
  const cam = tr => tr.querySelector(".cam");

  check(!!cam(rows[0]), "each layer row has a camera button");
  check(cam(rows[0]).disabled, "disabled until the layer has depths — the interval IS the link");
  let i0 = rows[0].querySelectorAll("input[type=number]");
  type(i0[0], "100"); type(i0[1], "62");
  check(!cam(rows[0]).disabled, "enabled once top and bottom are entered");
  check(/100–62 cm/.test(cam(rows[0]).title), "and names the interval it will file under");

  let i1 = rows[1].querySelectorAll("input[type=number]");
  type(i1[0], "62"); type(i1[1], "45");

  const inp = document.getElementById("att-strat");
  window.eval("pickLayerPhotos")(cam(rows[0]));
  Object.defineProperty(inp, "files", { value: [F("a.jpg"), F("b.jpg")], configurable: true });
  await window.eval("uploadAttachment")("att-strat", "stratigraphy");
  window.eval("pickLayerPhotos")(cam(rows[1]));
  Object.defineProperty(inp, "files", { value: [F("c.jpg")], configurable: true });
  await window.eval("uploadAttachment")("att-strat", "stratigraphy");

  const keys = q.stratigraphy.map(x => x.key);
  check(keys.join(",") === "100 62,100 62,62 45",
        `each photo carries the layer it was attached from (got ${keys.join(",")})`);
  check(q.stratigraphy.every(x => x.file.name && x.chosen instanceof window.File),
        "the queue holds {file, top, bottom}, not bare Files");
  window.eval("refreshLayerCams()");
  check(cam(rows[0]).querySelector(".cam-n").textContent === "2" &&
        cam(rows[1]).querySelector(".cam-n").textContent === "1",
        "per-layer counts show on the rows they belong to");

  // evidence forces the checklist row and locks it
  window.eval("syncChecklistFromEvidence()");
  const si = ids.indexOf("Stratigraphy pictures");
  check(document.getElementById("yy" + si).classList.contains("on"),
        "attaching layer photos forces 'Stratigraphy pictures' to Yes");
  check(document.getElementById("yn" + si).disabled,
        "and locks it — you cannot claim none while photos are attached");
  check(document.getElementById("none-task").disabled,
        "'No tasks done' is unavailable while photos exist");

  // ...and the reverse direction closes the door instead of flipping anything
  q.stratigraphy.length = 0; q.pitwall.length = 0;
  window.eval("syncChecklistFromEvidence()");
  check(!document.getElementById("yn" + si).disabled, "removing the photos unlocks the row again");
  check(!document.getElementById("none-task").disabled, "and re-enables 'No tasks done'");
  document.getElementById("none-task").checked = true;
  window.eval("onNoneGroup('task')");
  window.eval("refreshLayerCams()");
  check(cam(rows[0]).disabled, "with 'No tasks done' ticked the cameras are closed");
  check(/No tasks done/.test(cam(rows[0]).title), "and say why");
  document.getElementById("none-task").checked = false;
  // retract=true is what the checkbox's own onchange passes when a PERSON
  // unticks it; without it the rows stay on the N that ticking set, and an N
  // row now closes its own cameras. The no-argument form is populate()'s path.
  window.eval("onNoneGroup('task', true)");
  window.eval("refreshLayerCams()");
  check(!cam(rows[0]).disabled, "unticking reopens them");

  // SSA is 1:1 with its checklist row; LWC is not, so LWC only warns
  document.getElementById("ssab").innerHTML = "";
  window.addRow("sa");
  const sa = document.querySelectorAll("#ssab tr input");
  const ssi = ids.indexOf("SSA / NIR Box");
  type(sa[0], "80");
  window.eval("syncChecklistFromEvidence()");
  check(!document.getElementById("yn" + ssi).disabled,
        "a height alone is not an SSA measurement, so it forces nothing");
  type(sa[3], "23.8");
  window.eval("syncChecklistFromEvidence()");
  check(document.getElementById("yy" + ssi).classList.contains("on"),
        "SSA measurements force 'SSA / NIR Box' to Yes");
  check(document.getElementById("yn" + ssi).disabled, "and lock it");

  document.getElementById("lb").innerHTML = "";
  window.addRow("l");
  const li = document.querySelectorAll("#lb tr input");
  type(li[0], "100"); type(li[1], "90");
  if (window.densityWarnings) window.densityWarnings();
  const lw = document.getElementById("l-warn");
  check(lw.style.display === "none", "an interval with no permittivity is not a reading: no instrument warning");
  type(li[2], "3.2");
  if (window.densityWarnings) window.densityWarnings();
  check(lw && lw.style.display !== "none", "LWC readings with no declared instrument warn");
  check(/no sensor is given/.test(lw.textContent), "and say what is inconsistent");
  window.eval("setyn")(ids.indexOf("Digital LWC"), "Y");
  if (window.densityWarnings) window.densityWarnings();
  check(!/no LWC instrument/.test(lw.textContent),
        "declaring an instrument clears the instrument warning");
  check(!document.getElementById("yn" + ids.indexOf("Digital LWC")).disabled,
        "LWC is never forced — the form does not say WHICH instrument was used");

  document.getElementById("sb").innerHTML = "";
  document.getElementById("ssab").innerHTML = "";
  document.getElementById("lb").innerHTML = "";
  window.eval("tick()");
}

// §4 had no live validation at all — every other measurement section had a
// warning box and temperature did not, so a height outside the pit was
// accepted silently on screen and only refused when Archive was pressed.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const g = () => { const e = document.querySelector("#s4 .sec-status"); return e ? e.textContent : ""; };
  const box = () => document.getElementById("t-warn");
  check(!!box(), "§4 has a warning box like its neighbours");
  document.getElementById("depth").value = "100";
  document.getElementById("tb").innerHTML = "";
  window.addRow("t");
  const ti = document.querySelectorAll("#tb tr input");

  type(ti[0], "150"); type(ti[1], "-8");
  check(g() === "✖", "a height beyond total depth blocks, and shows at once");
  check(/Temperature height 150 cm is more than 10 cm above the 100 cm snow surface/.test(box().textContent),
        "the live message says how far above the surface is too far");
  type(ti[0], "105");
  check(g() === "⚠" && /height 105 cm is above the 100 cm snow surface\. Check the reading\./.test(box().textContent),
        "up to 10 cm above the surface warns rather than blocks (uneven surface)");
  type(ti[0], "80");
  check(g() !== "✖", "correcting it clears immediately");

  type(ti[1], "5");
  check(g() === "⚠", "an above-freezing temperature warns rather than blocks");
  check(/above freezing/.test(box().textContent), "and explains why");
  type(ti[1], "-3");
  // Assert the above-freezing message is gone, rather than the section glyph
  // being empty. The glyph was a proxy that any other §4 warning would trip —
  // and one legitimately does here: a lone reading at 80 cm in a 100 cm pit
  // spans neither the surface nor the ground, so the coverage check fires.
  check(!/above freezing/.test(box().textContent), "and clears when fixed");
  check(g() !== "✖", "without turning into a blocker");

  document.getElementById("tb").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// Unticking "No instruments used" RETRACTS the claim, so rows return to
// unanswered. Leaving them lit on N would silently convert one click into
// fifteen explicit "not used" answers — exactly what the neither-lit default
// exists to prevent. But populate() calls the same function to reapply the
// lock after loading a pit, and must NOT wipe what it just restored.
{
  const ids = window.eval("INST").filter(x => !x.g).map(x => x.n);
  const lit = i => document.getElementById("yy" + i).classList.contains("on") ||
                   document.getElementById("yn" + i).classList.contains("on");
  const cb = document.getElementById("none-inst");
  for (let i = 0; i < ids.length; i++) {
    document.getElementById("yy" + i).classList.remove("on");
    document.getElementById("yn" + i).classList.remove("on");
  }
  check(!lit(0), "rows start unanswered");
  cb.checked = true; window.eval("onNoneGroup('inst', false)");
  check(document.getElementById("yn0").classList.contains("on"), "ticking sets the group to N");
  check(document.getElementById("yy0").disabled, "and locks it");
  cb.checked = false; window.eval("onNoneGroup('inst', true)");
  check(!lit(0), "unticking returns rows to UNANSWERED, not a chosen N");
  check(!document.getElementById("yy0").disabled, "and unlocks them");

  // the programmatic path (populate) must leave restored values alone
  window.eval("setyn")(2, "Y");
  window.eval("onNoneGroup('inst', false)");   // no retract flag — the populate path
  check(document.getElementById("yy2").classList.contains("on"),
        "reapplying the lock without retracting preserves restored answers");
  window.eval("setyn")(2, "N");
}

// What a pit holds is all that shows: nothing of the last one is left behind.
{
  const el = id => document.getElementById(id), was = window.eval("JSON.stringify(collect())");
  const blank = JSON.parse(window.eval("JSON.stringify(_blankForm)"));
  window.populate({ ...blank, ground: { ...blank.ground, swe_samples: [{ sample: "A", depth: 12, swe: 18, density: 150 }, { sample: "C", depth: 9, swe: 20, density: 222 }] } });
  check(window.collect().ground.swe_samples.length === 2, "a pit's interval board samples are filled in");
  window.populate(blank);
  check(window.collect().ground.swe_samples.length === 0, "and are gone in the next pit, which has none");

  // the board's worked-out cell is the one that follows a correction
  const type = (k, v) => { el(`ib-${k}-a`).value = v; window.eval(`ibSolve('a','${k}')`); };
  const board = () => ["d", "s", "r"].map(k => el(`ib-${k}-a`).value).join("/");
  type("d", "12"); type("s", "18"); type("d", "10");
  check(board() === "10/18/180", `a corrected depth keeps the SWE that was weighed (got ${board()})`);
  type("s", "");
  check(board() === "10//", `clearing a reading clears what came from it (got ${board()})`);
  window.populate({ ...blank, ground: { ...blank.ground, swe_samples: [{ sample: "A", depth: 12, swe: 18, density: 150 }] } });
  type("d", "10");
  check(board() === "10/18/180", `the same in a reopened pit (got ${board()})`);
  window.populate(blank);

  // a layer's open photo list is a row of the table, and no layer
  const tr = window.addRow("s", false), ins = tr.querySelectorAll("input");
  ins[0].value = 40; ins[1].value = 30; tr.querySelector("select").value = "DH";
  const only = window.addRow("s", false); only.querySelector("select").value = "FC";
  const list = document.createElement("tr"); list.className = "lp-row"; list.innerHTML = "<td colspan='12'>photo</td>"; tr.after(list);
  const got = window.collect().stratigraphy;
  check(got.length === 2 && got[0].gtype === "DH", "an open photo list does not stop the form being read");
  check(got[1].gtype === "FC", "a layer with only its grain type chosen is kept");
  window.sortRows("s");
  check(!document.querySelector("#sb .lp-row") && document.querySelectorAll("#sb tr").length === 2, "sorting closes the list");

  // an outcome that arrives while "Archiving…" fades stays
  const fade = window.setTimeout, timers = [];
  window.setTimeout = (f, ms) => { timers.push({ f, ms }); return timers.length; };
  const clear = window.clearTimeout; window.clearTimeout = id => { if (timers[id - 1]) timers[id - 1].f = () => {}; };
  window.toast("working", "", { id: "z" }); timers[0].f();                       // starts to fade
  window.toast("done", "ok", { id: "z" }); timers.filter(t => t.ms === 350).forEach(t => t.f());
  check(/done/.test(el("toasts").textContent), "a message replaced while it fades is not taken away");
  timers.length = 0; window.toast("still working", "", { id: "y", stay: true });
  check(!timers.length, "and work in progress stays until its outcome");
  window.setTimeout = fade; window.clearTimeout = clear; el("toasts").innerHTML = "";

  // pasting says what did not fit
  el("tb").innerHTML = ""; const cell = window.addRow("t", false).querySelector("input");
  window.pasteTable(el("tb"), cell, Array.from({ length: 503 }, (_, i) => `${600 - i}\t-2`).join("\n"));
  check(document.querySelectorAll("#tb tr").length === 500 && /3 more did not fit/.test(el("toasts").textContent), "a paste over 500 rows says how many were left out");
  el("toasts").innerHTML = "";

  // a tab clears only its own draft
  window.localStorage.setItem("cp-draft", '{"meta":{"site":"other tab"}}');
  window.eval("_myDraft=null;clearDraft()");
  check(window.localStorage.getItem("cp-draft"), "another tab's draft is left alone");
  window.localStorage.removeItem("cp-draft");
  window.populate(JSON.parse(was));
}

// Layer density is all-or-nothing: rhoA, rhoB and a computed mean appear
// together. It is a genuinely separate measurement from the §5 interval
// profile — which is why it lives behind a toggle — so it gets the same
// duplicate-reading treatment, or none at all.
{
  document.getElementById("sb").innerHTML = "";
  window.eval("setLayerDensity")(false);
  window.addRow("s");
  const tr = () => document.querySelector("#sb tr");
  check(tr().querySelectorAll(".s-den").length === 0, "toggle off: no density cells");
  window.eval("setLayerDensity")(true);
  check(tr().querySelectorAll(".s-den").length === 3, "toggle on: exactly three");
  check([...document.querySelectorAll(".s-den-th")].map(t => t.textContent).join("/") === "ρA (kg/m³)/ρB (kg/m³)/ρ avg (kg/m³)",
        "and three headers to match");

  // a row added AFTER the toggle must match one added before it
  window.addRow("s");
  const rows = [...document.querySelectorAll("#sb tr")];
  check(rows[1].querySelectorAll(".s-den").length === 3,
        "a row created while the toggle is on gets the same three cells");

  const c = rows[0].querySelectorAll(".s-den input");
  c[0].value = "240"; window.eval("calcLayerAvg")(c[0]);
  check(c[2].value === "240", "one reading: the mean is that reading");
  c[1].value = "260"; window.eval("calcLayerAvg")(c[1]);
  check(c[2].value === "250", "two readings: the mean of both");
  c[1].value = "261"; window.eval("calcLayerAvg")(c[1]);
  check(c[2].value === "250.5", "a mean between whole numbers is not rounded up");
  c[1].value = "260"; window.eval("calcLayerAvg")(c[1]);
  c[0].value = "0"; window.eval("calcLayerAvg")(c[0]);
  check(c[2].value === "260", "a zero is not a density and never drags the mean down");
  c[0].value = "240"; window.eval("calcLayerAvg")(c[0]);
  check(rows[0].querySelectorAll(".s-den input")[2].readOnly, "the mean is not typeable");

  // round-trip, including the comments column which shifts by three
  const i = rows[0].querySelectorAll("input");
  i[0].value = "100"; i[1].value = "62"; i[8].value = "crust";
  const got = window.collect().stratigraphy[0];
  check(got.layer_density_a === 240 && got.layer_density_b === 260 && got.layer_density === 250,
        "collect() carries A, B and the mean");
  check(got.comments === "crust", "and the comments column is still read from the right cell");
  i[5].value = "251.1"; i[6].value = "252"; window.eval("calcLayerAvg")(i[5]);
  check(i[7].value === "251.6" && window.collect().stratigraphy[0].layer_density === (251.1 + 252) / 2,
        "SWE is worked out from the mean itself, not from the rounded one shown");

  // and back: a reopened layer shows A, B and their mean
  window.populate({ meta: {}, weather: {}, ground: {}, temperature: [], density: [],
    lwc: [], ssa: [], instruments: [], ssa_calibration: {},
    stratigraphy: [{ top: 100, bottom: 62, layer_density_a: 270, layer_density_b: null,
                     layer_density: 270, gtype: "RG", hardness: "1F", wetness: "D",
                     comments: "crust" }] });
  const c2 = document.querySelector("#sb tr").querySelectorAll(".s-den input");
  check(c2[0].value === "270" && c2[1].value === "" && c2[2].value === "270",
        "a reopened layer shows its readings, with the mean following");
  document.getElementById("sb").innerHTML = "";
  window.eval("setLayerDensity")(false);
  window.eval("tick()");
}

// Every interval table has blocking geometry rules that the SERVER enforces
// (repository.py refuses an inverted stratigraphy layer outright). liveBoundsMark
// reddened the inputs for density, LWC and stratigraphy alike, but only pushed a
// MESSAGE for density — so an inverted §7 layer showed red cells while the header
// glyph stayed ✓, the checklist stayed green, and the only real symptom was
// Archive refusing at the very end.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const glyph = id => { const e = document.querySelector("#" + id + " .sec-status"); return e ? e.textContent : ""; };
  const clRow = re => [...document.querySelectorAll("#cl-items .ci")].find(x => re.test(x.textContent));

  document.getElementById("depth").value = "50";
  document.getElementById("sb").innerHTML = "";
  window.addRow("s");
  const si = document.querySelectorAll("#sb tr input");
  type(si[0], "120"); type(si[1], "130");        // inverted AND beyond total depth
  check(glyph("s7") === "✖", "an inverted stratigraphy layer blocks §7");
  const sbox = document.getElementById("s-warn");
  check(/Stratigraphy layer 120–130 cm needs a top greater than the bottom/.test(sbox.textContent),
        "and says so in §7's own box, in the server's wording");
  check(/Stratigraphy layer 120–130 cm starts more than 10 cm above the 50 cm snow surface/.test(sbox.textContent),
        "both rules are reported, not just the first");
  const row = clRow(/Stratigraphy/);
  check(row && row.querySelector(".cd.bad"),
        "the §12 checklist marks it bad instead of green");

  type(si[0], "40"); type(si[1], "20");
  window.eval("tick()");
  check(glyph("s7") !== "✖", "correcting it clears the glyph");
  check(!clRow(/Stratigraphy/).querySelector(".cd.bad"), "and the checklist row");

  // LWC has the same geometry rules and was equally silent
  document.getElementById("lb").innerHTML = "";
  window.addRow("l");
  const li = document.querySelectorAll("#lb tr input");
  type(li[0], "10"); type(li[1], "90");
  check(glyph("s6") === "✖", "an inverted LWC interval blocks §6");
  check(/LWC interval 10–90 cm needs a top greater than the bottom/.test(document.getElementById("l-warn").textContent),
        "with its own message");

  document.getElementById("sb").innerHTML = "";
  document.getElementById("lb").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// The per-layer count must appear the moment photos are picked. It was
// repainted by the tbody input listener and by the post-upload flush, but not
// by selection itself — so the badge stayed blank until you typed into the
// NEXT layer, which reads as lag rather than a missing call.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const F = n => new window.File([new Uint8Array([1, 2, 3])], n, { type: "image/jpeg" });
  const q = window.eval("_pendingAttach");
  q.stratigraphy.length = 0;
  document.getElementById("sb").innerHTML = "";
  window.addRow("s");
  const tr = document.querySelector("#sb tr");
  const i = tr.querySelectorAll("input[type=number]");
  type(i[0], "100"); type(i[1], "62");
  const badge = () => tr.querySelector(".cam-n").textContent;
  check(badge() === "", "no badge before anything is attached");

  const inp = document.getElementById("att-strat");
  window.eval("pickLayerPhotos")(tr.querySelector(".cam"));
  Object.defineProperty(inp, "files", { value: [F("a.jpg"), F("b.jpg")], configurable: true });
  await window.eval("uploadAttachment")("att-strat", "stratigraphy");
  check(badge() === "2", `count shows immediately on selection (got ${JSON.stringify(badge())})`);

  window.eval("pickLayerPhotos")(tr.querySelector(".cam"));
  Object.defineProperty(inp, "files", { value: [F("c.jpg")], configurable: true });
  await window.eval("uploadAttachment")("att-strat", "stratigraphy");
  check(badge() === "3", "and accumulates without needing another keystroke");
  check(tr.querySelector(".cam").classList.contains("has"),
        "the button itself shows it is carrying photos");

  q.stratigraphy.length = 0;
  document.getElementById("sb").innerHTML = "";
  window.eval("refreshAttachUI()");
  window.eval("tick()");
}

// Temperature is the ONE table where a negative height is legitimate: the
// profile runs down the pack and a crew may take a single ground reading below
// the snow-ground interface. Every other table measures snow and cannot.
// Rows are named by height and reading, one line per rule, and a cell is
// coloured exactly when a line says why.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const glyph = () => { const e = document.querySelector("#s4 .sec-status"); return e ? e.textContent : ""; };
  const txt = () => document.getElementById("t-warn").textContent;
  const lines = () => [...document.querySelectorAll("#t-warn span")].map(x => x.textContent);
  // this page has no Location or Pit ID, so look at temperature's own refusals
  const gate = () => window.validate().e.filter(e => /°C|Temperature/.test(e));
  document.getElementById("depth").value = "40";
  // [height, reading] rows; a surface and a ground row keep coverage quiet
  const rows = (...rs) => {
    document.getElementById("tb").innerHTML = "";
    for (const [h, t] of rs) {
      window.addRow("t");
      const i = document.querySelectorAll("#tb tr:last-child input");
      type(i[0], h); type(i[1], t);
    }
    return [...document.querySelectorAll("#tb tr")].map(tr => tr.querySelectorAll("input"));
  };
  const set = (h, t) => rows(["40", "-8"], [h, t], ["0", "-1"])[1];

  set("20", "-8");   check(lines().length === 0, "a normal reading is clean");
  let c = set("-10", "-0.5");
  check(lines().length === 0 && !c[0].classList.contains("inp-warn"),
        "a soil reading at -10 cm is a real measurement: nothing raised, cell not amber");
  check(/soil reading is a negative height/.test(document.querySelector("#s4 th").title),
        "the height column says how to record one");
  c = set("-25", "-1");
  check(glyph() === "✖" && c[0].classList.contains("inp-bad"), "below -10 cm is a typo, and the cell is red");
  check(lines().includes("✖ Blocks archive: Temperature height -25 cm is more than 10 cm below the ground"),
        `the height is named by its value, and says what is wrong in words (got ${JSON.stringify(lines())})`);

  // each reading: is the cell coloured, and is there a line saying why?
  for (const [t, want] of [["-50", "block"], ["-40.1", "block"], ["-40", "warn"], ["-30", "warn"],
                           ["-25", ""], ["-1", ""], ["0", ""], ["0.05", ""], ["0.5", ""], ["1", ""],
                           ["1.5", "warn"], ["10", "warn"], ["10.1", "block"], ["1000", "block"]]) {
    c = set("20", t);
    const cell = c[1].classList.contains("inp-bad") ? "block" : c[1].classList.contains("inp-warn") ? "warn" : "";
    const said = lines().some(l => l.startsWith("✖")) ? "block" : lines().some(l => l.startsWith("⚠")) ? "warn" : "";
    const g = ({ "✖": "block", "⚠": "warn" })[glyph()] || "";
    check(cell === want && said === want && g === want,
          `${t} °C: cell ${cell || "plain"}, message ${said || "none"}, header ${g || "plain"} (want ${want || "neither"})`);
  }
  set("20", "0.5");
  check(gate().length === 0, "0.5 °C in wet snow archives: instruments read either side of zero");
  set("20", "1.5");
  check(lines().includes("⚠ +1.5 °C at 20 cm is above freezing. Check the reading."),
        `a warm reading carries its sign and its height (got ${JSON.stringify(lines())})`);
  set("20", "-30");
  check(lines().includes("⚠ -30 °C at 20 cm is unusually cold for snow. Check the reading."),
        "a very cold one says so");
  set("20", "1000");
  check(lines().includes("✖ Blocks archive: +1000 °C at 20 cm is above any plausible snow temperature"),
        "+1000 °C blocks with a named line");
  check(gate().includes("+1000 °C at 20 cm is above any plausible snow temperature"),
        "and Archive refuses with the same words");
  set("20", "-45");
  check(gate().includes("-45 °C at 20 cm is below any plausible snow temperature"),
        "-45 °C too");

  // a dropped minus sign down the profile: one line, not one per row
  rows(["40", "3"], ["30", "2.5"], ["20", "-4"], ["0", "1.2"]);
  check(lines().filter(l => /above freezing/.test(l)).length === 1 &&
        lines().includes("⚠ +3 °C at 40 cm, +2.5 °C at 30 cm and +1.2 °C at 0 cm are above freezing. Check the readings."),
        `warm readings are grouped into one line (got ${JSON.stringify(lines())})`);
  rows(...[40, 35, 30, 25, 20, 15, 10, 5].map(h => [String(h), "20"]), ["0", "-1"]);
  check(lines().includes("✖ Blocks archive: +20 °C at 40 cm, +20 °C at 35 cm, +20 °C at 30 cm, +20 °C at 25 cm, "
                         + "+20 °C at 20 cm, +20 °C at 15 cm and 2 more are above any plausible snow temperature"),
        `a long list names six, then counts (got ${JSON.stringify(lines())})`);
  rows(["55", "-1"], ["60", "-2"], ["0", "-1"]);
  check(lines().includes("✖ Blocks archive: Temperature heights 55, 60 cm are more than 10 cm above the 40 cm snow surface"),
        `heights are grouped the same way (got ${JSON.stringify(lines())})`);
  document.getElementById("tb").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// §5–§7 name intervals as the table shows them, one line per rule, and colour a
// cell exactly when a line says why, as §4 does.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const lines = id => [...document.querySelectorAll(`#${id} span`)].map(x => x.textContent);
  document.getElementById("depth").value = "100";
  const body = document.getElementById("db");
  body.innerHTML = "";
  const rows = [[100, 90, 30], [90, 80, 300], [80, 70, 1000], [70, 60, 20]].map(([t, b, a]) => {
    window.addRow("d", false);
    const i = body.lastElementChild.querySelectorAll("input[type=number]");
    type(i[0], String(t)); type(i[1], String(b)); type(i[2], String(a));
    return i;
  });
  const cell = i => i.classList.contains("inp-bad") ? "red" : i.classList.contains("inp-warn") ? "amber" : "plain";
  check(rows.map(i => cell(i[2])).join() === "amber,plain,red,amber",
        `density cells: unusual amber, impossible red, normal plain (got ${rows.map(i => cell(i[2])).join()})`);
  check(lines("d-warn").includes("✖ Blocks archive: Density 1000 kg/m³ in profile A at 80–70 cm is outside 1–917 kg/m³ (ice is 917)"),
        `an impossible density is named by value, profile and interval (got ${JSON.stringify(lines("d-warn"))})`);
  check(lines("d-warn").includes("⚠ Densities 30 kg/m³ in profile A at 100–90 cm and 20 kg/m³ in profile A at 70–60 cm are "
                                 + "unusual for snow (typical 50–700 kg/m³; ice layers reach 917). Check the readings."),
        "two unusual densities are one line");
  type(rows[2][2], "320"); type(rows[0][2], "310"); type(rows[3][2], "330");
  check(rows.every(i => cell(i[2]) === "plain") && !lines("d-warn").some(l => /kg\/m³/.test(l)),
        "corrected, the cells and the lines clear together");
  body.innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// An interval with no reading is quiet: it is what "Fill every" makes, and it
// is left out at Archive. A reading whose interval lacks a top or a bottom
// warns, once per table, naming the intervals as the table shows them.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const dtxt = () => document.getElementById("d-warn").textContent;
  const glyph = () => { const e = document.querySelector("#s5 .sec-status"); return e ? e.textContent : ""; };
  document.getElementById("depth").value = "30";
  document.getElementById("db").innerHTML = "";
  window.autofillDensity();
  check(document.getElementById("d-warn").style.display === "none" && glyph() === ""
        && !document.querySelector("#db tr.row-warn") && !document.getElementById("p5").classList.contains("warn"),
        "filled intervals with no readings raise nothing: no box, no ⚠, no marked rows");
  check(!document.getElementById("p5").classList.contains("done"), "and the section is not complete");

  document.getElementById("depth").value = "100";
  document.getElementById("db").innerHTML = "";
  window.addRow("d"); window.addRow("d");
  const r = [...document.querySelectorAll("#db tr")];
  type(r[0].querySelectorAll("input")[2], "250");
  type(r[1].querySelectorAll("input")[0], "90"); type(r[1].querySelectorAll("input")[2], "300");
  check(/intervals \?–\?, 90–\? cm need a top and a bottom/.test(dtxt()),
        `one line naming both by what the table shows (got ${JSON.stringify(dtxt().trim())})`);
  check((dtxt().match(/a top and a bottom/g) || []).length === 1, "one line, not one per row");
  check(r.every(tr => tr.classList.contains("row-warn")) && /needs a top and a bottom/.test(r[0].title),
        "both rows are marked, with the reason on hover");
  type(r[0].querySelectorAll("input")[0], "100"); type(r[0].querySelectorAll("input")[1], "90");
  check(/interval 90–\? cm needs a top and a bottom/.test(dtxt()) && !r[0].classList.contains("row-warn"),
        "and narrows to the one still missing a depth");
  type(r[1].querySelectorAll("input")[1], "80");
  check(!/a top and a bottom/.test(dtxt()), "and clears entirely");
  check(document.getElementById("d-warn").className.indexOf("has-block") === -1,
        "a reading with no interval is never a blocker");
  document.getElementById("db").innerHTML = "";
  document.getElementById("depth").value = "100";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// The expander: attaching a photo and never seeing WHAT you attached was the
// gap — the badge said "3" and the only way to check was §11, grouped by
// category rather than by layer.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const F = n => new window.File([new Uint8Array([1, 2, 3])], n, { type: "image/jpeg" });
  const q = window.eval("_pendingAttach");
  q.stratigraphy.length = 0;
  document.getElementById("sb").innerHTML = "";
  window.addRow("s"); window.addRow("s");
  const rows = () => [...document.querySelectorAll("#sb tr:not(.lp-row)")];
  let r = rows();
  let i = r[0].querySelectorAll("input[type=number]"); type(i[0], "100"); type(i[1], "62");
  i = r[1].querySelectorAll("input[type=number]"); type(i[0], "62"); type(i[1], "45");
  const inp = document.getElementById("att-strat");
  const pick = async (tr, names) => {
    window.eval("pickLayerPhotos")(tr.querySelector(".cam"));
    Object.defineProperty(inp, "files", { value: names.map(F), configurable: true });
    await window.eval("uploadAttachment")("att-strat", "stratigraphy");
  };
  check(r[0].querySelector(".lp-toggle").style.display === "none",
        "no expander on a layer with no photographs");
  await pick(r[0], ["wall-a.jpg", "wall-b.jpg", "crust.jpg"]);
  await pick(r[1], ["hoar.jpg"]);
  check(r[0].querySelector(".lp-toggle").style.display !== "none",
        "the expander appears once photos are attached");

  window.eval("toggleLayerPhotos")(r[0].querySelector(".lp-toggle"));
  const lp = () => document.querySelector("#sb .lp-row");
  check(!!lp(), "clicking it opens a row");
  check(lp().previousElementSibling === rows()[0], "directly beneath its own layer");
  check(/wall-a\.jpg/.test(lp().innerHTML) && /crust\.jpg/.test(lp().innerHTML),
        "listing that layer's photographs");
  check(!/hoar\.jpg/.test(lp().innerHTML), "and NOT another layer's");
  check(lp().querySelectorAll(".att-x").length === 3, "each queued photo is removable");

  document.querySelectorAll("#sb .lp-row .att-x")[1]
    .dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
  await settle();
  check(!!lp(), "removing one leaves the list OPEN (it used to collapse)");
  check(!/wall-b\.jpg/.test(lp().innerHTML), "the removed photo is gone");
  check(/wall-a\.jpg/.test(lp().innerHTML) && /crust\.jpg/.test(lp().innerHTML),
        "the others are untouched");
  check(rows()[0].querySelector(".cam-n").textContent === "2", "the badge follows");
  check(rows()[1].querySelector(".cam-n").textContent === "1", "the other layer is unaffected");

  // Bounded, and it YIELDS. removePending() is async (the queue lives in
  // IndexedDB), so a synchronous while-loop can never see the element go: it
  // never returns to the event loop, the pending removal never resolves, and
  // the loop spins forever. That turned a real assertion failure into a hung
  // process, which in CI reads as a timeout rather than as a test result.
  for (let guard = 0; guard < 25 && document.querySelector("#sb .lp-row .att-x"); guard++) {
    document.querySelector("#sb .lp-row .att-x")
      .dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
    await settle();
  }
  check(!lp(), "removing the last one closes the expander");
  check(rows()[0].querySelector(".lp-toggle").style.display === "none", "and hides the control");

  q.stratigraphy.length = 0;
  document.getElementById("sb").innerHTML = "";
  window.eval("refreshAttachUI()");
  window.eval("tick()");
}

// Header glyph, sidebar pip and §12 checklist must always agree — they are one
// state shown three ways. Two gaps: the checklist knew only about BLOCKERS, so
// a warned section showed a plain green tick there while its header said ⚠; and
// the checklist rows are rebuilt via innerHTML partway through tick(), which
// discarded any state painted before that point.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const glyph = id => { const e = document.querySelector("#" + id + " .sec-status"); return e ? e.textContent : ""; };
  const clState = re => {
    const r = [...document.querySelectorAll("#cl-items .ci")].find(x => re.test(x.textContent));
    if (!r) return "?";
    if (r.querySelector(".cd.bad")) return "✖";
    if (r.querySelector(".cd.warn")) return "⚠";
    return r.querySelector(".cd.done") ? "✓" : "";
  };
  document.getElementById("depth").value = "100";
  document.getElementById("db").innerHTML = "";
  window.addRow("d");
  const di = document.querySelectorAll("#db tr input");

  // 100-0, not 100-90: the interval spans the pack, so the coverage check stays
  // quiet and the only thing on trial here is the unusual density.
  type(di[0], "100"); type(di[1], "0"); type(di[2], "800");   // unusual: warns only
  window.eval("tick()");
  check(glyph("s5") === "⚠", "an unusual density warns on the header");
  check(document.getElementById("p5").classList.contains("warn"), "the pip agrees");
  check(clState(/Density/) === "⚠",
        `and the CHECKLIST agrees (got ${JSON.stringify(clState(/Density/))})`);

  type(di[2], "250"); window.eval("tick()");
  // complete: the pip and the checklist are green; the header carries no mark
  check(glyph("s5") === "" && document.getElementById("p5").classList.contains("done")
        && clState(/Density/) === "✓", "all three clear together (no ✓ on the header)");

  type(di[0], "120"); window.eval("tick()");
  check(glyph("s5") === "✖" && clState(/Density/) === "✖",
        "and a blocker shows as a blocker in both");

  document.getElementById("db").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// Temperature: heights with no temperature are quiet; temperatures with no
// height warn, named by their value. Coverage counts measured heights only.
{
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const t = () => document.getElementById("t-warn").textContent;
  document.getElementById("depth").value = "100";
  document.getElementById("tb").innerHTML = "";
  await window.autofillTemp();
  check(document.getElementById("t-warn").style.display === "none" && !document.querySelector("#tb tr.row-warn"),
        "filled heights with no temperatures raise nothing");
  check(document.getElementById("tc-cnt").textContent === "",
        `and the header counts measurements, not rows (got ${document.getElementById("tc-cnt").textContent})`);
  const rows = [...document.querySelectorAll("#tb tr")];
  type(rows[0].querySelectorAll("input")[1], "-8");
  check(document.getElementById("tc-cnt").textContent === "1 measurement", "typing a reading counts at once");
  check(/Temperature readings stop at 100 cm, above the ground \(0 cm\)/.test(t()),
        `coverage counts measured heights, not empty ones (got ${JSON.stringify(t().trim())})`);
  type(rows.at(-1).querySelectorAll("input")[1], "-0.5");
  check(!/readings stop/.test(t()), "a reading at the ground clears it");

  window.addRow("t"); window.addRow("t");
  const extra = [...document.querySelectorAll("#tb tr")].slice(-2);
  type(extra[0].querySelectorAll("input")[1], "-3.5"); type(extra[1].querySelectorAll("input")[1], "-2.1");
  check(/-3\.5, -2\.1 °C have no height/.test(t()),
        `temperatures with no height are named by value (got ${JSON.stringify(t().trim())})`);
  check((t().match(/no height/g) || []).length === 1 && extra.every(tr => tr.classList.contains("row-warn")),
        "in one line, with both rows marked");
  check(!/⚠ Temperature -3/.test(t()), "without repeating the section's name");
  document.getElementById("tb").innerHTML = "";
  if (window.densityWarnings) window.densityWarnings();
  window.eval("tick()");
}

// Interval-board rows are three views of one measurement:
// SWE (mm) = density (kg m-3) x depth (cm) / 100.
{
  const g = k => document.getElementById("ib-" + k + "-a");
  const type = (k, v) => { g(k).value = v; window.eval(`ibSolve('a','${k}')`); };
  ["d", "s", "r"].forEach(k => { g(k).value = ""; g(k).classList.remove("is-derived"); });

  type("d", "130"); type("r", "250");
  check(g("s").value === "325", `depth + density gives SWE (got ${g("s").value})`);
  check(g("s").classList.contains("is-derived"), "and the computed cell is marked");

  ["d", "s", "r"].forEach(k => { g(k).value = ""; g(k).classList.remove("is-derived"); });
  type("d", "130"); type("s", "325");
  check(g("r").value === "250", `depth + SWE gives density (got ${g("r").value})`);

  ["d", "s", "r"].forEach(k => { g(k).value = ""; g(k).classList.remove("is-derived"); });
  type("s", "49"); type("r", "272");
  check(g("d").value === "18", `SWE + density gives depth (got ${g("d").value})`);

  // a computed value can be typed over: a crew may have a reading that
  // disagrees slightly with the arithmetic, and the app records what was
  // measured rather than overwriting it
  ["d", "s", "r"].forEach(k => { g(k).value = ""; g(k).classList.remove("is-derived"); });
  type("d", "130"); type("r", "250");
  type("s", "300");
  check(g("r").value === "230.8", `typing over a derived cell makes it the source (got ${g("r").value})`);
  ["d", "s", "r"].forEach(k => { g(k).value = ""; g(k).classList.remove("is-derived"); });
  window.eval("tick()");
}

// "↧ Fill every N cm" sits under each table, beside "+ add". It replaces the
// rows, so it asks first when any row holds a reading, and only then.
{
  const asked = [];
  let answer = false;
  reply = m => { asked.push(m); return answer; };
  const foot = document.querySelector("#s4 .table-actions");
  check(foot && foot.querySelector(".add") && foot.querySelector(".fill-btn") && foot.contains(document.getElementById("t-interval")),
        "temperature's fill control sits beside + add measurement");
  check(!!document.querySelector("#s5 .table-actions #d-interval"), "and density's beside + add interval");
  document.getElementById("depth").value = "30";
  document.getElementById("tb").innerHTML = "";
  await window.autofillTemp();
  const heights = () => [...document.querySelectorAll("#tb tr")].map(r => r.querySelector("input").value).join(",");
  check(heights() === "30,20,10,0" && asked.length === 0, `an empty table fills without asking (got ${heights()})`);
  document.getElementById("t-interval").value = "5";
  await window.autofillTemp();
  check(asked.length === 0 && heights() === "30,25,20,15,10,5,0", "heights alone are replaced without asking");
  document.querySelectorAll("#tb tr")[1].querySelectorAll("input")[1].value = "-3.5";
  document.getElementById("t-interval").value = "10";
  await window.autofillTemp();
  check(asked.length === 1 && /Replace all 7 rows\?\n1 row has readings/.test(asked[0]) && heights().split(",").length === 7,
        `a row with a reading: asks, and Cancel keeps the rows (asked ${JSON.stringify(asked[0] || "")})`);
  answer = true; await window.autofillTemp();
  check(heights() === "30,20,10,0", "OK replaces them");

  document.getElementById("db").innerHTML = "";
  await window.autofillDensity();
  document.querySelectorAll("#db tr")[0].querySelectorAll("input")[2].value = "250";
  asked.length = 0; answer = false; await window.autofillDensity();
  check(asked.length === 1 && /1 interval has readings/.test(asked[0]) && document.querySelectorAll("#db tr")[0].querySelectorAll("input")[2].value === "250",
        "density asks too, counting intervals with a reading");

  // §6's copy of the intervals replaces that table, so it asks as well
  document.getElementById("lb").innerHTML = "";
  await window.copyDensityIntervals();
  const perm = () => [...document.querySelectorAll("#lb tr")].map(r => r.querySelectorAll("input")[2].value).join(",");
  document.querySelector("#lb tr").querySelectorAll("input")[2].value = "1.45";
  asked.length = 0; await window.copyDensityIntervals();
  check(asked.length === 1 && /1 interval has readings/.test(asked[0]) && perm().startsWith("1.45"),
        "Copy intervals asks before clearing permittivity readings");

  // a depth that is no whole number, and one that is no depth
  document.getElementById("depth").value = "87.3";
  ["tb", "db", "lb"].forEach(id => { document.getElementById(id).innerHTML = ""; });
  await window.autofillDensity(); await window.autofillTemp();
  const tops = [...document.querySelectorAll("#db input[type=number]")].map(i => i.value).filter(Boolean);
  check(tops.includes("27.3") && tops.every(v => v.length <= 4), `Fill writes 27.3, not 27.299999999999997 (got ${tops.slice(0, 14).join(",")})`);
  for (const bad of ["100000", "-20"]) {
    document.getElementById("tb").innerHTML = ""; document.getElementById("depth").value = bad;
    await window.autofillTemp();
    check(!document.querySelector("#tb tr"), `Fill makes no rows for a total depth of ${bad} cm`);
  }
  document.getElementById("toasts").innerHTML = "";
  reply = () => true;
  ["tb", "db", "lb"].forEach(id => { document.getElementById(id).innerHTML = ""; });
  document.getElementById("depth").value = "";
  window.eval("tick()");
}

// The attachment pickers are labelled buttons around the file inputs; a
// closed input shows on its button, with the reason.
{
  const pick = document.getElementById("att-pitwall").closest(".pick-btn");
  check(pick && pick.tagName === "LABEL" && /Add wall photos/.test(pick.textContent),
        "pit wall photos open from an 'Add wall photos' button");
  check(document.getElementById("att-sheet").closest(".pick-btn"), "and the pit sheet from its own");
  const nt = document.getElementById("none-task");
  nt.checked = true; window.eval("onNoneGroup('task', false)");
  check(pick.classList.contains("is-off") && /No tasks done/.test(pick.title),
        "a closed input greys its button and says why on it");
  nt.checked = false; window.eval("onNoneGroup('task', true)");
  check(!pick.classList.contains("is-off") && !pick.title, "and reopening clears both");
}

// Archive names the heights and intervals that hold no reading, asks, and
// leaves them out; then the form drops them too, so it shows what was archived.
{
  const realFetch = window.fetch, realValidate = window.validate;
  const type = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };
  let asked = [], answer = false, sent = [];
  reply = m => { asked.push(m); return answer; };
  window.validate = () => ({ p: { meta: { pit_id: "UNMEAS" } }, e: [] });
  window.fetch = (u, o) => {
    const s = String(u);
    if (s.includes("/api/archive") && sent.push(s))
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        ok: true, site_id: "site-unmeas", pit_id: "UNMEAS", updated: true, csv_count: 7 }) });
    return Promise.resolve({ ok: true, headers: { get: () => "application/json" },
      json: () => Promise.resolve({ ok: true, pits: [], attachments: [], counts: {}, uploads: [] }) });
  };
  document.getElementById("depth").value = "30";
  ["tb", "db", "lb", "ssab"].forEach(id => { document.getElementById(id).innerHTML = ""; });
  await window.autofillTemp();
  type(document.querySelectorAll("#tb tr")[0].querySelectorAll("input")[1], "-6");   // 30 cm is measured
  await window.autofillDensity();

  await window.eval("doArchive()");
  check(asked.length === 1 && /No reading, so left out/.test(asked[0])
        && /Temperature: 20, 10, 0 cm/.test(asked[0]) && /Density: 30–20, 20–10, 10–0 cm/.test(asked[0])
        && /^Archive without the empty rows\?/.test(asked[0]),
        `Archive names what it leaves out (asked ${JSON.stringify(asked[0] || "")})`);
  check(sent.length === 0 && document.querySelectorAll("#tb tr").length === 4, "Cancel archives nothing and keeps the rows");

  answer = true; asked = [];
  await window.eval("doArchive()");
  await new Promise(r => setTimeout(r, 150));
  check(sent.length === 1, "OK archives");
  const heights = [...document.querySelectorAll("#tb tr")].map(r => r.querySelector("input").value);
  check(heights.join(",") === "30" && document.querySelectorAll("#db tr").length === 0,
        `and the form drops the empty rows, keeping the measured one (got ${heights.join(",")})`);
  check(document.getElementById("tc-cnt").textContent === "1 measurement", "the count follows, in the singular");

  window.fetch = realFetch; reply = () => true; window.validate = realValidate;
  ["tb", "db"].forEach(id => { document.getElementById(id).innerHTML = ""; });
  document.getElementById("depth").value = "";
  window.eval("_loaded_site_id=null;_loaded_pit_id=null"); window.eval("tick()");
}

// Every layer choice starts blank: a first option pre-selected read as a
// recorded PP · F · D before anyone had looked at the layer.
{
  const sb = document.getElementById("sb");
  sb.innerHTML = "";
  window.eval("addRow('s')");
  const tr = sb.querySelector("tr");
  const sels = [...tr.querySelectorAll("select")];
  check(sels.length === 3 && sels.every(s => s.value === ""),
        `a new layer's grain type, hardness and wetness start blank (got ${sels.map(s => s.value).join("|")})`);
  window.eval("addRow('sa')");
  const ssaSel = document.querySelector("#ssab tr:last-child select");
  check(ssaSel && ssaSel.value === "", "an SSA row's grain type starts blank");
  // a grain type alone is a recording: the layer is flagged for its depths,
  // not dropped as blank
  sels[0].value = "FC";
  check(window.eval("rowState('sb', document.querySelector('#sb tr'))") === "unplaced",
        "a layer with only a grain type is unplaced, not blank");
  const ins = tr.querySelectorAll("input");
  ins[0].value = "100"; ins[1].value = "90";
  window.densityWarnings();
  const box = document.getElementById("s-warn").textContent;
  check(/Layer 100–90 cm has no hand hardness\./.test(box) && /has no wetness\./.test(box)
        && !/no grain type/.test(box),
        `§7 names a layer left without hardness or wetness (got "${box}")`);
  sels[1].value = "4F"; sels[2].value = "D";
  window.densityWarnings();
  check(!/has no/.test(document.getElementById("s-warn").textContent),
        "and says nothing once they are chosen");
  const layer = window.eval("collect()").stratigraphy[0];
  check(layer.gtype === "FC" && layer.hardness === "4F" && layer.wetness === "D",
        "the choices made are the ones collected");
  sb.innerHTML = "";
  document.getElementById("ssab").innerHTML = "";
  window.densityWarnings();
}

// Numbers only: Latitude and Longitude took letters. And both coordinates,
// copied from a map in one piece, go where they belong.
{
  const el = id => document.getElementById(id), ids = ["lat", "lon", "utme", "utmn", "utmz"], before = ids.map(id => el(id).value);
  let put = [];
  document.execCommand = (_c, _u, text) => { put.push(text); return true; };
  // what the browser would put in, or what goes in instead
  const typed = (id, data) => { put = []; const e = new window.InputEvent("beforeinput", { data, inputType: "insertText", bubbles: true, cancelable: true });
    el(id).dispatchEvent(e); return e.defaultPrevented ? put.join("") : data; };
  check(["lat", "lon", "elev", "depth", "utme", "utmn"].every(id => ["a", "W", "e", "+", "°", " "].every(ch => typed(id, ch) === "")),
        "no number field takes a letter, a sign that is no minus, or a space");
  el("lat").value = "43";
  check(["4", ".", "-"].every(ch => typed("lon", ch) === ch) && typed("lat", ",") === "." && typed("lon", "\u2212") === "-" && typed("lat", "43.6° N") === "43.6",
        "digits, a point and a minus go in, and a comma and a long minus become them");
  check(typed("site", "a") === "a" && typed("utmz", "N") === "N", "text fields and the UTM zone still take letters");
  delete document.execCommand;

  const paste = (id, text) => { ["lat", "lon"].forEach(x => { el(x).value = ""; }); const e = new window.Event("paste", { bubbles: true, cancelable: true });
    e.clipboardData = { getData: () => text }; el(id).dispatchEvent(e); return e.defaultPrevented ? `${el("lat").value}, ${el("lon").value}` : "browser"; };
  for (const [text, want] of [["43.615, -116.202", "43.615, -116.202"], ["43.61500° N, 116.20200° W", "43.615, -116.202"], ["-43.5312 172.6362", "-43.5312, 172.6362"],
                              ["N 43° 36.9' W 116° 12.12'", "43.615, -116.202"], ["43°36′54″N 116°12′7.2″W", "43.615, -116.202"]])
    check(paste("lat", text) === want && paste("lon", text) === want, `"${text}" pasted in either box fills both (got ${paste("lat", text)})`);
  check(paste("lat", "43.615") === "browser" && paste("lon", " -116.202\n") === "browser", "a single number is pasted as anywhere");
  check(["Grand Mesa", "1, 2, 3", "143.6, -116.2", "43.6, -216.2"].every(text => paste("lat", text) === ", "), "what is no pair of coordinates changes nothing");
  ids.forEach((id, i) => { el(id).value = before[i]; });
  window.eval("[...LATLON,...UTM].forEach(id=>_coordNote(id,''));zoneHint();refreshPlace();tick()");
}

// A number box shows "0.5-1" and gives the page nothing, so the reading was left
// out without a word. The same went for a zone with no N or S, and for whatever
// followed the first space in §8's lists.
{
  const el = id => document.getElementById(id), blocks = () => window.validate().e.join(" | ");
  const box = id => { window.densityWarnings(); return el(id).textContent; };
  const put = (x, v) => { x.value = v; x.dispatchEvent(new window.Event("input", { bubbles: true })); };
  const range = (x, bad) => { Object.defineProperty(x, "validity", { configurable: true, value: { badInput: bad } }); put(x, ""); };
  const was = window.collect(), sb = el("sb"), tb = el("tb");
  sb.innerHTML = tb.innerHTML = "";
  window.addRow("s", false); window.addRow("t", false);
  const cell = n => sb.rows[0].querySelectorAll("input")[n], temp = tb.rows[0].querySelectorAll("input")[1];
  put(cell(0), "100"); put(cell(1), "90"); put(tb.rows[0].querySelector("input"), "40");
  document.activeElement.blur();
  range(cell(2), true);
  check(/Blocks archive: Grain min at 100–90 cm must be a single number/.test(box("s-warn")) && cell(2).classList.contains("inp-odd"),
        `a range typed as a grain size is red and named (got ${box("s-warn")})`);
  check(/Grain min at 100–90 cm must be a single number/.test(blocks()), "and Archive waits for it");
  range(temp, true); range(el("slope"), true);
  check(/Temperature at 40 cm must be a single number/.test(box("t-warn")) && /Slope must be a single number/.test(box("time-warn")), "so for a temperature, and the slope");
  temp.focus(); put(temp, "");
  check(!/single number/.test(box("t-warn")) && !temp.classList.contains("inp-odd") && /Temperature at 40 cm/.test(blocks()), "a minus just typed is not called wrong, but would not be archived");
  [cell(2), temp, el("slope")].forEach(x => range(x, false));
  check(!/single number/.test(blocks() + box("s-warn") + box("t-warn") + box("time-warn")) && !document.querySelector(".inp-odd"), "a number again, and it is gone");
  document.activeElement.blur();

  put(el("utmz"), "12");
  check(/UTM zone \(12\) must be a number from 1 to 60 and N or S, such as 12N/.test(box("time-warn")) && /UTM zone/.test(blocks()), "a zone with no hemisphere says what is missing");
  put(el("utmz"), "12N");
  check(!/UTM zone/.test(box("time-warn") + blocks()), "and with one it is fine");

  put(el("ssa-inst"), "IceCube");
  for (const [text, want] of [["99, 50, 20", [99, 50, 20]], ["99 50 20", [99, 50, 20]], ["99%; 50,5 %;20", [99, 50.5, 20]], ["1.1 V,\n2.2 V", [1.1, 2.2]], [" ", []]]) {
    put(el("ssa-spec"), text);
    check(JSON.stringify(window.collect().ssa_calibration.spectralon) === JSON.stringify(want) && !/must be numbers/.test(blocks()), `"${text}" is ${JSON.stringify(want)}`);
  }
  put(el("ssa-spec"), "99, fifty, 20");
  check(/Spectralon levels \(fifty\) must be numbers, such as 99, 50, 20/.test(box("ssa-warn")) && /fifty/.test(blocks()), "what is no number in the list is named");
  put(el("ssa-spec"), "");

  const other = [...document.querySelectorAll("#ig tr")].find(tr => tr.querySelector(".on-name"));
  const kept = () => window.collect().instruments.find(i => i.name === "Other");
  other.querySelector("button.y").click(); put(other.querySelector(".sn"), "A-77");
  check(kept()?.used === "Y" && kept()?.sn === "A-77", "Other, answered Yes with a serial and no name, is recorded");
  window.populate(window.collect());
  check(other.querySelector(".on-name").value === "Other" && other.querySelector(".sn").value === "A-77", "and comes back");
  window.populate(was);
  check(!kept(), "without an answer there is nothing to record");
}

// A phone's keyboard covers half the form. Its own key puts it away, or goes a
// row down where there is one, and so does a tap beside the fields.
{
  const el = id => document.getElementById(id), realMM = window.matchMedia, kept = el("tb").innerHTML;
  el("tb").innerHTML = ""; window.addRow("t", false); window.addRow("t", false);
  await new Promise(r => setTimeout(r, 0));
  const hint = x => x.getAttribute("enterkeyhint"), rows = [...el("tb").rows].map(tr => [...tr.querySelectorAll("input")].map(hint).join());
  check(rows.join(" ") === "next,next done,done" && ["depth", "site", "lat"].every(id => hint(el(id)) === "done"),
        `the key says next where there is a row below, else done (got ${rows.join(" ")})`);
  const away = (id, act) => { el(id).focus(); act(); return document.activeElement !== el(id); };
  const enter = id => () => el(id).dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  const tap = (target, moved = 0) => () => { for (const [type, y] of [["pointerdown", 100], ["pointerup", 100 + moved]])
    target.dispatchEvent(new window.MouseEvent(type, { bubbles: true, clientX: 50, clientY: y })); };
  const beside = el("s1").querySelector(".sec-body");
  check(!away("depth", enter("depth")) && !away("site", tap(beside)), "with a mouse and a keyboard nothing changes");
  window.matchMedia = q => ({ matches: /pointer:coarse/.test(q), addEventListener() {}, removeEventListener() {} });
  check(away("depth", enter("depth")) && away("site", enter("site")), "Done puts it away");
  check(away("site", tap(beside)) && away("comments", tap(beside)), "a tap beside the fields does too, also from the comments");
  check(!away("comments", enter("comments")), "Return in the comments is a new line");
  check(!away("site", tap(beside, 60)), "scrolling with a finger leaves it");
  check(!away("site", tap(el("lat"))) && !away("site", tap(el("lat").closest(".ri").querySelector("input"))), "a tap on another field is that field's");
  window.matchMedia = realMM; el("tb").innerHTML = kept; document.activeElement.blur();
}

// Pasting copied cells, the last pit's crew, a Location typed again, a sample
// with one value, and closing a message.
{
  const el = id => document.getElementById(id), toasts = () => el("toasts").textContent;
  const paste = (target, text) => { const e = new window.Event("paste", { bubbles: true, cancelable: true });
    e.clipboardData = { getData: () => text }; target.dispatchEvent(e); return e.defaultPrevented; };
  const grid = id => [...document.querySelectorAll(`#${id} tr`)].map(tr => [...tr.querySelectorAll("input:not([readonly]):not([type=file]),select")].map(x => x.value).join("|"));
  const kept = el("tb").innerHTML, keptD = el("db").innerHTML, keptS = el("sb").innerHTML;
  el("tb").innerHTML = ""; window.addRow("t", false);
  const first = el("tb").querySelector("input");
  check(!paste(first, "12.5\n"), "one copied value is left to the browser");
  check(paste(first, "Height\tTemp\r\n100\t\u22124,5\r\n90\t-6\r\n80\t-9999\r\n70\twarm\r\n") && grid("tb").join(" ") === "100|-4.5 90|-6 80| 70|",
        `copied cells fill rows and columns, without the heading (got ${grid("tb").join(" ")})`);
  check(/^4 rows pasted\. 1 cell was not understood/.test(toasts().slice(toasts().indexOf("4 rows"))), "and what could not be read is said");
  document.querySelector('[data-tid="pasted"] .toast-act').click();
  check(grid("tb").join(" ") === "|", "Undo takes the rows and values out again");
  el("db").innerHTML = ""; window.addRow("d", false);
  paste(el("db").querySelector("input"), "100\t90\t250\t270\n90\t80\t300\t\n");
  check([...document.querySelectorAll("#db .avg input")].map(x => x.value).join() === "260,300", "a pasted density row works out its average");
  el("sb").innerHTML = ""; window.addRow("s", false);
  paste(el("sb").querySelector("input"), "100\t60\t\t\t1\tpp\tF\n60\t0\t\t\t2\tDH\t4F\n");
  check(grid("sb")[0].startsWith("100|60|||1|PP|F") && grid("sb")[1].startsWith("60|0|||2|DH|4F"), `a grain type or hardness is picked from its list (got ${grid("sb").join(" ")})`);
  el("tb").innerHTML = kept; el("db").innerHTML = keptD; el("sb").innerHTML = keptS;

  window.eval("setst('A message','ok',{id:'closable'})");
  document.querySelector('[data-tid="closable"] .toast-x').click();
  check(!document.querySelector('[data-tid="closable"]'), "× closes a message");

  const was = {}; for (const id of ["loc", "loc-c", "recby", "surv", "gps", "ib-d-a", "ib-s-a", "ib-r-a", "depth"]) was[id] = el(id).value;
  window.addKnownLocations([{ name: "Togwotee Pass, WY", lat: 43.75, lon: -110.07 }]);
  const guess = typed => { el("loc").value = "__c"; el("loc-c").value = typed; window.refreshLocGuess(); return el("loc-guess").hidden ? null : el("loc-guess").textContent; };
  check(["tog", "togwotee", "TOGWOTE PASS", "Pass", "Togwottee"].every(t => guess(t) === "Togwotee Pass, WY"), "three letters, any capitals and a slip or two still offer the Location");
  check(guess("to") === null && guess("Teton Village") === null, "two letters, or another place, offer nothing");
  guess("togwotee pass wy"); window.settleLocation();
  check(el("loc").value === "Togwotee Pass, WY", "typed in full, it is taken from the list");
  guess("grand"); el("loc-guess").click();
  check(el("loc").value === "Grand Mesa, CO" && el("loc-guess").hidden, "a tap takes the one offered");

  for (const id of ["recby", "surv", "gps", "gps-unc"]) el(id).value = "";
  window.eval(`_lastPit=${JSON.stringify({ site: "Ridge", date: "2026-12-19", recorded_by: "Ana", surveyors: "Ana, Ben", gps_device: "66i", gps_uncertainty: 5, gps_uncertainty_unit: "ft",
    lwc_instrument: "", lwc_device_sn: "", instruments: [{ name: "SMP", sn: "19" }, { name: "Pit pictures", sn: "" }] })};_loaded_site_id=null;tick()`);
  const smp = window.eval("_instRow('SMP')"), pics = [...document.querySelectorAll(".it tr")].find(tr => /Pit pictures/.test(tr.textContent));
  window.setyn(smp, null); window.setyn(+pics.querySelector(".y").id.slice(2), null); window.eval("tick()");
  check(!el("same-crew").hidden && el("same-crew").title === "Crew, GPS and instruments of Ridge, 19 Dec" && el("same-crew").parentNode.contains(el("surv")),
        `the observers' box offers the last pit's crew (got "${el("same-crew").title}")`);
  el("recby").value = "Cleo"; window.eval("tick()");
  check(!el("same-crew").hidden, "still, when someone else records");
  el("same-crew").click();
  check(el("recby").value === "Cleo" && el("surv").value === "Ana, Ben", "whose name stays");
  document.querySelector('[data-tid="same-crew"] .toast-act').click(); el("recby").value = ""; window.eval("tick()");
  el("same-crew").click();
  check(el("recby").value === "Ana" && el("surv").value === "Ana, Ben" && el("gps").value === "66i" && el("sn" + smp).value === "19" && el("yy" + smp).classList.contains("on"),
        "a tap fills the crew, the GPS and the instruments with their serials");
  check(el("gps-unc").value === "5" && el("gps-unc-unit").value === "ft", "and the GPS uncertainty with its unit");
  check(!pics.querySelector(".on") && el("same-crew").hidden, "not the tasks, and the offer goes");
  document.querySelector('[data-tid="same-crew"] .toast-act').click();
  check(!el("gps-unc").value && el("gps-unc-unit").value === "m", "Undo clears the uncertainty too");
  el("gps").value = "Phone"; window.eval("tick()"); el("same-crew").click();
  check(el("gps").value === "Phone" && !el("gps-unc").value, "another GPS does not get the last one's uncertainty");
  document.querySelector('[data-tid="same-crew"] .toast-act').click(); el("gps").value = "";

  // the rate of precipitation decides which types there are
  const chip = (n, v) => [...document.querySelectorAll(`input[name="${n}"]`)].find(i => i.value.startsWith(v)), chosen = n => window.eval(`gcs('${n}').join()`);
  for (const i of document.querySelectorAll('input[name="pr"]:checked,input[name="pt"]:checked')) i.click();
  chip("pt", "Snow").click(); chip("pr", "None").click();
  check(chosen("pt") === "None" && chip("pt", "Snow").disabled && chip("pt", "None").disabled, "no precipitation is of no type, and no other can be picked");
  chip("pr", "Light").click();
  check(chosen("pr").startsWith("Light") && chosen("pt") === "" && !chip("pt", "Snow").disabled && chip("pt", "None").disabled, "with a rate, any type but None can be");
  chip("pt", "Snow").click(); chip("pr", "Moderate").click();
  check(chosen("pt") === "Snow", "and stays when a second rate is added");
  chip("pr", "Light").click(); chip("pr", "Moderate").click();
  check(!chip("pt", "None").disabled && chosen("pt") === "Snow", "without a rate, all can");
  chip("pr", "None").click(); chip("pr", "None").click();
  check(chosen("pt") === "" && !chip("pt", "Rain").disabled, "taking None back takes the type's None with it");
  const oldPit = window.eval("collect()"); oldPit.weather = { precip_rate: ["None"], precip_type: ["Snow"], sky: [], wind: [] };
  window.eval(`populate(${JSON.stringify(oldPit)})`);
  check(chosen("pt") === "Snow" && !chip("pt", "Snow").disabled && chip("pt", "Rain").disabled, "a pit archived otherwise opens as it was, and can be put right");
  chip("pt", "Snow").click(); chip("pr", "None").click();
  window.addRow("s"); document.body.insertAdjacentHTML("beforeend", '<button id="later">x</button>'); await new Promise(r => setTimeout(r, 0));
  const skipped = [...document.querySelectorAll("button,a[href],input[type=checkbox],input[type=file]")].filter(e => !e.hasAttribute("tabindex"));
  check(!skipped.length && el("later").tabIndex === 0, `Safari's Tab stops at every button, link and choice, also at new ones (skipped: ${skipped.map(e => e.id || e.className).slice(0, 5)})`);
  el("later").remove(); [...document.querySelectorAll("#sb tr")].pop().remove(); window.eval("tick()");

  // a date after today is refused, and both places say so
  const dateWas = el("date").value;
  el("date").value = "30361216"; window.eval("onDate();tick()");
  check(/3036, after today$/.test(el("date-hint").textContent) && el("date-hint").classList.contains("bad"),
        `the line under the date says it is after today (got "${el("date-hint").textContent}")`);
  check(window.eval("siteChecks().soft").some(x => /^Date \(30361216\) is after today, 20\d{6}$/.test(x))
        && !window.eval("siteChecks().hard").some(x => /^Date/.test(x)), "and Identity says so, without blocking");
  // Archive asks about it: Change date goes to the box, Use this date goes on, Esc stays
  window.eval("window.__ask=ask;ask=async q=>{window.__asked=q;return window.__say;}");
  const going = async say => { window.__say = say; window.__asked = null; return window.eval("confirmDate()"); };
  check(await going("other") === true && /^16 Dec 3036 is after today, \d+ \w{3} 20\d\d\.$/.test(window.__asked.text) && window.__asked.main === "Change date",
        `asked, naming both days, and it goes on when told to (got "${window.__asked && window.__asked.text}")`);
  check(await going("") === false, "Esc stays");
  el("site").focus();
  check(await going("archive") === false && document.activeElement === el("date"), "Change date goes to the date");
  el("date").value = window.eval("todayISO().replace(/-/g,'')"); window.eval("onDate();tick()");
  check(await going("") === true && window.__asked === null, "no question about today");
  window.eval("ask=window.__ask");
  check(!window.eval("siteChecks().soft").some(x => /^Date/.test(x)) && el("date-hint").classList.contains("read"), "today is fine");
  el("date").value = dateWas; window.eval("onDate();tick()");
  check(!el("recby").value && !el("surv").value && !el("sn" + smp).value && !el("yy" + smp).classList.contains("on"), "Undo clears them");
  window.eval("_lastPit=null");

  for (const f of ["d", "s", "r"]) el(`ib-${f}-a`).value = "";
  el("ib-d-a").value = "40"; window.densityWarnings();
  check(/Interval board sample A has a depth but no SWE or density/.test(el("g-warn").textContent), "an interval board sample with one value warns");
  let asked = ""; reply = m => { asked = m; return false; };
  check(await window.confirmUnmeasured() === false && /^Archive anyway\?[\s\S]*sample A has a depth but no SWE or density\./.test(asked), "and Archive asks about it");
  reply = () => true;
  for (const id in was) el(id).value = was[id];
  window.eval("onLoc();updateId();tick()"); window.densityWarnings();
  el("toasts").innerHTML = "";
}

// What stops Archive is listed apart from what a full pit holds, and each line
// goes to its field. A refused Archive opens the list.
{
  const el = id => document.getElementById(id), kept = {};
  for (const id of ["loc", "site", "date", "recby", "surv", "depth"]) { kept[id] = el(id).value; el(id).value = ""; }
  window.eval("_pe=false;updateId()"); el("depth").value = "-5"; window.densityWarnings(); window.eval("tick()");
  const lines = () => [...document.querySelectorAll("#cl-need .ct")].map(x => x.textContent);
  check(["Location", "Site / transect", "Date", "Recorded by", "Field observers"].every(x => lines().includes(x))
        && lines().some(x => x.startsWith("Total depth (-5 cm)")) && !lines().includes("Pit ID"),
        `the blank fields and the ✖ are listed, not the Pit ID they make (got ${lines().join(", ")})`);
  el("todo-panel").hidden = true;
  await window.doArchive();
  check(!el("todo-panel").hidden && document.getElementById("toasts").textContent.includes("Not archived:"),
        "a refused Archive says so and opens the list");
  document.querySelector('#cl-need .ci[data-f="recby"]').click();
  check(el("todo-panel").hidden && document.activeElement === el("recby"), "a line goes to its field");
  el("loc").value = "Grand Mesa, CO"; el("site").value = "S"; el("date").value = "20261216"; el("recby").value = el("surv").value = "x"; el("depth").value = "100";
  window.eval("updateId()"); window.densityWarnings(); window.eval("tick()");
  const others = lines(), state = () => { window.eval("refreshArchiveState()"); return el("archive-btn").dataset.state; };
  check(state() === (others.length ? "wait" : "ready"), `Archive is blue exactly when the list is empty (${state()})`);
  el("recby").value = " "; window.eval("tick()");
  check(state() === "wait" && lines().includes("Recorded by"), "one thing needed goes missing, and it is not");
  el("recby").value = "x"; window.eval("tick()");
  check(others.length ? el("cl-need-hd").textContent === "Needed before Archive" : el("cl-need-hd").textContent === "Ready to archive",
        `and with nothing left it says Ready to archive (left: ${others.join(", ") || "nothing"})`);
  // A pit archived and not touched since is not "ready": it is done.
  const was = window.eval("[_loaded_site_id,_archivedForm]"), head = () => el("cl-need-hd").textContent;
  window.eval("_loaded_site_id='x';_archivedForm=_formText();toggleTodo(true)");
  const done = head(); el("slope").value = "7"; window.eval("tick()");
  check(done === "Archived" && head() === "Ready to archive", `an archived pit says Archived until it is changed (${done}, then ${head()})`);
  el("slope").value = ""; window.keep = was; window.eval("[_loaded_site_id,_archivedForm]=keep;toggleTodo(false)");
  for (const id in kept) el(id).value = kept[id];
  window.eval("updateId()"); window.eval("tick()");
}

{
  // A site's accents go, its letters stay; a site with no letters or digits makes no ID
  const idFor = site => { document.getElementById("site").value = site; window.eval("_pe=false;updateId()"); return document.getElementById("pitid").textContent; };
  document.getElementById("date").value = "20261216";
  check(idFor("Čertovica") === "CERTOVICA20261216" && idFor("Snow Stake") === "SNOWSTAKE20261216",
    "a Pit ID keeps an accented letter's base letter");
  check(idFor("雪山") === "雪山20261216" && idFor("!!!") === "", "and other alphabets, and is never the date alone");

  // × on a row that holds a reading offers it back, in its place
  const body = document.getElementById("tb"); body.innerHTML = "";
  for (const [h, t] of [[30, -3], [20, -2], [10, -1]]) {
    const tr = window.addRow("t", false), c = tr.querySelectorAll("input"); c[0].value = h; c[1].value = t;
  }
  const heights = () => [...body.querySelectorAll("tr")].map(tr => tr.querySelector("input").value).join();
  body.querySelectorAll(".del")[1].click();
  const undo = document.querySelector("#toasts .toast-act");
  check(heights() === "30,10" && undo && undo.parentNode.textContent.includes("Temperature row 20 cm removed"),
    "removing a row with a reading says which, with Undo");
  undo.click();
  check(heights() === "30,20,10" && body.rows[1].querySelectorAll("input")[1].value === "-2", "Undo puts it back where it was");
  window.addRow("t", false).querySelector(".del").click();
  check(!document.querySelector("#toasts .toast-act"), "a blank row goes without a word");

  // another pit opened: a row of this one has no way into its table
  body.querySelector(".del").click();
  check(!!document.querySelector("#toasts .toast-act"), "a row removed just before another pit is opened");
  window.populate(JSON.parse(JSON.stringify({ ...window.collect(), temperature: [{ height: 5, temp: -4 }] })));
  check(heights() === "5" && !document.querySelector("#toasts .toast-act"), "cannot be put into that one");
}

// Each cell is named by the heading above it, hidden headings not counted:
// Comments was called "ρA (kg/m³)" while the density columns were off.
{
  const was = window.eval("_layerDensityOn");
  for (const on of [false, true, false]) {
    if (window.eval("_layerDensityOn") !== on) window.eval("toggleLayerDensity()");
    const tr = window.eval("addRow('s',false)");
    await new Promise(r => setTimeout(r, 20));
    const name = tr.querySelector(".s-note input").getAttribute("aria-label") || "";
    const rho = tr.querySelector(".s-den input")?.getAttribute("aria-label") || "";
    check(/^Comments, row \d+$/.test(name) && (on ? /^ρA/.test(rho) : !rho),
          `with density per layer ${on ? "on" : "off"}, Comments is called Comments (${name}; ${rho})`);
    tr.remove();
  }
  if (window.eval("_layerDensityOn") !== was) window.eval("toggleLayerDensity()");
}

// A choice is heard with what it answers: "Standing water, Yes", not "Yes".
{
  const loose = [...document.querySelectorAll("#app-shell .toggles")].filter(set => {
    const label = document.getElementById(set.getAttribute("aria-labelledby"));
    return set.getAttribute("role") !== "group" || !label || !label.textContent.trim();
  });
  check(!loose.length && document.querySelectorAll("#app-shell .toggles").length > 10,
        `every set of choices has a name (${loose.length} without)`);
}

// §10's figure opens in the photo viewer; a press on it, or on a photograph,
// shows it close up and the next one shows it whole.
{
  const box = document.getElementById("photo-view"), img = document.getElementById("photo-view-img"), had = box.showModal;
  box.showModal = () => box.setAttribute("open", "");
  window.eval("showFigure('blob:figure')");
  check(box.hasAttribute("open") && img.getAttribute("src") === "blob:figure" && img.alt === "Snow profile"
        && document.getElementById("photo-view-prev").hidden && document.getElementById("photo-view-next").hidden,
        "the figure opens full screen, by itself");
  img.click();
  check(box.classList.contains("near") && !!img.style.width, "a press shows it close up");
  img.click();
  check(!box.classList.contains("near") && !img.style.width && box.hasAttribute("open"), "the next one whole, still open");
  img.click(); box.removeAttribute("open"); box.dispatchEvent(new window.Event("close"));
  check(!box.classList.contains("near") && !img.hasAttribute("src"), "and closing it leaves nothing behind");
  box.showModal = had;
}

// Where the rail is hidden (phones, iPads) the density and SWE stand under the
// table they come from: §5's, or §7's when the layers carry the density.
{
  const text = s => document.querySelector(s).textContent.replace(/\s+/g, " ").trim(), rail = id => document.getElementById(id).textContent;
  const lines = () => [...document.querySelectorAll(".live")].filter(l => !l.hidden).map(l => l.dataset.from).join();
  const clear = b => [...document.querySelectorAll(`#${b} tr`)].forEach(tr => tr.remove());
  const put = (t, vals) => { const tr = window.eval(`addRow('${t}',false)`), i = [...tr.querySelectorAll("input")];
    vals.forEach((v, k) => { if (v !== null) { i[k].value = v; i[k].dispatchEvent(new window.Event("input", { bubbles: true })); } }); };
  const wasDepth = document.getElementById("depth").value, wasOn = window.eval("_layerDensityOn");
  if (wasOn) window.eval("toggleLayerDensity()");
  clear("db"); clear("sb"); document.getElementById("depth").value = "100"; window.eval("drawMini()");
  check(lines() === "", "with no density there is no line");
  put("d", ["100", "50", "200"]); put("d", ["50", "10", "300", "301"]); window.eval("drawMini()");
  check(lines() === "d" && text('.live[data-from="d"]') === "Density 250 kg/m³ SWE 250 mm gap-filled density · 10 cm"
        && rail("mc-den") === "250 kg/m³" && rail("mc-swe") === "250 mm", `under §5's table, as the rail says it (${text('.live[data-from="d"]')})`);
  document.getElementById("depth").value = ""; window.eval("drawMini()");
  check(text('.live[data-from="d"]') === "Density 250 kg/m³ SWE 250 mm no total depth · from 100 cm", `without a total depth it says from where it counts, not of gaps (${text('.live[data-from="d"]')})`);
  document.getElementById("depth").value = "100";
  clear("db"); window.eval("toggleLayerDensity()");
  put("s", ["100", "0", null, null, null, "320"]); window.eval("drawMini()");
  check(lines() === "s" && text('.live[data-from="s"]') === "Density 320 kg/m³ SWE 320 mm measured layer density · full depth",
        `under §7's when the layers carry it (${text('.live[data-from="s"]')})`);
  clear("sb"); if (window.eval("_layerDensityOn") !== wasOn) window.eval("toggleLayerDensity()");
  document.getElementById("depth").value = wasDepth; window.eval("drawMini()");
  const css = [...document.querySelectorAll("style")].map(s => s.textContent).join("\n").replace(/\/\*[\s\S]*?\*\//g, "");
  check(/@media\(max-width:1240px\)\{\.rail\{display:none\}\.live:not\(\[hidden\]\)\{display:flex\}\}/.test(css), "it shows exactly where the rail does not");
}

// Only what is needed: Sort when rows are out of order, a count and §4's chart
// once there is something to count and to draw.
{
  const type = (i, v) => { i.value = v; i.dispatchEvent(new window.Event("input", { bubbles: true })); };
  for (const [t, sec] of [["t", "s4"], ["d", "s5"], ["l", "s6"], ["s", "s7"], ["sa", "s8"]]) {
    const body = document.querySelector(`#${sec} .pw .pt tbody`), sort = document.querySelector(`#${sec} [data-sort]`);
    const shown = () => { window.eval("refreshSort()"); return !sort.hidden; };
    body.innerHTML = ""; const seen = [shown()];
    for (const v of ["90", "80"]) { window.addRow(t, false); body.lastElementChild.querySelector("input").value = v; }
    window.addRow(t, false); seen.push(shown());          // the last row has no height yet
    body.lastElementChild.querySelector("input").value = "85"; seen.push(shown());
    window.sortRows(t); seen.push(!sort.hidden);
    check(seen.join() === "false,false,true,false" && [...body.rows].map(r => r.querySelector("input").value).join() === "90,85,80",
          `${sec}: Sort is there while rows are out of order (${seen})`);
    body.innerHTML = "";
  }
  const sort = document.querySelector("#s4 [data-sort]"), tb = document.getElementById("tb");
  window.addRow("t", false); window.addRow("t", false); window.eval("clearTimeout(_sortT)");
  const [a, b] = [...tb.rows].map(r => r.querySelector("input"));
  type(a, "90"); type(b, "112");
  check(sort.hidden, "Sort waits until the typing pauses");
  await new Promise(r => setTimeout(r, 560));
  check(!sort.hidden, "then it is offered");
  type(b, "80"); await new Promise(r => setTimeout(r, 560));
  b.focus(); type(b, "1"); type(b, "112"); await new Promise(r => setTimeout(r, 560));
  const early = !sort.hidden; await new Promise(r => setTimeout(r, 700));
  check(!early && !sort.hidden, "in the column it goes by it waits longer: on its way to 112 a height is 1");
  sort.focus(); sort.click();
  check(sort.hidden && document.activeElement === sort.parentNode.querySelector(".add"), "pressed from the keyboard, its place goes to the button beside it");
  for (const sec of ["s5", "s6", "s7", "s8"])
    check(document.querySelector(`#${sec} .table-actions`).children[1]?.hasAttribute("data-sort"), `${sec}: Sort sits beside Add, so nothing else moves when it comes`);

  const fig = document.querySelector("#s4 .t-chart"), count = document.getElementById("tc-cnt"), temp = a.closest("tr").querySelectorAll("input")[1];
  const empty = () => fig.classList.contains("is-empty");
  b.closest("tr").remove(); type(a, ""); window.eval("drawTempChart()");
  check(fig.hidden && count.innerHTML === "", "no height yet: no chart, no count");
  type(a, "90"); window.eval("drawTempChart()");
  check(!fig.hidden && empty() && count.innerHTML === "", "with a height the chart is there, its axes waiting for the readings");
  check(/\.t-chart\.is-empty\{display:none\}/.test([...document.querySelectorAll("style")].map(s => s.textContent).join("\n")), "but not on a phone, where it takes a screen of its own");
  type(temp, "-5"); window.eval("drawTempChart()");
  check(!fig.hidden && !empty() && count.innerHTML === "1<span> measurement</span>", `the first reading draws it and counts, and a phone shows the number alone (${count.innerHTML})`);
  type(temp, ""); window.eval("drawTempChart()");
  check(empty() && count.innerHTML === "", "and it empties with the last one");
  check(document.getElementById("mc-lay").textContent === "—", "no layers is a dash, like the numbers beside it");
  tb.innerHTML = ""; window.eval("tick()");
}

// What is being typed in stays where it is on the screen when a message or the
// chart comes in above it.
{
  const cell = document.getElementById("elev"), main = document.querySelector(".main"), moves = [];
  let top = 400; cell.focus();
  cell.getBoundingClientRect = () => ({ top }); main.scrollBy = o => moves.push(o.top);
  window.eval("holdStill")(() => { top = 456; });
  window.eval("holdStill")(() => {});
  document.getElementById("lib-q").focus(); window.eval("holdStill")(() => { top = 500; });
  check(moves.join() === "56", `the page makes up for what came in above, and only then (${moves})`);
  const box = document.getElementById("s-warn"), paint = (h, s) => window.eval("_paintBox")(box, h, s);
  paint([], ["one"]); const was = box.firstChild; paint([], ["one"]);
  check(box.firstChild === was, "a message that says the same is left alone");
  paint([], []); check(box.style.display === "none", "and goes when there is nothing to say");
  delete cell.getBoundingClientRect; delete main.scrollBy;
}
// A screen reader has a name for every control, in rows that came later too; the
// boxes of one table are told apart, and a layer's photos do not count as a row.
{
  window.eval("['t','d','l','s','s','sa'].forEach(t=>addRow(t))");
  const layers = [...document.querySelectorAll("#sb tr:not(.lp-row)")];
  const photos = document.createElement("tr"); photos.className = "lp-row"; layers[0].after(photos);
  window.eval("enhanceCryoPitUI()");
  const byId = id => document.getElementById(id), text = el => el ? el.textContent.trim() : "";
  const named = el => el.getAttribute("aria-label") || (el.getAttribute("aria-labelledby") || "").split(/\s+/).map(id => text(byId(id))).join(" ").trim()
    || text(el.closest("label")) || (el.id && text(document.querySelector(`label[for="${el.id}"]`))) || (el.tagName === "BUTTON" && (text(el) || el.title)) || "";
  const all = [...document.querySelectorAll("button,input:not([type=hidden]),select,textarea")].filter(el => !el.closest("dialog,[hidden]") && el.style.display !== "none");
  const none = all.filter(el => !named(el)).map(el => el.outerHTML.slice(0, 90));
  check(all.length > 150 && !none.length, `every control has a name (${all.length}; without: ${none.slice(0, 3)})`);
  const twice = [...document.querySelectorAll("table")].flatMap(t => {
    const names = [...t.querySelectorAll("input,select,.del")].map(named);
    return names.filter((n, i) => names.indexOf(n) !== i);
  });
  check(!twice.length, `no two boxes of a table have the same (${[...new Set(twice)].slice(0, 4)})`);
  check(byId("ib-s-b").getAttribute("aria-label") === "SWE (mm), Sample B", byId("ib-s-b").getAttribute("aria-label"));
  check(layers.at(-1).querySelector(".del").getAttribute("aria-label") === `Remove row ${layers.length}`, "the row's number is the layer's");
  photos.remove(); window.eval("['tb','db','lb','sb','ssab'].forEach(id=>document.getElementById(id).replaceChildren());tick()");
}
// A placeholder collision once made this file exit before a single assertion,
// and a later synchronous loop made it hang before the final count. Keep a
// floor below the current ~320 assertions so CI cannot report a misleading
// green run after most of the suite silently stops executing.
const MIN_DOM_ASSERTIONS = 300;
if(pass + fail < MIN_DOM_ASSERTIONS){
  console.log(`FAIL DOM suite executed only ${pass + fail} assertions; expected at least ${MIN_DOM_ASSERTIONS}`);
  fail++;
}
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
