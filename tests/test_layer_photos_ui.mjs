// A layer's photographs stay with its row while its depths are corrected, in the
// real assembled page under jsdom: what the row and Attachments show, what goes
// to CryoPit at Archive, and what a draft, a paste and another device do to it.
// Run:  node tests/test_layer_photos_ui.mjs  (needs `npm ci --prefix tests`)
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

let pass = 0, fail = 0;
const same = (a, b, label) => {
  const ok = JSON.stringify(a) === JSON.stringify(b);
  if (ok) { pass++; console.log("PASS " + label); }
  else { fail++; console.log(`FAIL ${label}\n     got  ${JSON.stringify(a)}\n     want ${JSON.stringify(b)}`); }
};
const settle = (ms = 25) => new Promise(r => setTimeout(r, ms));
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();

const html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: new URL("..", import.meta.url).pathname, maxBuffer: 1 << 24 }).toString();

const PIT = layers => ({ site_id: "s1",
  meta: { pit_id: "RIDGE20260210", location: "Grand Mesa, CO", site: "Ridge", campaign: "WY2026", date: "2026-02-10",
    recorded_by: "Ana", surveyors: "Ben", total_depth: 100, density_resolution_method: "interval_precedence" },
  weather: {}, ground: {}, temperature: [], density: [], lwc: [], ssa: [], ssa_calibration: {}, instruments: [],
  stratigraphy: layers.map(([top, bottom]) => ({ top, bottom, gtype: "", hardness: "", wetness: "", comments: "" })) });
let number = 0;
const stored = (top, bottom, filename) => ({ attachment_id: ++number, category: "stratigraphy", filename, top_cm: top, bottom_cm: bottom,
  storage_status: "stored", v: "v" });
const JPG = [0xff, 0xd8, 0xff, 0xd9];

// server: what the pit is there, and its photographs
async function open({ layers = [[62, 45], [45, 30], [30, 0]], photos = [], uploads = [], queue = [], storage = {}, load = true } = {}) {
  const page = { sent: [], uploaded: [], errors: [], photos, uploads, version: 1, answer: null, rows: new Map(queue.map(q => [q.queue_id, q])) };
  const vc = new VirtualConsole();
  vc.on("jsdomError", e => page.errors.push(e.message));
  const dom = new JSDOM(html, { runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      Object.entries(storage).forEach(([k, v]) => w.localStorage.setItem(k, v));
      w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
      w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
      w.HTMLDialogElement.prototype.close = function (v) { if (v !== undefined) this.returnValue = v; this.open = false; this.dispatchEvent(new w.Event("close")); };
      w.cryopitOutboxAdapter__test = {
        async open() {}, async getByContext(key) { return [...page.rows.values()].filter(r => r.context_key === key).map(r => ({ ...r })); },
        async summarizeAll() { return { total: page.rows.size, contexts: 1 }; },
        async put(r, b) { page.rows.set(r.queue_id, { ...page.rows.get(r.queue_id), ...r, ...(b ? { bytes: b } : {}) }); }, async bytes(id) { return page.rows.get(id)?.bytes || null; }, async del(id) { page.rows.delete(id); },
        async clearContext() {}, async rebind(from, to) { page.rows.forEach(r => { if (r.context_key === from) r.context_key = to; }); },
      };
      w.URL.createObjectURL = () => "blob:x"; w.URL.revokeObjectURL = () => {};
      w.File.prototype.arrayBuffer = async function () { return Uint8Array.from(JPG).buffer; };
      w.fetch = async (url, options = {}) => {
        const u = new URL(url, "http://localhost:8502"), p = u.pathname;
        const answer = (body, status = 200) => ({ ok: status < 400, status, headers: new w.Headers(), json: async () => JSON.parse(JSON.stringify(body)) });
        if (p === "/api/load/s1") return answer({ ok: true, site_id: "s1", pit_id: "RIDGE20260210", revision_id: `v${page.version}`, pit: PIT(layers) });
        if (p === "/api/attachments/s1") return answer({ attachments: page.photos, uploads: page.uploads, counts: { stratigraphy: page.photos.length }, limits: {} });
        if (p === "/api/archive") {
          const body = JSON.parse(options.body); page.sent.push(body);
          const said = page.answer && page.answer(body); if (said === "lost") throw new TypeError("network");
          if (said) return answer(said);
          page.version++;
          const now = (a, b) => (body.photo_moves.layers.find(m => m[0] === a && m[1] === b) || [0, 0, a, b]).slice(2);
          page.photos = page.photos.map(x => { const [top_cm, bottom_cm] = now(x.top_cm, x.bottom_cm); return { ...x, top_cm, bottom_cm }; });
          return answer({ ok: true, site_id: "s1", pit_id: "RIDGE20260210", updated: true, revision_id: `v${page.version}`, folder: "/x/y" });
        }
        if (p === "/api/attach/s1") {
          const id = options.body.get("queue_id"), m = page.sent.at(-1).attachment_manifest.find(i => i.queue_id === id);
          page.uploaded.push([...options.body.keys()].sort().join());
          page.photos = [...page.photos, stored(m.top_cm, m.bottom_cm, m.filename)];
          return answer({ ok: true, queue_id: id });
        }
        if (p === "/api/pits") return answer({ pits: [], total: 0 });
        return answer({ ok: true, recovery: [], deleted: 0 });
      };
    } });
  Object.assign(page, { w: dom.window, d: dom.window.document, close: async () => { await settle(); dom.window.close(); } });
  await settle(60);
  if (load) { await page.w.loadPit("s1", "RIDGE20260210"); await settle(60); }
  const $ = page.$ = q => page.d.querySelector(q);
  page.trs = () => [...page.d.querySelectorAll("#sb tr:not(.lp-row)")];
  // what each layer's camera says: "62–45: 2"
  page.cams = () => page.trs().map(tr => { const [a, b] = tr.querySelectorAll("input"); return `${a.value}–${b.value}: ${text(tr.querySelector(".cam-n")) || 0}`; });
  page.list = () => [...page.d.querySelectorAll("#attach-list .photo-layers > div")].map(d =>
    `${text(d.querySelector(".lp-lbl"))}: ${[...d.querySelectorAll(".photo-open")].map(b => b.dataset.name.replace(/\.\w+$/, "")).join(" ")}`);
  page.type = async (row, top, bottom) => {
    [top, bottom].forEach((v, i) => { if (v === undefined) return; const el = page.trs()[row].querySelectorAll("input")[i];
      for (let n = 1; n <= String(v).length || n === 1; n++) { el.value = String(v).slice(0, n); el.dispatchEvent(new page.w.Event("input", { bubbles: true })); }
      el.dispatchEvent(new page.w.Event("change", { bubbles: true })); });
    await settle();
  };
  page.add = async (row, ...names) => {
    page.trs()[row].querySelector(".cam").click();
    const input = $("#att-strat");
    Object.defineProperty(input, "files", { configurable: true, value: names.map((n, i) => { const f = new page.w.File([Uint8Array.from([...JPG, i])], n + ".jpg", { type: "image/jpeg" }); f.arrayBuffer = async () => Uint8Array.from([0xff, 0xd8, 0xff, 0xfe, 0, n.length + 2, ...Buffer.from(n), 0xff, 0xd9]).buffer; return f; }) });
    await page.w.uploadAttachment("att-strat", "stratigraphy"); await settle(40);
  };
  page.archive = async () => { page.w.doArchive(); await settle(120); page.d.querySelectorAll("dialog[open]").forEach(b => b.close("")); await settle(60); };
  page.moves = () => page.sent.at(-1).photo_moves;
  page.waiting = () => page.sent.at(-1).attachment_manifest.map(m => [m.filename.replace(".jpg", ""), m.top_cm, m.bottom_cm]);
  page.toasts = () => [...page.d.querySelectorAll("#toasts .toast")].map(text);
  return page;
}

// ---------- a stored photograph, and a depth corrected key by key
{
  const p = await open({ photos: [stored(62, 45, "a.jpg"), stored(62, 45, "b.jpg"), stored(45, 30, "c.jpg")] });
  same(p.cams(), ["62–45: 2", "45–30: 1", "30–0: 0"], "each layer shows how many it has");
  await p.type(0, undefined, ""); await p.type(0, undefined, 40); await p.type(1, 40);
  same(p.cams(), ["62–40: 2", "40–30: 1", "30–0: 0"], "after the correction they are still its own");
  same(p.list(), ["62–40 cm: a b", "40–30 cm: c"], "and Attachments names the layer as it is now");
  p.trs()[0].querySelector(".lp-toggle").click();
  await p.type(0, 64);
  same(text(p.$(".lp-row .lp-lbl")), "64–40 cm", "an open list goes along");
  await p.archive();
  same(p.moves(), { since: "v1", layers: [[62, 45, 64, 40], [45, 30, 40, 30]] }, "Archive says which layer became which");
  same(p.trs().map(tr => tr.dataset.at), ["64 40", "40 30", "30 0"], "and from then on they are filed there");
  same(p.cams(), ["64–40: 2", "40–30: 1", "30–0: 0"], "nothing flickers until the list comes back");
  await p.type(2, undefined, 5); await p.archive();
  same(p.moves(), { since: "v2", layers: [[30, 0, 30, 5]] }, "the next time only what changed since");
  same(p.errors, [], "without an error");
  await p.close();
}

// ---------- half centimetres
{
  const p = await open({ layers: [[62.5, 45.5], [45.5, 0]], photos: [stored(62.5, 45.5, "a.jpg")] });
  same(p.cams(), ["62.5–45.5: 1", "45.5–0: 0"], "a layer at half a centimetre shows its photograph");
  await p.close();
}

// ---------- two layers change places, a new one takes another's depths
{
  const p = await open({ photos: [stored(62, 45, "a.jpg"), stored(45, 30, "b.jpg")] });
  await p.type(0, 45, 30); await p.type(1, 62, 45);
  same(p.cams(), ["45–30: 1", "62–45: 1", "30–0: 0"], "both keep their own, though each has the other's depths");
  same(p.list(), ["62–45 cm: b", "45–30 cm: a"], "in Attachments too");
  p.w.sortRows("s"); await settle();
  same(p.list(), ["62–45 cm: b", "45–30 cm: a"], "sorted, nothing changes");
  await p.archive();
  same(p.moves().layers, [[45, 30, 62, 45], [62, 45, 45, 30]], "Archive swaps them");
  await p.close();
  const q = await open({ photos: [stored(30, 0, "deep.jpg")] });
  await q.type(0, 80, 62); await q.type(1, 62, 45); await q.type(2, 45, 30);
  q.w.addRow("s"); await q.type(3, 30, 0);
  same(q.cams(), ["80–62: 0", "62–45: 0", "45–30: 1", "30–0: 0"], "a layer forgotten at the top: the new last one has none yet");
  await q.add(3, "new");
  same([q.cams()[2], q.cams()[3], q.list()], ["45–30: 1", "30–0: 1", ["45–30 cm: deep", "30–0 cm: new"]], "and its first is its own");
  await q.archive();
  same([q.moves().layers, q.waiting()], [[[62, 45, 80, 62], [45, 30, 62, 45], [30, 0, 45, 30]], [["new", 30, 0]]], "Archive has both right");
  same([q.trs().map(tr => tr.dataset.at), q.uploaded], [["80 62", "62 45", "45 30", "30 0"], ["category,file,queue_id"]], "uploaded, and filed by what the pit says");
  await q.close();
}

// ---------- waiting photographs, a reload, and Archive without an answer
{
  const p = await open({ layers: [[62, 45], [45, 0]] });
  await p.add(0, "a", "b"); await p.type(0, undefined, 40); await p.type(1, 40);
  same([p.cams(), p.list()], [["62–40: 2", "40–0: 0"], ["62–40 cm: a b"]], "photographs that wait follow as well");
  await settle(600);
  const kept = { ...Object.fromEntries(Object.keys(p.w.localStorage).map(k => [k, p.w.localStorage.getItem(k)])) }, queue = [...p.rows.values()];
  await p.close();
  const q = await open({ layers: [[62, 45], [45, 0]], storage: kept, queue, load: false });
  same([q.cams(), q.list()], [["62–40: 2", "40–0: 0"], ["62–40 cm: a b"]], "and after a reload");
  q.answer = () => "lost"; await q.archive();
  same([q.moves(), q.waiting()], [{ since: "v1", layers: [[62, 45, 62, 40], [45, 0, 40, 0]] }, [["a", 62, 40], ["b", 62, 40]]], "Archive sends them under the new depths");
  same(q.trs()[0].dataset.at, "62 45", "no answer: the form keeps what it knew");
  q.answer = null; await q.archive();
  same(q.moves(), { since: "v1", layers: [[62, 45, 62, 40], [45, 0, 40, 0]] }, "and says the same again, of the same version");
  same([q.cams(), q.rows.size], [["62–40: 2", "40–0: 0"], 0], "then they are stored under them");
  q.answer = () => ({ ok: false, pending: true, site_id: "s1", pit_id: "RIDGE20260210", revision_id: "v9", msg: "The disk is full." });
  await q.type(0, 63); await q.archive();
  same([q.trs()[0].dataset.at, q.moves().since], ["63 40", "v2"], "an archive that was interrupted has the record, and so the new depths");
  same(q.errors, [], "without an error");
  await q.close();
}

// ---------- paste, and what is removed
{
  const p = await open({ photos: [stored(62, 45, "a.jpg"), stored(45, 30, "b.jpg"), stored(30, 0, "c.jpg")] });
  const paste = t => { const e = new p.w.Event("paste", { bubbles: true, cancelable: true }); e.clipboardData = { getData: () => t }; p.trs()[0].querySelector("input").dispatchEvent(e); };
  paste("62\t45\n45\t38\n38\t30\n30\t0"); await settle();
  same(p.cams(), ["62–45: 1", "45–38: 1", "38–30: 0", "30–0: 1"], "a pasted table with one more layer: each finds its depths again");
  p.d.querySelector('#toasts [data-tid="pasted"] button').click(); await settle();
  same([p.cams(), p.trs().map(tr => tr.dataset.at)], [["62–45: 1", "45–30: 1", "30–0: 1"], ["62 45", "45 30", "30 0"]], "Undo puts it all back");
  paste("63\t45\n45\t31\n31\t0"); await settle();
  same(p.cams(), ["63–45: 1", "45–31: 1", "31–0: 1"], "corrected in a spreadsheet, row by row");
  p.w.delRow(p.trs()[1].querySelector(".del")); await settle();
  same([p.cams(), p.list()], [["63–45: 1", "31–0: 1"], ["63–45 cm: a", "45–30 cm: b", "31–0 cm: c"]], "without its layer a photograph is still in Attachments");
  p.d.querySelector('#toasts [data-tid="row-removed"] button').click(); await settle();
  same(p.cams(), ["63–45: 1", "45–31: 1", "31–0: 1"], "and Undo gives it back to its layer");
  same(p.errors, [], "without an error");
  await p.close();
}

// ---------- corrected on a laptop while a photograph waits in the phone
{
  const waits = { queue_id: "q1", context_key: "site:s1", category: "stratigraphy", filename: "p.jpg", mime_type: "image/jpeg", size: 9, bytes: Uint8Array.from(JPG).buffer, top_cm: 62, bottom_cm: 45, layer_key: "62 45", status: "queued", created_at: "1" };
  const p = await open({ layers: [[62, 40], [40, 0]], queue: [waits], uploads: [{ queue_id: "q1", category: "stratigraphy", filename: "p.jpg", top_cm: 62, bottom_cm: 40, status: "pending" }] });
  same([p.cams(), p.list()], [["62–40: 1", "40–0: 0"], ["62–40 cm: p"]], "the phone shows it under the layer as it is now");
  await p.archive();
  same(p.waiting(), [["p", 62, 40]], "and archives it there");
  await p.close();
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
