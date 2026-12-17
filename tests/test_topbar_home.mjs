// Top bar: navigation first. Home sits right after the CryoPit name, before
// the current pit's ID and actions; the logo and name also go Home; and the
// pit ID chip (meaningless on Home, where it only showed "—") is form-only.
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
      json: () => Promise.resolve({ pits: [], attachments: [], recent: [], recovery: [] }) });
  },
});
await wait(700);
const w = dom.window, doc = w.document;

const bar = doc.querySelector(".topbar");
const order = [...bar.children].map(el =>
  el.classList.contains("tb-brand") ? "brand" : el.id === "workspace-btn" ? "home" :
  el.id === "tb-pid" ? "pitid" : el.classList.contains("tb-right") ? "actions" : null).filter(Boolean);
check(order.join(",") === "brand,home,pitid,actions",
  `top bar reads CryoPit name, Home, pit ID, actions (${order.join(", ")})`);

const home = doc.getElementById("workspace-btn");
const brandLink = doc.querySelector(".tb-brand .tb-home-link");
check(home.textContent.trim() === "Home" && home.getAttribute("aria-label") === "Go to CryoPit home",
  "Home button is labelled Home");
check(brandLink && brandLink.type === "button" && brandLink.querySelector(".cryopit-logo") &&
  brandLink.querySelector(".tb-wordmark") && brandLink.getAttribute("aria-label") === "CryoPit home",
  "the logo and CryoPit name form one labelled Home control");
check(!brandLink.contains(doc.getElementById("tb-inst")),
  "the research-group name is not part of the Home control");
check(doc.getElementById("tb-pid").classList.contains("tb-form-only"),
  "the pit ID chip belongs to the form view only");
// The section-list button (narrow screens) opens a list inside the pit form,
// which is hidden on Home: there it did nothing, then the list was already
// open on entering a pit.
check(doc.getElementById("nav-toggle").classList.contains("tb-form-only"),
  "the section-list button belongs to the form view only");

// Both controls go Home from the pit form.
const onHome = () => doc.body.classList.contains("workspace-open") && !doc.getElementById("workspace").hidden
  && doc.getElementById("app-shell").hidden;
for (const [label, el] of [["Home button", home], ["logo and name", brandLink]]) {
  w.openRecord({ focus: false });
  const inForm = !doc.body.classList.contains("workspace-open") && !doc.getElementById("app-shell").hidden;
  el.click();
  check(inForm && onHome(), `${label} goes from the pit form to Home`);
}

// The stylesheet hides form-only chrome (the pit ID chip included) on Home.
const css = [...doc.querySelectorAll("style")].map(s => s.textContent).join("\n");
check(/body\.workspace-open \.tb-form-only\{display:none\}/.test(css),
  "form-only chrome, including the pit ID chip, is hidden on Home");

// ---- Home cards: no small labels; status cards only when they have something.
for (const lbl of ["Your archive", "Operations", "This browser"])
  check(!doc.getElementById("workspace").textContent.includes(lbl), `no "${lbl}" label on Home`);
const attention = doc.getElementById("workspace-attention-card");
const photos = doc.getElementById("workspace-photo-card");
const grid = attention.parentElement;
const hiddenByCss = el => w.getComputedStyle(el).display === "none";
w.eval("_renderWorkspaceRecovery")([], 0);
check(attention.hidden && hiddenByCss(attention) && grid.classList.contains("no-attention"),
  "Needs attention is hidden when nothing needs doing, and Recent pits takes the full width");
w.eval("_renderWorkspaceRecovery")([{ site_id: "s1", pit_id: "BANNER20261216", updated_at: "2026-12-16" }], 0);
check(!attention.hidden && !hiddenByCss(attention) && !grid.classList.contains("no-attention") &&
  attention.textContent.includes("BANNER20261216"), "Needs attention appears when a pit needs recovery");
w.eval("_renderWorkspaceRecovery")([], 2);
check(!attention.hidden && attention.textContent.includes("2 stored attachment files are missing"),
  "Needs attention appears when attachment files are missing");
const photoState = async summary => {
  w.attachmentOutboxAllSummary = async () => summary;
  await w.eval("_refreshWorkspacePhotoQueueNow")();
  return !photos.hidden && !hiddenByCss(photos);
};
check(!(await photoState({ total: 0, contexts: 0, available: true })) &&
  !photos.textContent.includes("No photographs are waiting"),
  "Photo queue is hidden when no photos are waiting");
check(await photoState({ total: 3, contexts: 1, available: true, persistence: "persistent" }) &&
  photos.textContent.includes("3 photographs queued"), "Photo queue appears when photos are queued");
check(await photoState({ total: 0, contexts: 0, available: false }) &&
  photos.textContent.includes("storage is unavailable"),
  "Photo queue appears when the browser cannot keep photos safe");

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(700);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
