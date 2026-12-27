// Home's pit list, in the real assembled page under jsdom: what a row shows,
// grouping by campaign, search and its highlighting, paging, the keyboard,
// and keeping the list while a pit is open. The server is a stub over a few
// pits, filtering and paging the way /api/pits does.
// Run:  node tests/test_pit_list_ui.mjs  (needs `npm ci --prefix tests`)
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { pass++; console.log("PASS " + label); }
  else { fail++; console.log("FAIL " + label); }
}
const settle = (ms = 40) => new Promise(r => setTimeout(r, ms));

function render(env) {
  return execSync(
    `python3 -c "import sys; sys.path.insert(0,'.'); ` +
    `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
    { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24,
      env: { ...process.env, ...env } }).toString();
}

// In the server's order: a campaign's pits together, the newest pit's campaign first.
const PITS = [
  { site_id: "s1", pit_id: "PUTNEY20260304", site: "Putney", location: "Senator Beck Basin, CO",
    date: "2026-03-04", campaign: "WY2026", recorded_by: "D. Kim", surveyors: "D. Kim, A. Jones",
    pending_photos: 2, missing_attachments: 0, total_depth: 120, swe: 341.6 },
  { site_id: "s3", pit_id: "LSOS20251002", site: "LSOS", location: "Grand Mesa, CO",
    date: "2025-10-02", campaign: "WY2026", recorded_by: "A. Jones", surveyors: "A. Jones",
    pending_photos: 0, missing_attachments: 0 },
  { site_id: "s2", pit_id: "MESAMIDDLE20260212", site: "Mesa Middle", location: "Grand Mesa, CO",
    date: "2026-02-12", campaign: "SnowEx2026", recorded_by: "B. Lee", surveyors: "B. Lee, Émilie Roy",
    pending_photos: 1, missing_attachments: 1 },
  { site_id: "s4", pit_id: "BANNEROPEN20250218", site: "Banner Open", location: "Banner Summit, ID",
    date: "2025-02-18", campaign: "WY2025", recorded_by: "C. Morales", surveyors: "C. Morales, A. Jones",
    pending_photos: 0, missing_attachments: 0 },
  { site_id: "s5", pit_id: "MORESCREEK20250114", site: "Mores Creek Summit", location: "Mores Creek, ID",
    date: "2025-01-14", campaign: "WY2025", recorded_by: "P. Marshall", surveyors: "E. Park, B. Lee",
    pending_photos: 0, missing_attachments: 0 },
];
const PAGE = 4;   // the stub's page, so five pits take two
// Two archived pits for switching between them: A has a pit-wall photograph,
// B has none. attachDelay slows A's answers, as on a slow link.
const OPENED = Object.fromEntries(["pa", "pb", "pc"].map((id, i) => [id, {
  ok: true, site_id: id, pit_id: ["PHOTOA", "PLAINB", "PLAINC"][i], revision_id: "r-" + id,
  pit: { meta: { pit_id: ["PHOTOA", "PLAINB", "PLAINC"][i], location: "Grand Mesa, CO", site: "ABC"[i],
                 date: "2026-02-1" + i, total_depth: 100 },
         weather: {}, ground: {}, temperature: [], density: [], lwc: [], ssa: [], stratigraphy: [],
         instruments: [], ssa_calibration: {} } }]));
const PHOTOS = { pa: [{ attachment_id: 1, category: "pitwall", filename: "PHOTOA_pitwall_01.jpg", storage_status: "stored" }], pb: [], pc: [] };
const attachDelay = { pa: 0, pb: 0, pc: 0 };
const trashed = [{ site_id: "d1", pit_id: "SKYWAY20261002", site: "Skyway", location: "Grand Mesa, CO",
  date: "2026-10-02", deleted_at: "2026-12-20 08:00:00", days_left: 29 }];
const calls = [];
let slowQuery = null;
function stubFetch(window) {
  return async (url) => {
    const u = new URL(url, "http://localhost:8502");
    calls.push(u.pathname + u.search);
    const json = body => ({ ok: true, status: 200, json: async () => body });
    if (u.pathname === "/api/workspace") {
      return json({ recovery: [{ site_id: "r1", pit_id: "SWAMPANGEL20260302", site: "Swamp Angel",
        location: "Senator Beck Basin, CO", date: "2026-03-02", updated_at: "2026-12-18 08:00:00" }],
        missing_attachments: 1, deleted: 1 });
    }
    const load = u.pathname.match(/^\/api\/load\/(p[abc])$/);
    if (load) return json(OPENED[load[1]]);
    const att = u.pathname.match(/^\/api\/attachments\/(p[abc])$/);
    if (att) {
      await new Promise(r => setTimeout(r, attachDelay[att[1]]));
      const list = PHOTOS[att[1]];
      return json({ attachments: list, counts: list.length ? { pitwall: list.length } : {}, uploads: [] });
    }
    if (u.pathname === "/api/deleted") {
      return json({ pits: trashed.slice(), keep_days: 30 });
    }
    const restore = u.pathname.match(/^\/api\/deleted\/([^/]+)\/restore$/);
    if (restore) {
      const i = trashed.findIndex(p => p.site_id === restore[1]);
      if (i < 0) return { ok: false, status: 404, json: async () => ({ ok: false, msg: "That pit is no longer in Recently Deleted." }) };
      const [p] = trashed.splice(i, 1);
      return json({ ok: true, pit_id: p.pit_id });
    }
    if (u.pathname === "/api/pits") {
      const q = (u.searchParams.get("q") || "").toLowerCase();
      const offset = Number(u.searchParams.get("offset") || 0);
      if (q && q === slowQuery) await new Promise(r => setTimeout(r, 120));
      const hits = PITS.filter(p => !q || ["site", "location", "surveyors", "recorded_by", "date", "campaign", "pit_id"]
        .some(k => String(p[k] || "").toLowerCase().includes(q)));
      const pits = hits.slice(offset, offset + PAGE);
      return json({ pits, total: hits.length, limit: PAGE, offset, has_more: offset + pits.length < hits.length });
    }
    return json({ ok: true });
  };
}

function open(env, before = () => {}) {
  const errors = [];
  const vc = new VirtualConsole();
  vc.on("jsdomError", e => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message)));
  vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));
  const io = { callback: null, options: null };
  const dom = new JSDOM(render(env), {
    runScripts: "dangerously", url: "http://localhost:8502/", virtualConsole: vc, pretendToBeVisual: true,
    beforeParse(window) {
      window.fetch = stubFetch(window);
      window.Blob.prototype.arrayBuffer ||= function () { return new Promise((done, fail) => { const r = new window.FileReader(); r.onload = () => done(r.result); r.onerror = () => fail(r.error); r.readAsArrayBuffer(this); }); };   // jsdom has none
      window.confirm = () => true;
      window.HTMLDialogElement.prototype.showModal = function () { this.returnValue = "discard"; this.dispatchEvent(new window.Event("close")); };
      window.IntersectionObserver = class {
        constructor(cb, options) { io.callback = cb; io.options = options; }
        observe() {} unobserve() {} disconnect() {}
      };
      before(window);
    },
  });
  return { dom, window: dom.window, document: dom.window.document, errors, io };
}

const { window, document, errors, io } = open({ CRYOPIT_ENABLE_EDIT: "1" });
await settle(80);
const rows = () => [...document.querySelectorAll("#lib-list .lib-row")];
const groups = () => [...document.querySelectorAll("#lib-list .lib-group")].map(h => h.textContent);
const text = el => el ? el.textContent.replace(/\s+/g, " ").trim() : "";
const q = document.getElementById("lib-q");
const status = document.getElementById("lib-status");
const workspace = document.getElementById("workspace");
async function search(value) {
  q.value = value;
  q.dispatchEvent(new window.Event("input"));
  await settle(260);   // past the 180 ms pause after typing
}
function key(target, k, extra = {}) {
  target.dispatchEvent(new window.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...extra }));
}

check(errors.length === 0, "no runtime errors on load" + (errors.length ? " -> " + errors.slice(0, 2).join(" | ") : ""));

// ---------- what the list shows ----------
check(calls.includes("/api/pits?offset=0"), "Home asks for the first page, with no query, sort or filters");
check(rows().length === 4, `the first page is listed (${rows().length} rows)`);
{
  const [putney, lsos] = rows();
  check(text(putney.querySelector(".lib-depth")) === "120 cm · 342 mm SWE", "a row carries the pit's depth and SWE");
  check(!lsos.querySelector(".lib-depth"), "a pit with neither says nothing");
  check(document.getElementById("lib-first").hidden, "the first-pit steps are only for an empty Home");
}
const groupOf = row => row.closest(".lib-section").querySelector(".lib-group").textContent;
check(JSON.stringify(groups()) === JSON.stringify(["WY2026", "SnowEx2026", "WY2025"]),
  `grouped by campaign, in the server's order (${groups().join(", ")})`);
check(rows()[2].querySelector(".lib-title").textContent === "Mesa Middle" && groupOf(rows()[2]) === "SnowEx2026",
  "a pit whose campaign was changed from its water year is under the new one");
const putney = rows()[0];
check(text(putney.querySelector(".lib-title")) === "Putney", "a row leads with the site name");
check(text(putney.querySelector(".lib-sub")) === "Senator Beck Basin, CO · D. Kim, A. Jones",
  "then location and observers");
check(text(putney.querySelector(".lib-date")) === "2026-03-04", "and the observation date");
check(text(putney.querySelector(".lib-flag.pending")) === "2 photos to upload", "photos still expected are flagged");
check(!/archived/i.test(text(putney)) && !text(putney).includes("PUTNEY20260304"),
  "no ARCHIVED tag and no Pit ID on an ordinary row");
check(putney.tagName === "BUTTON" && putney.getAttribute("aria-label") ===
  "Putney, Senator Beck Basin, CO, 2026-03-04, 120 cm · 342 mm SWE, 2 photos to upload", "a row is a button with a readable name");
const mesa = rows()[2];
check(text(mesa.querySelector(".lib-flag")) === "1 file missing" && mesa.querySelector(".lib-flag.missing"),
  "missing files outrank photos to upload");
check(!document.querySelector("#lib-list .lib-why"), "no row repeats the campaign its heading gives");
check(text(status) === "5 pits", `the total shows under the list (${text(status)})`);
check(!document.querySelector("#section-index input"), "the sidebar holds no search; it lists the pit's sections");

// ---------- Needs attention ----------
const attention = document.getElementById("workspace-attention-card");
const recovery = document.getElementById("workspace-recovery");
check(!attention.hidden && document.getElementById("workspace-recovery-count").textContent === "2",
  "Needs attention shows an interrupted archive and the missing files");
check(text(recovery.children[0]).startsWith("Swamp Angel") && text(recovery.children[0]).includes("Archive interrupted"),
  "an interrupted pit is named by its site, as in the list");
check(text(recovery.children[0]).includes("Senator Beck Basin, CO · 2026-03-02") && !text(recovery.children[0]).includes("2026-12-18"),
  "with its observation date, as in the list, not when the archive stopped");
{
  const date = recovery.querySelector(".lib-nowrap"), style = date && window.getComputedStyle(date);
  check(date && date.textContent === "2026-03-02" && style.whiteSpace === "nowrap" && style.display !== "block",
    "the date stays whole, and on the same line, on a narrow screen");
}
check(recovery.children[1].tagName === "DIV" && text(recovery.children[1]).includes("1 file · marked in the list"),
  "missing files are a note, not a button that goes nowhere");
// jsdom has no IndexedDB, so the browser cannot keep queued photos: the one
// case where the photo card shows with nothing queued.
check(!document.getElementById("workspace-photo-card").hidden &&
  text(document.getElementById("workspace-photo-summary")).includes("Photos last only while this page is open"),
  "without durable photo storage, Home warns before anything is queued");

// ---------- paging ----------
check(io.options && io.options.root === workspace && io.options.rootMargin === "600px 0px",
  "the next page is fetched as the end of the list nears");
io.callback([{ isIntersecting: true }]);
await settle();
check(calls.includes("/api/pits?offset=4"), "the next page continues from the last row");
check(rows().length === 5 && groups().length === 3 && groupOf(rows()[4]) === "WY2025",
  "it is appended, and a pit of the same campaign joins that group");
io.callback([{ isIntersecting: true }]);
await settle();
check(calls.filter(c => c.startsWith("/api/pits")).length === 2, "nothing more is fetched at the end");

// ---------- search ----------
await search("lee");
check(calls.includes("/api/pits?offset=0&q=lee"), "typing searches on the server");
check(workspace.classList.contains("lib-searching"), "while searching, Continue and the attention cards step aside");
check(rows().length === 2 && [...document.querySelectorAll("#lib-list mark")].every(m => m.textContent === "Lee"),
  "matches are listed with the matched text marked");
check(text(status) === "2 pits match", `the status counts matches (${text(status)})`);

await search("banneropen2025");
const banner = rows()[0];
check(rows().length === 1 && text(banner.querySelector(".lib-why")) === "Pit ID BANNEROPEN20250218" &&
  text(banner.querySelector(".lib-why mark")) === "BANNEROPEN2025",
  "a match on something the row does not show says what matched");
check(banner.getAttribute("aria-label").endsWith("Pit ID BANNEROPEN20250218"), "and so does its readable name");
await search("marshall");
check(text(rows()[0].querySelector(".lib-why")) === "Recorded by P. Marshall", "so does a match on the recorder");
await search("snowex");
check(rows().length === 1 && text(document.querySelector("#lib-list .lib-group mark")) === "SnowEx" &&
  !rows()[0].querySelector(".lib-why"), "a match on the campaign is marked in its heading");
await search("zzz");
check(rows().length === 0 && status.classList.contains("empty") && text(status).startsWith("No pits match “zzz”"),
  "no matches says so, and what search looks in");

// A slow answer to an earlier query never replaces a later one.
slowQuery = "putney";
q.value = "putney"; const first = window.loadPitList();
q.value = "banner"; const second = window.loadPitList();
await Promise.all([first, second]); await settle(160);
check(rows().length === 1 && text(rows()[0].querySelector(".lib-title")) === "Banner Open",
  "a stale response is dropped");
slowQuery = null;

// ---------- keyboard ----------
await search("a");
key(q, "ArrowDown");
check(document.activeElement === rows()[0], "↓ from the search moves to the first pit");
key(document.activeElement, "ArrowDown");
check(document.activeElement === rows()[1], "↓ moves down the list");
key(document.activeElement, "ArrowUp"); key(document.activeElement, "ArrowUp");
check(document.activeElement === q, "↑ from the first pit returns to the search");
key(q, "Escape");
await settle();
check(q.value === "" && rows().length === 4 && !workspace.classList.contains("lib-searching"),
  "Esc clears the search and brings back the list");
const opened = [];
const realLoadPit = window.loadPit;
window.loadPit = (siteId, pitId) => { opened.push(siteId); };
rows()[2].click();
check(opened[0] === "s2", "clicking a row opens that pit by its site_id");
opened.length = 0;
key(q, "Enter");
await settle();
check(opened.length === 0, "Enter in an empty search opens nothing");
q.value = "mores"; key(q, "Enter");
await settle();
check(opened[0] === "s5", "Enter opens the first match");

q.blur(); document.body.focus();
key(document.body, "/");
check(document.activeElement === q, "/ puts the cursor in the search");
q.blur();
key(document.body, "k", { metaKey: true });
check(document.activeElement === q, "⌘K does too");
window.openRecord({ focus: false });
q.blur();
key(document.body, "/");
check(document.activeElement !== q, "but not while a pit is open");

// ---------- the list waits while a pit is open ----------
const before = calls.length;
window.openWorkspace({ focus: false });
await settle();
check(calls.slice(before).every(c => !c.startsWith("/api/pits")), "coming back Home keeps the list as it was");
window.openRecord({ focus: false });
window.pitsChanged();
await settle();
check(calls.slice(before).filter(c => c === "/api/workspace").length === 1 &&
  calls.slice(before).every(c => !c.startsWith("/api/pits")),
  "after an archive, Needs attention refreshes at once and the hidden list waits");
window.openWorkspace({ focus: false });
await settle();
check(calls.slice(before).some(c => c.startsWith("/api/pits")), "and the list refreshes when Home opens");

// ---------- the pit's state stays off Home ----------
window.refreshArchiveState();
check(["tb-st", "archive-btn"].every(id => document.getElementById(id).classList.contains("tb-form-only")),
  "how the open pit stands is for the form only, so Home never says it");

// ---------- Recently Deleted ----------
{
  const entry = document.getElementById("lib-trash");
  check(!entry.hidden && text(document.getElementById("lib-trash-count")) === "1",
    "Home shows Recently Deleted, with its count, when it holds a pit");
  const del = document.getElementById("pit-delete");
  window.setRecordMode("s1", "PUTNEY20260304");
  check(!del.hidden, "an archived pit has Delete Pit at the end of its form");
  window.setRecordMode("s1", "PUTNEY20260304", true);
  check(del.hidden, "not while its archive needs recovery");
  window.setRecordMode(null, null);
  check(del.hidden, "and a new form has none");
  window.openWorkspace({ focus: false });
  document.querySelector("#lib-trash .lib-row").click();
  await settle();
  check(workspace.classList.contains("in-trash") && !document.getElementById("trash-view").hidden,
    "the row opens Recently Deleted");
  const row = document.querySelector("#trash-list .trash-row");
  check(row && text(row.querySelector("strong")) === "Skyway" && text(row.querySelector(".trash-left")) === "29 days",
    "which lists the pit and the days it has left");
  calls.length = 0;
  row.querySelector(".trash-restore").click();
  await settle(80);
  check(calls.includes("/api/deleted/d1/restore"), "Restore asks the server to restore it");
  check(text(document.getElementById("trash-status")) === "Nothing in Recently Deleted.", "and the page empties");
  check([...document.querySelectorAll("#toasts .toast")].some(t => text(t) === "SKYWAY20261002 is back in Pits."),
    "saying where it went");
  // Recently Deleted open in two windows: the other one has just taken the pit.
  const said = s => [...document.querySelectorAll("#toasts .toast")].some(t => text(t) === s);
  trashed.push({ site_id: "d2", pit_id: "MESAWEST20261003", site: "Mesa West", location: "Grand Mesa, CO", date: "2026-10-03", days_left: 30 });
  await window.loadTrash();
  const late = document.querySelector("#trash-list .trash-restore");
  trashed.length = 0;
  late.click();
  await settle(80);
  check(said("That pit is no longer in Recently Deleted.") && !document.querySelector("#trash-list .trash-row"),
    "a pit another window took is said to be gone, and leaves this list too");
  const answer = window.fetch;
  window.fetch = async () => ({ ok: false, status: 500, json: async () => ({}) });
  await window.loadTrash();
  check(said("Recently Deleted could not be opened: error 500"), "a list that cannot be read says so in a sentence");
  window.fetch = async () => ({ ok: false, status: 503, json: async () => ({ ok: false, msg: "The server knows why." }) });
  for (const load of ["loadTrash", "loadWorkspaceSummary", "loadPitList"]) {
    document.querySelectorAll("#toasts .toast").forEach(t => t.remove());
    await window[load]();
    check(said("The server knows why."), `and ${load} passes on what the server says of it`);
  }
  window.fetch = async () => { throw new window.TypeError("Failed to fetch"); };
  check((await window._trashPost("/api/deleted/d2/restore")).msg === "CryoPit is not answering.",
    "and a server that is off is said the way the rest of the app says it");
  window.fetch = answer;
  document.querySelector(".page-back").click();
  check(!workspace.classList.contains("in-trash"), "‹ Pits goes back to the list");
}

// ---------- one pit's photographs stay out of the next pit's form ----------
{
  const row = name => [...document.querySelectorAll("#s9 tr")].find(r => r.textContent.includes(name));
  const lock = name => text(row(name)?.querySelector(".lock-note"));
  const yes = name => !!row(name)?.querySelector(".yn button.on")?.textContent.includes("Y");
  await realLoadPit("pa", "PHOTOA");
  await settle(80);
  check(lock("Pit pictures") === "1 pit-wall photo attached. Remove them to change this." && yes("Pit pictures"),
    "an opened pit's §9 locks Pit pictures on its photograph as soon as the list arrives");
  attachDelay.pa = 150;                   // A's next answer comes late
  window.refreshAttachUI();
  calls.length = 0;
  await realLoadPit("pb", "PLAINB");
  check(calls.filter(c => c === "/api/attachments/pb").length <= 2,
    `filling in a pit asks for its photographs once or twice, not once per §9 row (${calls.filter(c => c.startsWith("/api/attachments/")).length})`);
  check(!lock("Pit pictures") && !yes("Pit pictures"), "the next pit's §9 does not take the last pit's lock or its Y");
  await settle(300);                      // A's late answer has arrived
  check(!text(document.getElementById("attach-list")).includes("PHOTOA_pitwall_01.jpg") &&
        JSON.stringify(window.eval("_attachInfo.counts")) === "{}",
    "and a late answer for the last pit does not put its photograph in this one's list");
  check(!lock("Pit pictures") && !yes("Pit pictures"), "nor lock this pit's Pit pictures on it");
  attachDelay.pa = 0;
}

check(errors.length === 0, "no runtime errors" + (errors.length ? " -> " + errors.slice(0, 2).join(" | ") : ""));

// ---------- a photograph queued for one pit stays with it ----------
// Queued photographs wait in the browser (here an in-memory stand-in for its
// storage) until Archive, so one can be waiting for the pit left open.
{
  const kept = new Map();
  const storage = {
    async open() { return true; },
    async getByContext(key) { return [...kept.values()].filter(r => r.context_key === key).map(r => ({ ...r })); },
    async put(r, b) { kept.set(r.queue_id, { ...kept.get(r.queue_id), ...r, ...(b ? { bytes: b } : {}) }); }, async bytes(id) { return kept.get(id)?.bytes || null; }, async del(id) { kept.delete(id); },
    async clearContext(key) { for (const [id, r] of kept) if (r.context_key === key) kept.delete(id); },
    async rebind(from, to) { for (const [id, r] of kept) if (r.context_key === from) kept.set(id, { ...r, context_key: to }); },
  };
  const page = open({ CRYOPIT_ENABLE_EDIT: "1" }, w => { w.cryopitOutboxAdapter__test = storage; });
  await settle(80);
  const W = page.window, D = page.document;
  const row = name => [...D.querySelectorAll("#s9 tr")].find(r => r.textContent.includes(name));
  const lock = name => text(row(name)?.querySelector(".lock-note"));
  const yes = name => !!row(name)?.querySelector(".yn button.on")?.textContent.includes("Y");
  await W.loadPit("pb", "PLAINB"); await settle(80);
  const photo = new W.File([new Uint8Array([255, 216, 255, 224, 1, 2, 3, 4])], "queued.jpg", { type: "image/jpeg" });
  const queued = await W.queueAttachmentFiles("pitwall", [photo]);
  W.refreshAttachUI(); await settle(80);
  check(kept.size === 1 && lock("Pit pictures") === "1 pit-wall photo attached. Remove them to change this.",
    "a photograph queued for a pit locks its Pit pictures" + (queued.failed.length ? " -> " + queued.failed[0].msg : ""));
  await W.loadPit("pc", "PLAINC"); await settle(120);
  check(!lock("Pit pictures") && !yes("Pit pictures"), "the next pit's §9 does not take it from the last pit's queue");
  await W.loadPit("pb", "PLAINB"); await settle(120);
  check(lock("Pit pictures") === "1 pit-wall photo attached. Remove them to change this.",
    "and the photograph is still queued for its own pit");
  check(page.errors.length === 0, "no runtime errors with photographs queued" + (page.errors.length ? " -> " + page.errors[0] : ""));
}

// ---------- reopening turned off ----------
{
  calls.length = 0;
  const off = open({ CRYOPIT_ENABLE_EDIT: "0" });
  await settle(80);
  const d = off.document;
  check(d.getElementById("lib-search").hidden && !calls.some(c => c.startsWith("/api/pits")),
    "with reopening turned off there is no search and no list request");
  check(d.getElementById("lib-status").textContent === "Archived pits can’t be reopened on this server.",
    "and Home says why the list is empty");
  check(d.getElementById("lib-trash").hidden, "nor any Recently Deleted");
  off.window.setRecordMode("s1", "PUTNEY20260304");
  check(d.getElementById("pit-delete").hidden, "and an archived pit has no Delete Pit");
  check(off.errors.length === 0, "no runtime errors with reopening off");
}

if (fail) { console.error(`${fail} pit list UI tests failed`); process.exit(1); }
console.log(`${pass} pit list UI tests passed`);
