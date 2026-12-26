// Pits by email, in the real assembled page under jsdom: Send a copy with its
// circles and its bar, Add from file with the chooser and by dropping, and the
// choice between two versions. The server is a stub that remembers what it was
// asked.  Run:  node tests/test_mail_ui.mjs  (needs `npm ci --prefix tests`)
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { pass++; console.log("PASS " + label); }
  else { fail++; console.log("FAIL " + label); }
}
const same = (a, b, label) => check(JSON.stringify(a) === JSON.stringify(b),
  `${label}${JSON.stringify(a) === JSON.stringify(b) ? "" : `\n     got ${JSON.stringify(a)}`}`);
const settle = (ms = 25) => new Promise(r => setTimeout(r, ms));
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();

const html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24 }).toString();

const NAMES = ["Skyway", "County Line", "Pine Flat", "Cinder Ridge"];
const PITS = NAMES.map((site, n) => ({ site_id: "s" + n, pit_id: site.toUpperCase(), site, location: "Grand Mesa",
  date: `2026-12-2${n}`, campaign: "WY2027", total_depth: 100, missing_attachments: 0 }));
const GOES = [["s0", 2, 4e6], ["s1", 0, 0], ["s2", 6, 3e7], ["s3", 1, 2e6]].map(([site_id, photos, photo_bytes]) =>
  ({ site_id, photos, photo_bytes, bytes: 2e5, sent: null, whole: false, received: site_id === "s3" }));

async function open({ pits = PITS, goes = GOES, sent = {}, edit = true, before = () => {} } = {}) {
  goes = goes.map(p => ({ ...p, ...sent[p.site_id] }));
  const page = { calls: [], pieces: [], clicks: [], errors: [], answers: {}, wait: {} };
  const vc = new VirtualConsole();
  vc.on("jsdomError", e => page.errors.push(e.message));
  const dom = new JSDOM(edit ? html : html.replace("const ENABLE_EDIT = true", "const ENABLE_EDIT = false"), {
    runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
      w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
      w.HTMLDialogElement.prototype.close = function (v) { if (v !== undefined) this.returnValue = v; this.open = false; this.dispatchEvent(new w.Event("close")); };
      w.HTMLAnchorElement.prototype.click = function () { page.clicks.push([this.getAttribute("href"), this.download]); };
      w.fetch = async (url, options = {}) => {
        const u = new URL(url, "http://localhost:8502"), where = u.pathname + u.search;
        const answer = (body, status = 200, headers = {}) => ({ ok: status < 400, status, headers: new w.Headers(headers),
          json: async () => JSON.parse(JSON.stringify(body)), blob: async () => new w.Blob(["zip"]) });
        if (/^\/api\/(send|add|backup\/compare)/.test(where)) {
          const post = options.method === "POST";
          if (options.body instanceof w.Blob) page.pieces.push(options.body.size);
          page.calls.push([where, post && typeof options.body === "string" ? JSON.parse(options.body) : null]);
          const key = where.replace(/\?.*/, "");
          if (page.wait[key]) await page.wait[key];
          let said = page.answers[key];
          if (Array.isArray(said)) said = said.length > 1 ? said.shift() : said[0];
          if (typeof said === "function") said = said(JSON.parse(options.body || "null"));
          if (said) return answer(said, said.status || 200, said.headers);
          if (key === "/api/send" && !post) return answer({ ok: true, pits: goes });
          if (key === "/api/send") return answer({ ok: true, id: "file", of: JSON.parse(options.body).site_ids.length });
          if (key === "/api/send/file/sent") {    // the server notes it: another browser knows it too
            const made = page.calls.findLast(([w, b]) => w === "/api/send" && b)[1];
            goes = goes.map(p => made.site_ids.includes(p.site_id) ? { ...p, sent: new Date().toISOString(), whole: made.photos || !p.photos } : p);
          }
          if (key === "/api/send/file/done") {
            const made = page.calls.findLast(([w, b]) => w === "/api/send" && b)[1].site_ids;
            return answer({ ok: true, name: `Ben ${made.length} pits 2026-12-26.zip`, size: 1.5e6, pits: made, left_out: [] });
          }
          if (key === "/api/add") return answer({ ok: true, id: "came" });
          return answer({ ok: true });
        }
        if (where === "/api/backup") return answer({ ok: true, state: "none" });
        if (u.pathname === "/api/pits") {
          const q = u.searchParams.get("q"), some = pits.filter(p => !q || p.site.toLowerCase().includes(q));
          return answer({ pits: some, total: some.length });
        }
        return answer({ ok: true, attachments: [], uploads: [], counts: {}, recovery: [], deleted: 0 });
      };
      before(w, page);
    } });
  Object.assign(page, { w: dom.window, d: dom.window.document, close: async () => { await settle(); dom.window.close(); } });
  // As a browser does it: a hidden element has the focus no longer.
  const real = Object.getOwnPropertyDescriptor(page.w.Document.prototype, "activeElement").get;
  Object.defineProperty(page.d, "activeElement", { get() { const el = real.call(this); return el && el.closest("[hidden]") ? this.body : el; } });
  page.w.IntersectionObserver ||= class { observe() {} unobserve() {} disconnect() {} };
  await settle(250);
  const $ = page.$ = q => page.d.querySelector(q);
  page.all = q => [...page.d.querySelectorAll(q)];
  page.shown = q => { const el = typeof q === "string" ? $(q) : q; for (let e = el; e; e = e.parentElement) if (e.hidden || page.w.getComputedStyle(e).display === "none") return false; return !!el; };
  page.on = () => page.all("#lib-list .lib-row").filter(r => r.getAttribute("aria-checked") === "true").map(r => r.dataset.site);
  page.goes = () => page.all("#lib-list .lib-row").map(r => text(r.querySelector(".send-goes")));
  page.row = id => $(`#lib-list .lib-row[data-site="${id}"]`);
  page.bar = () => [text($("#send-count")), text($("#send-note"))].filter(Boolean).join(" | ");
  page.toasts = () => page.all("#toasts .toast").map(text);
  page.asks = () => ($("#ask-new").open ? [text($("#ask-new-title")), $("#ask-new-text").textContent] : null);
  page.press = async q => { (typeof q === "string" ? $(q) : q).click(); await settle(); };
  page.key = async (key, more = {}) => { page.d.activeElement.dispatchEvent(new page.w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more })); await settle(); };
  page.send = async () => { await page.press("#send-btn"); };
  page.posted = path => page.calls.filter(([w, b]) => w === path && b).map(([, b]) => b);
  page.went = () => page.posted("/api/send/file/sent").length;
  page.file = (name, size = 3) => new page.w.File([new Uint8Array(size)], name.split("/").pop());
  page.add = async (...names) => { page.w.addFiles(names.map(n => ({ name: n, file: page.file(n) }))); await settle(60); };
  page.finds = (pits, more = {}) => { page.answers["/api/add/came/look"] = { ok: true, left_out: [], deleted: 0, pits: pits.map(([site_id, made_on = "Ben"]) =>
    ({ site_id, site: NAMES[site_id.slice(1)] || site_id, date: "2026-12-20", made_on })), ...more }; };
  page.becomes = results => results.forEach((r, n) => { page.answers[`/api/add/came/pit/${n}`] = typeof r === "string" ? { ok: true, result: r, message: "", photos_left_out: 0 } : r; });
  return page;
}

// ---------- which buttons Home has
{
  const p = await open();
  same([p.shown("#send-btn"), p.shown("#add-btn"), p.shown("#send-bar"), p.shown("#send-head")], [true, true, false, false],
    "Home offers to send a copy and to add from a file");
  p.w.openRecord();
  same([p.shown("#send-btn"), p.shown("#add-btn")], [false, false], "a pit does not");
  await p.close();
  const none = await open({ pits: [] });
  same([none.shown("#send-btn"), none.shown("#add-btn")], [false, true], "without a pit there is nothing to send, and a first one can be added");
  await none.close();
  const locked = await open({ edit: false });
  same([locked.shown("#send-btn"), locked.shown("#add-btn")], [false, false], "a server where pits cannot be opened offers neither");
  await locked.close();
}

// ---------- what is ticked at first, and choosing
{
  const now = new Date(), ago = (days, h = 12) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - days, h).toISOString();
  const all = await open({ sent: { s0: { sent: ago(1, 0), whole: true }, s1: { sent: "2026-02-12T12:00:00Z", whole: true }, s2: { sent: ago(0), whole: false } } });
  await all.send();
  same(all.goes(), ["Sent yesterday · 4.2 MB", "Sent 2026-02-12 · 200 KB", "Sent without photos · 30 MB", "Received · 2.2 MB"], "each row says when it went, also one whose photos did not");
  same(all.on(), ["s2"], "and that one is still ticked");
  await all.close();
  const p = await open({ sent: { s0: { sent: now.toISOString(), whole: true } } });
  await p.send();
  same(p.on(), ["s1", "s2"], "ticked are those new or changed since they were last sent, and not one that someone else sent");
  same(p.goes(), ["Sent today · 4.2 MB", "200 KB", "30 MB", "Received · 2.2 MB"], "each row says so, and how much it adds");
  same(p.bar(), "2 pits · 30 MB | Too large for most email. Send it as a link, or without photos.", "the bar counts them, and says when that is too much");
  same([p.shown("#lib-head"), p.shown("#send-head"), p.d.activeElement.id], [false, true, "send-title"], "its title takes the place of Pits, with the focus");
  await p.press("#send-switch");
  same([p.bar(), p.goes()[2]], ["2 pits · 400 KB", "200 KB"], "without photos it fits");
  await p.press(p.row("s2")); await p.press(p.row("s1"));
  same([p.on(), p.bar(), p.$("#send-down").disabled, p.shown("#send-photos")], [[], "No pits selected", true, false], "a press on a row takes it out");
  await p.press("#send-all");
  same([p.on().length, text(p.$("#send-all"))], [4, "Deselect all"], "Select all takes every pit");
  await p.press("#send-all");
  p.row("s0").click();
  p.row("s2").dispatchEvent(new p.w.MouseEvent("click", { bubbles: true, shiftKey: true })); await settle();
  same(p.on(), ["s0", "s1", "s2"], "Shift takes all between two presses");
  await p.press("#send-all"); await p.press("#send-all");
  p.$("#lib-q").value = "pine"; await p.w.loadPitList(); await settle();
  await p.press("#send-all");
  same([p.on(), p.bar(), text(p.$("#send-all"))], [["s2"], "1 pit · 200 KB", "Deselect all"], "in a search, Select all takes what it found");
  p.$("#lib-q").value = ""; await p.w.loadPitList(); await settle();
  same([p.on(), text(p.$("#send-all"))], [["s2"], "Select all"], "and the ticks stay when the search ends");
  p.$("#send-title").focus();
  await p.key("Escape");
  same([p.w.eval("_send"), p.row("s0").getAttribute("role"), p.all(".send-tick").length, p.d.activeElement.id, p.shown("#lib-head")],
    [null, null, 0, "send-btn", true], "Escape leaves the list as it was");
  same(p.calls.filter(([w]) => w !== "/api/send"), [], "and nothing was made");
  same(p.errors, [], "without an error");
  await p.close();
}

// ---------- the file
{
  const p = await open();
  await p.send();
  await p.press("#send-switch"); await p.press("#send-down"); await settle(80);
  same(p.calls.slice(1).map(([w]) => w), ["/api/send", "/api/send/file/pit/0", "/api/send/file/pit/1", "/api/send/file/pit/2", "/api/send/file/done", "/api/send/file/sent"],
    "the file is made a pit at a time, and CryoPit hears that it went");
  same(p.posted("/api/send"), [{ site_ids: ["s0", "s1", "s2"], photos: false }], "with what was ticked, and without photos");
  same(p.clicks, [["/api/send/file", "Ben 3 pits 2026-12-26.zip"]], "the browser downloads it");
  same(p.toasts(), ["Downloaded Ben 3 pits 2026-12-26. Attach it to your email."], "and the next step is said");
  await p.send();
  same([p.on(), p.goes()], [["s0", "s2"], ["Sent without photos · 4.2 MB", "Sent today · 200 KB", "Sent without photos · 30 MB", "Received · 2.2 MB"]], "the next time those are ticked whose photos have not gone");
  await p.press("#send-down"); await settle(80); await p.send();
  same([p.on(), p.goes()[0]], [[], "Sent today · 4.2 MB"], "and once they have, none is");
  // one could not go
  p.answers["/api/send/file/done"] = { ok: true, name: "Ben 1 pit 2026-12-26.zip", size: 1e5, pits: ["s3"],
    left_out: [{ site: "Pine Flat", date: "2026-12-22", message: "Its photo is gone." }] };
  await p.press(p.row("s3")); await p.press(p.row("s2")); await p.press("#send-down"); await settle(80);
  same(p.asks(), ["1 pit could not be copied", "Pine Flat · 2026-12-22: Its photo is gone."], "what is not in the file is said, and why");
  p.$("#ask-new").close(); await settle();
  p.answers["/api/send/file/done"] = { ok: true, name: "Ben 1 pit 2026-12-26.zip", size: 3e7, pits: ["s2"], left_out: [] };
  await p.send(); await p.press(p.row("s2")); await p.press("#send-down"); await settle(80);
  same(p.toasts().at(-1), "Downloaded Ben 1 pit 2026-12-26. Send it as a link.", "one that is too large for an email is not for an email");
  await p.close();
  const q = await open();
  q.answers["/api/send/file/done"] = { status: 409, ok: false, msg: "The disk is full." };
  await q.send(); await q.press("#send-down"); await settle(60);
  same([q.toasts(), !!q.w.eval("_send"), q.shown("#send-down"), q.clicks, q.went()],
    [["The disk is full."], true, true, [], 0], "a file that could not be made says why, and the choice is still there");
  await q.close();
}

// ---------- Stop while it is made, and a server that asks to wait
{
  const p = await open(); let go;
  p.wait["/api/send/file/pit/1"] = new Promise(r => { go = r; });
  await p.send(); p.$("#send-down").focus(); await p.press("#send-down"); await settle(40);
  same([p.bar(), p.shown("#send-stop"), p.shown("#send-down"), p.shown("#send-photos")], ["Preparing 2 of 3…", true, false, false], "it says how far it is");
  same(p.d.activeElement.id, "send-stop", "and the keyboard is on the button that took the place of the one pressed");
  await p.press(p.row("s3"));
  same(p.on(), ["s0", "s1", "s2"], "nothing changes meanwhile");
  await p.press("#send-stop"); p.answers["/api/send/file/pit/1"] = { status: 404, ok: false, msg: "This file is not here any more." }; go(); await settle(60);
  same(p.toasts(), [], "a step that comes too late is no error to show");
  same([p.clicks, p.calls.at(-1)[0], p.bar()], [[], "/api/send/file/cancel", "3 pits · 35 MB | Too large for most email. Send it as a link, or without photos."],
    "Stop stops it, and the file is thrown away");
  check(!p.calls.some(([w]) => w.endsWith("/pit/2") || w.endsWith("/done")), "the rest is not made");
  same(p.d.activeElement.id, "send-down", "the keyboard is back on Download");
  p.calls.length = 0; p.answers["/api/send/file/pit/1"] = null; p.wait["/api/send/file/pit/1"] = new Promise(r => { go = r; });
  await p.press("#send-down"); await settle(40); await p.press("#send-stop"); go(); await settle(60);
  same(p.calls.map(([w]) => w).slice(-2), ["/api/send/file/pit/1", "/api/send/file/cancel"], "it is thrown away once");
  // pressed before the server gave the file its number, and Download again at once
  p.calls.length = 0; delete p.wait["/api/send/file/pit/1"];
  p.wait["/api/send"] = new Promise(r => { go = r; }); p.answers["/api/send"] = [{ ok: true, id: "early", of: 3 }, { ok: true, id: "file", of: 3 }];
  await p.press("#send-down"); await p.press("#send-stop"); await p.press("#send-down"); go(); await settle(80);
  same([p.calls.filter(([w]) => w.includes("/early/")).map(([w]) => w), p.clicks.map(([w]) => w), p.toasts()],
    [["/api/send/early/cancel"], ["/api/send/file"], ["Downloaded Ben 3 pits 2026-12-26. Attach it to your email."]], "the first is thrown away, the second is made");
  await p.close();
  const q = await open();
  q.answers["/api/send/file/pit/0"] = [{ status: 429, headers: { "Retry-After": "0.05" } }, { ok: true }];
  const later = q.w.setTimeout; q.w.setTimeout = (fn, ms, ...rest) => later(fn, ms >= 1000 ? 5 : ms, ...rest);
  await q.send(); await q.press("#send-down"); await settle(120);
  same([q.calls.filter(([w]) => w.endsWith("/pit/0")).length, q.clicks.length], [2, 1], "a server with many requests is asked again, and it goes on");
  await q.close();
}

// ---------- Safari: straight into Mail
{
  const shared = [];
  const p = await open({ before(w) {
    w.GestureEvent = class {}; w.navigator.canShare = d => d.files[0].name.endsWith(".zip");
    w.navigator.share = async d => { shared.push(d.files[0].name); const e = shared.length === 1 ? "NotAllowedError" : shared.length === 2 ? "AbortError" : ""; if (e) throw new w.DOMException("", e); };
  } });
  await p.send();
  same([p.shown("#send-share"), p.shown("#send-down")], [true, true], "Safari can share it, and download it");
  p.$("#send-share").focus(); await p.press("#send-share"); await settle(80);
  same([p.bar().split(" |")[0], p.d.activeElement.id], ["Ready to share", "send-share"], "after a long wait it needs one more press");
  await p.press("#send-share"); await settle(40);
  check(!!p.w.eval("_send") && !p.went(), "a share sheet that was closed sent nothing");
  await p.press(p.row("s3")); await p.press(p.row("s3")); p.$("#send-share").focus();   // the file is made anew
  shared.length = 1; await p.press("#send-share"); await settle(80);
  same(p.d.activeElement.id, "send-share", "and the keyboard is where it was");
  await p.press("#send-share"); await settle(40);
  same([p.posted("/api/send").length, shared.length, p.went(), p.w.eval("_send"), p.toasts(), p.clicks], [2, 3, 1, null, ["3 pits shared."], []],
    "the file is made once for a choice, shared, and not downloaded too");
  await p.close();
  const q = await open({ before(w) { w.navigator.canShare = () => true; } });
  await q.send();
  same(q.shown("#send-share"), false, "Chrome says it can share a ZIP and then does not: it is not offered there");
  await q.close();
}

// ---------- Add from file: what goes to CryoPit, and what is said
{
  const p = await open();
  let pressed = 0; p.$("#add-file").click = () => { pressed++; };
  await p.press("#add-btn");
  same([pressed, !!p.$("#add-file").webkitdirectory], [1, false], "Add from file opens the file chooser");
  p.finds([["s0"], ["s1"], ["s0"]]); p.becomes(["added", "updated", "already"]);
  await p.add("Ben 3 pits.zip", "notes.txt");
  same(p.calls.map(([w]) => w), ["/api/add", "/api/add/came/piece?at=0", "/api/add/came/look", "/api/add/came/pit/0", "/api/add/came/pit/1", "/api/add/came/pit/2", "/api/add/came/done"],
    "a file goes there, its pits are added one by one, and it is cleared away");
  same(p.posted("/api/add/came/look"), [{ files: [["Ben 3 pits.zip", 3]] }], "what can be no pit does not go along");
  same(p.toasts(), ["1 pit added, 1 updated from Ben."], "a pit that came twice counts once");
  p.finds([["s0"]]); p.becomes(["already"]); await p.add("a.zip");
  same(p.toasts(), ["This pit is here already."], "one that is here already");
  p.finds([["s0", ""], ["s1", ""]]); p.becomes(["added", { ok: true, result: "added", photos_left_out: 3 }]); await p.add("a.zip");
  same(p.toasts(), ["2 pits added, without 3 photos."], "a copy without photos says so");
  p.finds([["s0"], ["s1", "Cleo"]]); p.becomes(["added", "added"]); await p.add("a.zip", "b.zip");
  same(p.toasts(), ["2 pits added."], "from two computers it names none");
  p.calls.length = 0; await p.add("IMG_1.jpg");
  same([p.toasts(), p.calls], [["There are no pits from CryoPit in IMG_1.jpg."], []], "a photo is no pit, and stays where it is");
  await p.close();
}
{
  const p = await open();
  p.w.addFiles([{ name: "big.zip", file: p.file("big.zip", (8 << 20) * 2 + 5) }]); p.finds([]); await settle(120);
  same([p.pieces, p.calls.filter(([w]) => w.includes("piece")).map(([w]) => w.split("at=")[1])], [[8388608, 8388608, 5], ["0", "8388608", "16777216"]],
    "a large file goes in pieces");
  p.pieces.length = 0; p.w.eval("_attachInfo.maxBytes = 1 << 20"); p.w.addFiles([{ name: "big.zip", file: p.file("big.zip", (2 << 20) + 7) }]); p.finds([]); await settle(120);
  same(p.pieces, [1 << 20, 1 << 20, 7], "no larger than a photo may be on this server");
  await p.close();
}

// ---------- what could not be added
{
  const p = await open();
  p.finds([["s0"], ["s1"]], { left_out: [{ name: "half.zip", message: "This ZIP is damaged." }] });
  p.becomes(["added", { ok: true, result: "left", message: "It is in Recently Deleted here." }]);
  await p.add("a.zip", "half.zip");
  same([p.asks(), p.toasts()], [["2 could not be added", "half.zip: This ZIP is damaged.\n\nCounty Line · 2026-12-20: It is in Recently Deleted here."], ["1 pit added from Ben."]],
    "what was left out is listed with its reason, beside what was added");
  p.$("#ask-new").close(); await settle();
  p.finds([], { left_out: [{ name: "cryopit.json", message: "This is only a part of the pit. Drop its whole folder here." }] });
  let folder = null; p.$("#add-file").click = () => { folder = p.$("#add-file").webkitdirectory; };
  await p.add("cryopit.json");
  same([p.asks()[0], text(p.$("#ask-new-archive"))], ["Nothing was added", "Choose the folder…"], "one file of an unpacked pit: its folder can be chosen instead");
  p.$("#ask-new").returnValue = "archive"; p.$("#ask-new").close(); await settle();
  same(folder, true, "and the chooser takes a folder");
  p.answers["/api/add"] = { status: 409, ok: false, msg: "The disk is full." }; await p.add("a.zip");
  same(p.toasts().at(-1), "The disk is full.", "what CryoPit says is said as it is");
  await p.close();
}

// ---------- changed on two computers
{
  const p = await open(), box = p.$("#keep");
  const both = { ok: true, result: "both", here: "2026-12-20 10:00:00", there: "2026-12-21T09:30:00Z", more: 3, photos_left_out: 0,
    differs: [{ what: "Total depth", here: "120 cm", there: "" }, { what: "Pit notes", here: "<b>x</b>", there: "y" }] };
  p.finds([["s0"], ["s1"], ["s2"]]);
  p.becomes([b => b.keep ? { ok: true, result: "updated", photos_left_out: 0 } : both, "added", b => b.keep ? { ok: true, result: "already", photos_left_out: 0 } : both]);
  await p.add("a.zip");
  same([box.open, text(p.$("#keep-title")), text(p.$("#keep-there-name")), p.toasts()], [true, "Skyway · 2026-12-20", "Ben", []], "the others are added first, then it is asked");
  same(p.all("#keep-rows tr").map(r => [...r.children].map(text)), [["Total depth", "120 cm", "—"], ["Pit notes", "<b>x</b>", "y"]], "both versions, side by side, as they were typed");
  check(text(p.$("#keep-more")) === "and 3 more" && p.shown("#keep-more"), "and how many more there are");
  check(/^2026-12-2[01] at /.test(text(p.$("#keep-here-when"))) && !/NaN|Invalid/.test(box.textContent), `when each was changed (${text(p.$("#keep-here-when"))})`);
  box.close("there"); await settle(40);
  same([box.open, text(p.$("#keep-title"))], [true, "Pine Flat · 2026-12-20"], "then the next one");
  box.close(""); await settle(60);
  same(p.calls.filter(([w, b]) => b && b.keep), [["/api/add/came/pit/0", { keep: "there" }]], "the choice goes to CryoPit, and Not now changes nothing");
  same(p.toasts(), ["1 pit added, 1 updated from Ben."], "the outcome counts both");
  // from the Backup page
  p.calls.length = 0;
  p.answers["/api/backup/compare"] = { ok: true, id: "came", left_out: [], deleted: 0, pits: [{ site_id: "s0", site: "Skyway", date: "2026-12-20", made_on: "Ben" }] };
  p.w.chooseVersion("ben", "s0"); await settle(50);
  same([box.open, p.posted("/api/backup/compare")], [true, [{ source: "ben", site_id: "s0" }]], "the same question about a copy on a drive");
  box.close("here"); await settle(60);
  same(p.calls.map(([w]) => w).slice(1), ["/api/add/came/pit/0", "/api/add/came/pit/0", "/api/add/came/done"], "with the same answer");
  same(p.errors, [], "without an error");
  await p.close();
}

// ---------- dropping
{
  const p = await open();
  const drag = (type, files, entries) => {
    const e = new p.w.Event(type, { bubbles: true, cancelable: true });
    e.dataTransfer = { types: ["Files"], files, dropEffect: "none", items: (entries || []).map(entry => ({ webkitGetAsEntry: () => entry })) };
    p.d.body.dispatchEvent(e); return [e.defaultPrevented, e.dataTransfer.dropEffect, p.d.body.classList.contains("dropping")];
  };
  same(drag("dragover", []), [true, "copy", true], "a file over Home: it can be dropped");
  await settle(750);
  check(!p.d.body.classList.contains("dropping"), "and the light goes out when it leaves");
  const file = name => ({ isFile: true, name, file: yes => yes(p.file(name)) });
  const folder = (name, inside) => ({ isFile: false, name, createReader() { let left = [inside, []]; return { readEntries: yes => yes(left.shift()) }; } });
  p.finds([["s0"], ["s1"]]); p.becomes(["added", "added"]);
  drag("drop", [], [folder("From Ben", [file("Read me.txt"), file("one.zip"), folder("WY_Two", [file("cryopit.json"), folder("csv", [file("a.csv")]), file("Icon")]), folder("Holiday", [file("us.jpg")])])]);
  await settle(80);
  same(p.posted("/api/add/came/look")[0].files.map(([n]) => n), ["From Ben/one.zip", "From Ben/WY_Two/cryopit.json", "From Ben/WY_Two/csv/a.csv", "From Ben/WY_Two/Icon"],
    "of a folder, only its ZIPs and the unpacked pits go to CryoPit");
  await p.send();
  same(drag("dragover", []), [true, "none", false], "not while choosing what to send");
  await p.key("Escape"); p.w.openRecord(); p.calls.length = 0;
  same([drag("dragover", []), drag("drop", [p.file("a.zip")])[0]], [[true, "none", false], true], "in a pit nothing happens, and the browser does not open the file in its place");
  await settle(50);
  same([p.calls, p.errors], [[], []], "and nothing goes to CryoPit");
  await p.close();
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
