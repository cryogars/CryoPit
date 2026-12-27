// Top bar: a breadcrumb, "CryoPit › <pit>", then the pit's actions.
// CryoPit (logo and name) is the one way Home: there is no separate Home
// button, nor the research-group label that used to sit beside the name. The
// pit crumb is form-only and reads "New pit" until Site and Date give an ID;
// the tab title follows it.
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

// The device's own light or dark, which a test can switch.
const device = { matches: true, addEventListener: (_, f) => { device.changed = f; }, removeEventListener() {} };
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push(e.message));
const dom = new JSDOM(html, {
  runScripts: "dangerously", url: "http://localhost:8502/",
  pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) {
    w.localStorage.setItem("cp-theme", "light");      // left by 1.0.0, which did not follow the device
    w.matchMedia = q => /prefers-color-scheme/.test(q) ? device : { matches: false, addEventListener() {}, removeEventListener() {} };
    w.fetch = () => Promise.resolve({ ok: true,
      json: () => Promise.resolve({ pits: [], total: 0, attachments: [], recovery: [] }) });
  },
});
await wait(700);
const w = dom.window, doc = w.document;

const bar = doc.querySelector(".topbar");
const order = [...bar.children].map(el =>
  el.classList.contains("tb-brand") ? "breadcrumb" : el.classList.contains("tb-right") ? "actions" : null).filter(Boolean);
check(order.join(",") === "breadcrumb,actions", `top bar reads breadcrumb, then actions (${order.join(", ")})`);

const crumbs = doc.querySelector(".topbar nav.tb-brand");
const homeLink = doc.getElementById("tb-home");
const pitCrumb = doc.getElementById("tb-pid");
check(crumbs && crumbs.getAttribute("aria-label") === "Breadcrumb", "the breadcrumb is a labelled nav");
check(homeLink && crumbs.contains(homeLink) && homeLink.type === "button" &&
  homeLink.querySelector(".cryopit-logo") && homeLink.querySelector(".tb-wordmark") &&
  homeLink.getAttribute("aria-label") === "CryoPit home",
  "the logo and CryoPit name form the Home crumb");
check(pitCrumb && crumbs.contains(pitCrumb) && pitCrumb.classList.contains("tb-form-only") &&
  pitCrumb.getAttribute("aria-current") === "page", "the pit crumb follows it, in the form view only");
check(!doc.getElementById("workspace-btn") &&
  ![...bar.querySelectorAll("button")].some(b => b.textContent.trim() === "Home"),
  "there is no separate Home button");
check(!doc.getElementById("tb-inst") && !bar.textContent.includes("CryoGARS"),
  "no research-group label in the top bar");
// The section-list button (narrow screens) opens a list inside the pit form,
// which is hidden on Home: there it did nothing, then the list was already
// open on entering a pit.
check(doc.getElementById("nav-toggle").classList.contains("tb-form-only"),
  "the section-list button belongs to the form view only");

// Home is the current page on Home; the tab says just CryoPit.
const onHome = () => doc.body.classList.contains("workspace-open") && !doc.getElementById("workspace").hidden
  && doc.getElementById("app-shell").hidden;
check(onHome() && homeLink.getAttribute("aria-current") === "page" && doc.title === "CryoPit",
  `Home: the CryoPit crumb is the current page and the tab reads CryoPit ("${doc.title}")`);

// In the form: the pit crumb names the pit, and so does the tab.
w.openRecord({ focus: false });
check(!homeLink.hasAttribute("aria-current") && pitCrumb.textContent === "New pit" &&
  doc.title === "New pit · CryoPit", `a new pit reads "New pit" ("${doc.title}")`);
doc.getElementById("site").value = "Upper Ridge";
doc.getElementById("date").value = "2026-02-15";
w.updateId();
check(pitCrumb.textContent === "UPPERRIDGE20260215" && doc.title === "UPPERRIDGE20260215 · CryoPit",
  `the pit crumb and tab take the pit's ID ("${doc.title}")`);
// A long ID that does not fit loses its middle: the day at its end always shows.
check([...pitCrumb.children].map(part => part.textContent).join("|") === "UPPERRIDGE2026|0215",
  "the crumb has the day in a part of its own");

// A jump in the index. The figure is drawn on the way to Profile and past it to
// Attachments, so its place is kept first, or the jump stops short of them.
{
  const main = doc.querySelector(".main"), figure = doc.getElementById("profile-wrap"), jumps = [];
  main.scrollTo = to => jumps.push(to);
  const jump = section => doc.querySelector(`.idx-item[data-t="${section}"]`).click();
  jump("s11");
  check(jumps.length === 1 && !figure.childElementCount, "no place is kept for the figure of an empty pit");
  if (!doc.querySelector("#s4 tbody tr")) w.addRow("t");
  const [height, temperature] = doc.querySelectorAll("#s4 tbody tr input");
  height.value = "100"; temperature.value = "-5";
  jump("s2");
  check(!figure.childElementCount, "nor for a jump that does not pass it");
  jump("s11");
  check(jumps.length === 3 && figure.querySelector(".pf-first"), "a jump to Attachments keeps the figure's place");
  w.figureCame();
  check(jumps.length === 4, "a taller figure came: the jump goes on");
  main.dispatchEvent(new w.Event("wheel", { bubbles: true }));
  w.figureCame();
  check(jumps.length === 4, "but not once the reader has scrolled");
  height.value = temperature.value = ""; figure.replaceChildren();
}
doc.getElementById("site").value = "";
w.updateId();
check(pitCrumb.textContent === "New pit" && doc.title === "New pit · CryoPit",
  "clearing Site returns the crumb to New pit");

// The CryoPit crumb goes from the pit form to Home.
homeLink.click();
check(onHome() && doc.title === "CryoPit" && homeLink.getAttribute("aria-current") === "page",
  "the CryoPit crumb goes from the pit form to Home");

// The stylesheet hides form-only chrome (the pit ID chip included) on Home.
const css = [...doc.querySelectorAll("style")].map(s => s.textContent).join("\n");
check(/body\.workspace-open \.tb-form-only\{display:none\}/.test(css),
  "form-only chrome, including the pit crumb, is hidden on Home");

// ---- Home cards: no small labels; status cards only when they have something.
for (const lbl of ["Your archive", "Operations", "This browser"])
  check(!doc.getElementById("workspace").textContent.includes(lbl), `no "${lbl}" label on Home`);
const attention = doc.getElementById("workspace-attention-card");
const photos = doc.getElementById("workspace-photo-card");
const hiddenByCss = el => w.getComputedStyle(el).display === "none";
w.eval("_renderWorkspaceRecovery")([], 0);
check(attention.hidden && hiddenByCss(attention), "Needs attention is hidden when nothing needs doing");
w.eval("_renderWorkspaceRecovery")([{ site_id: "s1", pit_id: "BANNER20261216", site: "Banner Open", updated_at: "2026-12-16" }], 0);
check(!attention.hidden && !hiddenByCss(attention) &&
  attention.textContent.includes("Banner Open"), "Needs attention appears when a pit needs recovery");
w.eval("_renderWorkspaceRecovery")([], 2);
check(!attention.hidden && attention.textContent.includes("2 files · marked in the list"),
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
  photos.textContent.includes("3 photos"), "Photo queue appears when photos are queued");
check(await photoState({ total: 0, contexts: 0, available: false }) &&
  photos.textContent.includes("Photos last only while this page is open"),
  "Photo queue appears when the browser cannot keep photos safe");

// Light or dark follows the device until the button is pressed, and again once
// it is pressed back.
{
  const theme = () => doc.documentElement.dataset.theme, kept = () => w.localStorage.getItem("cp-look");
  check(theme() === "dark" && kept() === null, "on a dark device the page starts dark, whatever 1.0.0 kept, and nothing is stored");
  check(html.indexOf("prefers-color-scheme") < html.indexOf("<style>"), "decided before the page is drawn: no white flash");
  device.matches = false; device.changed();
  check(theme() === "light", "the device turns light, and so does an open page");
  w.toggleTheme();
  check(theme() === "dark" && kept() === "dark", "the button wins over the device, and is remembered");
  device.matches = true; device.changed(); device.matches = false; device.changed();
  check(theme() === "dark", "whatever the device does meanwhile");
  w.toggleTheme();
  check(theme() === "light" && kept() === null, "pressed back to what the device has, it follows the device again");
}

check(errors.length === 0, `no page errors (${errors.join(" | ") || "none"})`);
await wait(700);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
