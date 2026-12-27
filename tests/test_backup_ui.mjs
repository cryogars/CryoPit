// The backup folder on Home, in the real assembled page under jsdom: the button
// in the top bar, the Backup page and the pits other computers offer. The server
// is a stub: what /api/backup answers is set by each part.
// Run:  node tests/test_backup_ui.mjs  (needs `npm ci --prefix tests`)
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { pass++; console.log("PASS " + label); }
  else { fail++; console.log("FAIL " + label); }
}
const settle = (ms = 20) => new Promise(r => setTimeout(r, ms));
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();

const html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24 }).toString();

const place = (name, kind = "drive", more = {}) =>
  ({ name, path: "/" + name, kind, in: "", writable: true, chosen: false, connected: true, ...more });
const source = (name, more = {}) => ({ id: name, name, mine: false, place: "KINGSTON", pits: 9,
  new: 0, changed: 0, arriving: 0, blocked: [], hidden: false, ...more });

// One page, with its own server.
async function open(state, { pits = [{ site_id: "s1", pit_id: "SKYWAY20261218", site: "Skyway",
  location: "Grand Mesa, CO", date: "2026-12-18", campaign: "WY2027" }] } = {}) {
  const page = { calls: [], posts: [], errors: [], refuse: null, folders: {}, opened: [] };
  page.say = s => { page.state = { ok: true, here: true, auto: true, state: "off", pits: 1, waiting: 0, place: null,
    saved_at: null, sources: [], wishes: [], adding: null, added: null, ...s }; };
  page.say(state);
  const vc = new VirtualConsole();
  vc.on("jsdomError", e => page.errors.push(e.message));
  const dom = new JSDOM(html, { runScripts: "dangerously", url: "http://localhost:8502/",
    pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
      w.fetch = async (url, options = {}) => {
        const u = new URL(url, "http://localhost:8502"), json = (body, status = 200) =>
          ({ ok: status < 400, status, headers: new w.Headers(), json: async () => JSON.parse(JSON.stringify(body)) });
        page.calls.push(u.pathname + u.search);
        if (u.pathname === "/api/backup") {
          const { places, ...rest } = page.state;
          return json(u.searchParams.get("places") && rest.here ? { ...rest, places: places || [] } : rest);
        }
        if (u.pathname === "/api/backup/folders") {
          const found = page.folders[u.searchParams.get("in")];
          return found ? json({ ok: true, ...found }) : json({ ok: false, msg: "That folder is not there any more." }, 409);
        }
        if (u.pathname.startsWith("/api/backup/")) {
          page.posts.push([u.pathname.slice(12), JSON.parse(options.body)]);
          if (page.then) page.then();
          if (page.hold) await page.hold;
          return page.refuse ? json({ ok: false, msg: page.refuse }, 409) : json({ ok: true });
        }
        if (u.pathname === "/api/pits") return json({ pits, total: pits.length });
        return json({ ok: true, pits: [], total: 0, attachments: [], uploads: [], counts: {}, recovery: [], deleted: 0 });
      };
    } });
  Object.assign(page, { w: dom.window, d: dom.window.document, close: async () => {
    await settle(); dom.window.eval("clearTimeout(_bkTimer)"); dom.window.close(); } });
  page.w.IntersectionObserver ||= class { observe() {} unobserve() {} disconnect() {} };
  await settle(250);
  const $ = page.$ = q => page.d.querySelector(q);
  page.all = q => [...page.d.querySelectorAll(q)];
  page.shown = el => { for (let e = el; e; e = e.parentElement) if (e.hidden || page.w.getComputedStyle(e).display === "none") return false; return !!el; };
  page.button = () => (page.shown($("#backup-btn")) ? text($("#backup-say")) + " [" + $("#backup-btn").dataset.state + "]" : "none");
  page.rows = (q = "#backup-places") => (page.shown($(q)) ? page.all(q + " .bk-row").map(r =>
    (r.classList.contains("is-chosen") ? "✓ " : "") + ([...r.querySelectorAll("strong,.bk-sub,.bk-end,.bk-main,.bk-why p")]
      .filter(e => page.shown(e) && !(e.tagName === "STRONG" && e.closest(".bk-why"))).map(text).filter(Boolean).join(" / ") || text(r))) : []);
  page.toasts = () => page.all("#toasts .toast").map(t => text(t));
  page.now = async s => { page.say(s); await page.w.refreshBackup(); };
  return page;
}
const same = (a, b, label) => check(JSON.stringify(a) === JSON.stringify(b), `${label}${JSON.stringify(a) === JSON.stringify(b) ? "" : `\n     got ${JSON.stringify(a)}`}`);

// ---------- a server for several people: nothing of it shows
{
  const p = await open({ state: "none" });
  same([p.button(), p.shown(p.$("#lib-offers")), p.shown(p.$("#lib-restore"))], ["none", false, false],
    "a shared server shows no backup button, no offers and no restore");
  const asked = p.calls.filter(c => c.startsWith("/api/backup")).length;
  await settle(600);
  check(p.calls.filter(c => c.startsWith("/api/backup")).length === asked, "and is not asked again and again");
  await p.close();
}

// ---------- how often Home asks
{
  const p = await open({ state: "done", place: place("KINGSTON") });
  const later = p.w.setTimeout, waits = [];
  p.w.setTimeout = (fn, ms, ...rest) => { if (fn === p.w._bkAgain) waits.push(ms); return later(fn, ms, ...rest); };
  await p.w.refreshBackup();
  check(waits.length === 1 && waits[0] <= 3000, `a drive that is plugged in shows in seconds: Home asks again after ${waits} ms`);
  await p.close();
}

// ---------- choosing a place, and what is said from then on
{
  const both = [place("KINGSTON"), place("OneDrive (BoiseState)", "cloud")];
  const p = await open({ places: both });
  same(p.button(), "Back up [off]", "before a place is chosen the button offers to back up");
  p.$("#backup-btn").focus(); p.$("#backup-btn").click(); await settle();
  check(p.shown(p.$("#backup-view")) && !p.shown(p.$("#lib-list")) && p.d.activeElement.id === "backup-title",
    "it opens the Backup page in place of the list, at its title");
  same(p.rows(), ["KINGSTON", "OneDrive (BoiseState) / Needs internet", "Another folder…", "✓ Off"],
    "the drives, the cloud folders, any other folder, and off");
  same(p.all("#backup-places [aria-pressed]").map(r => r.getAttribute("aria-pressed")), ["false", "false", "true"],
    "which one is chosen is said to a screen reader too");
  check(!p.all("#backup-places input").length, "no radio buttons: there an arrow key alone would start a copy");

  const [stick] = p.all("#backup-places .bk-place");
  stick.focus();
  p.then = () => { p.midway = p.rows(); };
  p.say({ state: "copying", done: 0, of: 12, pits: 12, waiting: 12, place: both[0], places: [{ ...both[0], chosen: true }, both[1]] });
  stick.click(); await settle();
  same(p.posts, [["place", { path: "/KINGSTON" }]], "pressing a place chooses it, once");
  check(p.midway[0].startsWith("✓ ") && p.midway.at(-1) === "Off", "its check mark does not wait for the answer");
  same([p.button(), p.rows()[0]], ["Backing up 1 of 12 [busy]", "✓ KINGSTON / 12 pits / 1 of 12"],
    "the button and the row count the pits alike");
  stick.click(); await settle();
  check(p.posts.length === 1, "pressing the chosen place again does nothing");
  await p.now({ state: "copying", done: 11, of: 12, pits: 12, waiting: 1, place: both[0], places: [{ ...both[0], chosen: true }, both[1]] });
  same(p.button(), "Backing up 12 of 12 [busy]", "and go on counting");
  check(p.d.activeElement === stick && stick.isConnected, "asking again leaves the focus where it is");

  const at = new Date(); at.setHours(9, 5, 0, 0);
  const done = { state: "done", pits: 12, saved_at: at.toISOString(), place: both[0], places: [{ ...both[0], chosen: true }, both[1]] };
  await p.now(done);
  same(p.button(), "Backed up [done]", "then it is backed up");
  check(/^✓ KINGSTON \/ 12 pits, today at 0?9[:.]05.*\/ Backed up$/.test(p.rows()[0]), `with the time (${p.rows()[0]})`);
  same([1, 2].map(n => p.w._bkWhen(new Date(at.getTime() - n * 864e5).toISOString()).split(" at ")[0]),
    ["yesterday", (d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`)(new Date(at.getTime() - 2 * 864e5))],
    "yesterday is said so, an earlier day as its date");

  const row = async s => { await p.now({ ...done, saved_at: null, ...s }); return [p.button(), p.rows()[0]]; };
  const gone = [{ ...both[0], chosen: true, connected: false }, both[1]];
  same(await row({ state: "away", places: gone }), ["Backed up [done]", "✓ KINGSTON / 12 pits / Not connected"],
    "with the drive away, pits that are on it are still backed up");
  same(await row({ state: "away", waiting: 1, places: gone }), ["1 pit not backed up [wait]", "✓ KINGSTON / 1 pit to copy when it is back / Not connected"],
    "and one that is not says so, without a warning");
  same(await row({ state: "problem", waiting: 3, message: "KINGSTON is full. Make room on it, or choose another place." }),
    ["3 pits not backed up [stuck]", "✓ KINGSTON / KINGSTON is full. Make room on it, or choose another place."],
    "what went wrong, and what to do, stands with the place");
  same(await row({ state: "problem", message: "The backup could not go on. CryoPit tries again." }),
    ["Check backup [stuck]", "✓ KINGSTON / The backup could not go on. CryoPit tries again."],
    "a problem is never called backed up");
  same((await row({ place: both[1], places: [{ ...both[1], chosen: true }] }))[1], "✓ OneDrive (BoiseState) / 12 pits. Uploads when this computer is online. / Backed up",
    "a cloud folder reaches the cloud only online");
  same(p.rows()[1], "Plug in a USB drive and it appears here.", "without a drive it says that one can be plugged in");
  const own = place("Field notes", "folder");
  same((await row({ place: own, places: [{ ...own, chosen: true }] }))[1], "✓ Field notes / 12 pits. On this computer’s own disk, so lost with it. / Backed up",
    "and a folder on the same disk is no help when the laptop is lost");
  const team = place("SnowEx 2027", "cloud", { in: "OneDrive (BoiseState)" });
  same((await row({ place: team, places: [{ ...team, chosen: true }] }))[1].split(" / ")[0], "✓ SnowEx 2027 in OneDrive (BoiseState)",
    "a folder inside a cloud folder says which");

  // Pits that could not be copied
  p.w.loadPit = (...args) => p.opened.push(args);
  await p.now({ ...done, state: "problem", waiting: 1, not_copied: [{ site_id: "s1", site: "Skyway", date: "2026-12-18",
    message: "SKYWAY20261218 is missing a photo that the backup still has. Restore it below, or delete it in Attachments." }] });
  same(p.rows()[0].split(" / ")[1], "1 pit could not be copied. See below.", "one pit that cannot be copied is told apart from the place");
  same(p.rows("#backup-left-list"), ["Skyway · 2026-12-18 / SKYWAY20261218 is missing a photo that the backup still has. Restore it below, or delete it in Attachments."],
    "with the reason");
  p.$("#backup-left-list button").click();
  same(p.opened, [["s1", "Skyway"]], "and opens when pressed");

  // A refusal
  p.refuse = "Choose a place outside CryoPit-data. A copy in there is lost with it."; p.then = null;
  await p.now(done); p.posts.length = 0;
  p.all("#backup-places .bk-place")[1].click(); await settle();
  check(p.toasts().includes(p.refuse) && p.rows()[0].startsWith("✓ KINGSTON") && !p.rows()[1].startsWith("✓"),
    "a place that cannot be used says why, and the old one stays chosen");
  p.refuse = null;

  // Back, and the ways out
  p.$("#backup-view .page-back").click();
  check(p.shown(p.$("#lib-list")) && !p.shown(p.$("#backup-view")) && p.d.activeElement.id === "backup-btn", "‹ Pits goes back to the list");
  p.$("#backup-btn").click(); p.$("#tb-home").click();
  check(p.shown(p.$("#lib-list")) && !p.shown(p.$("#backup-view")), "so does CryoPit in the top bar");
  p.$("#backup-btn").click(); p.w.openTrash();
  check(p.shown(p.$("#trash-view")) && !p.shown(p.$("#backup-view")), "one page of Home shows at a time");
  p.$("#backup-btn").click(); p.w.openRecord();
  same([p.button(), p.shown(p.$("#app-shell"))], ["none", true], "in a pit the button gives way to Archive");
  p.w.openWorkspace();
  check(p.shown(p.$("#lib-list")) && !p.shown(p.$("#backup-view")), "and Home opens at its list again");
  same(p.errors, [], "no script errors");
  await p.close();
}

// ---------- Back up automatically, off: a stick plugged in for something else stays as it is
{
  const stick = place("KINGSTON"), chosen = { place: stick, places: [{ ...stick, chosen: true }] };
  const p = await open({ auto: false, state: "done", pits: 3, waiting: 2, ...chosen });
  same(p.button(), "2 pits not backed up [wait]", "Home says what is not copied");
  p.$("#backup-btn").click(); await settle();
  const now = p.$("#backup-now"), how = () => (p.shown(now) ? (now.disabled ? "off" : "on") : "none");
  const sw = p.$("#backup-switch"), set = () => (p.shown(sw) ? (sw.checked ? "on" : "off") : "none");
  same([how(), set(), text(now), text(p.$("#backup-auto")), p.rows()[0]],
    ["on", "off", "Back up now", "Back up automatically", "✓ KINGSTON / 2 pits to copy"],
    "the Backup page has the button that copies them");
  p.say({ auto: false, state: "copying", done: 0, of: 2, pits: 3, waiting: 2, ...chosen });
  now.click(); now.click(); await settle();
  same([p.posts, how(), p.button()], [[["now", {}]], "off", "Backing up 1 of 2 [busy]"], "one press, one backup");
  await p.now({ auto: false, state: "done", pits: 3, ...chosen });
  same([how(), p.button(), p.rows()[0]], ["on", "Backed up [done]", "✓ KINGSTON / 3 pits / Backed up"], "and then they are backed up");
  await p.now({ auto: false, state: "away", pits: 3, waiting: 1, place: stick, places: [{ ...stick, chosen: true, connected: false }] });
  same([how(), p.rows()[0]], ["off", "✓ KINGSTON / 1 pit to copy / Not connected"], "without the stick there is nothing to press, and no promise");
  await p.now({ auto: false, state: "problem", pits: 3, waiting: 1, message: "KINGSTON is full. Make room on it, or choose another place.", ...chosen });
  same(how(), "on", "after a problem it can be pressed again");
  await p.now({ auto: false, state: "off", pits: 3, places: [stick] });
  same([how(), set()], ["none", "none"], "with Backup off there is nothing to press, and nothing to do by itself");
  await p.now({ state: "done", pits: 3, waiting: 1, ...chosen });
  same([how(), set()], ["none", "on"], "where CryoPit copies by itself there is no such button");

  // The switch. What it was just set to shows at once, also while an older answer comes in.
  let answer; p.posts.length = 0; p.hold = new Promise(r => { answer = r; });
  sw.click();
  same([p.posts, how(), set()], [[["auto", { on: false }]], "on", "off"], "turned off, Back up now is there at once");
  await p.now({ state: "done", pits: 3, ...chosen });
  same([how(), set()], ["on", "off"], "and stays while the page asks how things are");
  p.say({ auto: false, state: "done", pits: 3, ...chosen }); answer(); await settle();
  same([how(), set()], ["on", "off"], "it is off");
  p.hold = null; p.refuse = "Do this on the computer CryoPit runs on."; p.posts.length = 0;
  sw.click(); await settle();
  same([p.posts, set(), p.toasts().includes(p.refuse)], [[["auto", { on: true }]], "off", true], "when it cannot be set, it goes back and says why");
  p.refuse = null;
  await p.now({ here: false, auto: false, state: "done", pits: 3, waiting: 1, place: { name: "KINGSTON", kind: "drive", in: "" } });
  same([how(), set()], ["on", "none"], "from a phone, a backup can be asked for; the switch is on the computer");
  same(p.errors, [], "no script errors");
  await p.close();
}

// ---------- another folder
{
  const p = await open({ places: [] });
  p.folders = {
    "": { path: "", name: "", up: null, folders: [{ path: "/me", name: "me" }] },
    "/me": { path: "/me", name: "me", up: "", folders: [{ path: "/me/<b>x</b>", name: "<b>x</b>" }, { path: "/me/gone", name: "gone" }] },
    "/me/<b>x</b>": { path: "/me/<b>x</b>", name: "<b>x</b>", up: "/me", folders: [] } };
  p.$("#backup-btn").click(); await settle();
  same(p.rows(), ["Plug in a USB drive and it appears here.", "Another folder…", "✓ Off"], "with nothing connected there is still any folder");
  const press = async name => { p.all("#backup-picker button").find(b => text(b) === name).click(); await settle(); };
  const shows = () => p.all("#backup-picker button,#backup-picker .bk-hint").map(text);
  p.$(".bk-other").click(); await settle();
  same([shows(), p.shown(p.$("#backup-places"))], [["me", "Cancel"], false], "it begins where the folders are");
  await press("me");
  same(shows(), ["me", "<b>x</b>", "gone", "Cancel", "Use this folder"], "goes in one level at a time");
  check(!p.$("#backup-picker b") && p.$("#backup-picker").contains(p.d.activeElement), "a folder's name is text, and the focus goes along");
  await press("gone");
  check(p.toasts().includes("That folder is not there any more.") && shows()[0] === "me", "a folder that is gone says so, and stays where it was");
  await press("<b>x</b>");
  same(shows(), ["<b>x</b>", "No folders in here.", "Cancel", "Use this folder"], "an empty one can be used too");
  await press("<b>x</b>");
  same(shows()[0], "me", "its name leads back out");
  await press("Cancel");
  check(p.shown(p.$("#backup-places")) && !p.shown(p.$("#backup-picker")) && p.d.activeElement === p.$(".bk-other") && !p.posts.length,
    "Cancel changes nothing");
  p.$(".bk-other").click(); await settle();
  p.$("#backup-picker button").dispatchEvent(new p.w.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  check(!p.shown(p.$("#backup-picker")), "nor does Escape");
  p.$(".bk-other").click(); await settle(); await press("me"); await press("Use this folder");
  same(p.posts, [["place", { path: "/me" }]], "Use this folder chooses it");
  same(p.errors, [], "no script errors");
  await p.close();
}

// ---------- pits of other computers
{
  const maria = source("Maria’s MacBook", { new: 3, changed: 1 });
  const p = await open({ sources: [maria], places: [place("KINGSTON")] });
  const card = "#lib-offers-list";
  same(p.rows(card), ["Maria’s MacBook / 3 new pits, 1 changed · KINGSTON / Add"], "Home offers what a connected drive has, with nothing to set up");
  p.$(card + " .bk-x").click(); await settle();
  same(p.posts, [["hide", { source: maria.id }]], "Not now sends it away");
  await p.now({ sources: [{ ...maria, hidden: true }], places: [place("KINGSTON")] });
  check(!p.shown(p.$("#lib-offers")), "from Home");
  p.$("#backup-btn").click(); await settle();
  same(p.rows("#backup-others-list"), ["Maria’s MacBook / 3 new pits, 1 changed / Add"], "the Backup page still has it");
  p.$("#backup-view .page-back").click();

  await p.now({ sources: [maria] });
  p.posts.length = 0;
  const asked = p.calls.filter(c => c.startsWith("/api/pits")).length;
  p.say({ sources: [maria], wishes: [maria.id] });
  p.$(card + " .bk-main").click(); await settle();
  same([p.posts, p.rows(card), p.$(card + " .bk-main").disabled, p.shown(p.$(card + " .bk-x"))],
    [[["add", { source: maria.id }]], ["Maria’s MacBook / 3 new pits, 1 changed · KINGSTON / Waiting"], true, false],
    "Add asks for them once, and can then be neither pressed again nor sent away");
  await p.now({ sources: [maria], wishes: [maria.id], adding: { source: maria.id, done: 1, of: 4 } });
  same(p.rows(card), ["Maria’s MacBook / 3 new pits, 1 changed · KINGSTON / 2 of 4"], "it counts them");
  const added = { id: "a1", source: maria.id, name: "Maria’s MacBook", added: 3, updated: 1, left_out: [] };
  await p.now({ sources: [{ ...maria, new: 0, changed: 0 }], added }); await settle();
  same([p.toasts(), p.shown(p.$("#lib-offers"))], [["3 pits added, 1 updated from Maria’s MacBook."], false], "says so when they are here");
  check(p.calls.filter(c => c.startsWith("/api/pits")).length > asked, "and the list shows them");
  p.$("#toasts .toast-x").click();
  await p.now({ sources: [], added }); await p.now({ sources: [], added });
  same(p.toasts(), [], "once");
  const own = { ...added, mine: true, name: "Ibrahim’s MacBook" };
  await p.now({ sources: [], added: { ...own, id: "m1", added: 1, updated: 1 } });
  same(p.toasts(), ["2 pits restored."], "from this computer’s own backup they are restored");
  p.$("#toasts .toast-x").click();
  await p.now({ sources: [], added: { ...own, id: "m2", added: 0, updated: 1, of: 4, gone: "KINGSTON" } });
  same(p.toasts(), ["KINGSTON was disconnected. 1 of 4 pits was restored."], "also when the drive was pulled out");
  p.$("#toasts .toast-x").click();
  await p.now({ sources: [], added: { ...added, id: "a1b", added: 1, updated: 0, of: 4, gone: "KINGSTON" } });
  same(p.toasts(), ["KINGSTON was disconnected. 1 of 4 pits was added."], "a drive pulled out in the middle is said as what it is");
  p.$("#toasts .toast-x").click();
  await p.now({ sources: [], added: { ...added, id: "a1c", added: 0, updated: 0, of: 4, gone: "KINGSTON" } });
  same(p.toasts(), ["KINGSTON was disconnected. No pits were added."], "also when it had not begun");
  p.$("#toasts .toast-x").click();

  // What could not be added
  const left = [{ site: "Mesa West", date: "2026-03-20", message: "Changed both here and on the laptop." }];
  const blocked = { ...maria, new: 0, changed: 0, blocked: left };
  await p.now({ sources: [blocked], added: { ...added, id: "a2", added: 1, updated: 0, left_out: left } });
  same(p.toasts(), ["1 pit added from Maria’s MacBook. 1 pit could not be added.Show"], "a pit that could not be added is said too");
  p.$("#toasts .toast-act").click(); await settle();
  same(p.rows("#backup-others-list"), ["Maria’s MacBook / 9 pits, nothing new / Mesa West · 2026-03-20 Changed both here and on the laptop."],
    "Show opens the Backup page, where the reason is, once");
  same(["new", "changed", "arriving", "pits"].map(k => p.w._offerText(source("x", { pits: 0, [k]: 1 }))),
    ["1 new pit", "1 pit changed", "1 still arriving", "1 pit, nothing new"], "one pit is one pit");
  same(p.w._offerText(source("x", { pits: 0 })), "No pits yet", "a computer without pits says so");
  await p.now({ sources: [source("Lab", { mine: true, new: 2, changed: 1 }), source("<i>x</i>", { new: 1 })] });
  same(p.rows("#backup-others-list"), ["This computer’s backup / 3 pits to restore / Restore", "<i>x</i> / 1 new pit / Add"],
    "what this computer lost comes back from its own backup; a name is text");
  same(p.errors, [], "no script errors");
  await p.close();

  const q = await open({ sources: [], added });
  same(q.toasts(), [], "pits added before the page was opened are not told again");
  await q.close();
}

// ---------- a phone, and an empty CryoPit
{
  const p = await open({ here: false, sources: [source("Maria’s MacBook", { new: 1 })] });
  same([p.button(), p.rows("#lib-offers-list").length], ["none", 1], "on a phone there is no place to choose, but pits can be added");
  await p.now({ here: false, state: "done", pits: 2, place: { name: "KINGSTON", kind: "drive", in: "" } });
  same(p.button(), "Backed up [done]", "and it sees how the backup stands");
  p.$("#backup-btn").click(); await settle();
  same([p.rows(), p.shown(p.$("#backup-note")), p.shown(p.$("#backup-note-away"))], [["✓ KINGSTON / 2 pits / Backed up"], false, true],
    "with the place, and where to choose another");
  check(!p.$("#backup-places button"), "which is not here");
  same(p.errors, [], "no script errors");
  await p.close();

  const q = await open({}, { pits: [] });
  check(q.shown(q.$("#lib-first")) && q.shown(q.$("#lib-restore")), "a CryoPit without a pit offers to restore from a backup");
  q.$("#lib-restore").click(); await settle();
  check(q.shown(q.$("#backup-view")), "on the Backup page");
  await q.close();
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
