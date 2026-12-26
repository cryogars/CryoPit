// An open tab keeps working when its CSRF token goes stale.
//
// The token is rendered into the page once. The server accepts it for 12-24 h,
// and a restart without CRYOPIT_SECRET_KEY (the local default) invalidates it
// at once. Before the fix, Archive and every photo upload from a tab that had
// outlived either were refused with "Missing or invalid CryoPit CSRF token"
// until the page was reloaded.
//
// Part 1 is end to end against a REAL server: load the page, restart CryoPit
// with a new random secret, and archive from the already-open page.
// Part 2 pins the retry rules with a scripted fetch.
import { JSDOM, VirtualConsole } from "jsdom";
import { spawn, execSync } from "child_process";
import { mkdtempSync } from "fs";
import { createServer } from "net";
import { tmpdir } from "os";
import { join } from "path";

const ROOT = new URL("..", import.meta.url).pathname;
const PY = process.env.PYTHON || "python3";
const sleep = ms => new Promise(r => setTimeout(r, ms));
let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}

const freePort = () => new Promise(res => { const s = createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); }); });
const tmp = mkdtempSync(join(tmpdir(), "cryopit-csrf-"));
const port = await freePort();
const base = `http://127.0.0.1:${port}`;

async function startServer() {
  const env = { ...process.env, PYTHONPATH: ROOT, CRYOPIT_HOST: "127.0.0.1", CRYOPIT_PORT: String(port),
                CRYOPIT_DATA_DIR: tmp,
                CRYOPIT_ENABLE_EDIT: "true" };
  delete env.CRYOPIT_SECRET_KEY;               // random secret per process, as on a laptop
  const proc = spawn(PY, ["-m", "cryopit"], { cwd: ROOT, env, stdio: ["ignore", "pipe", "pipe"] });
  let out = ""; proc.stdout.on("data", d => out += d); proc.stderr.on("data", d => out += d);
  const deadline = Date.now() + 20000;
  for (;;) {
    if (proc.exitCode !== null) throw new Error("CryoPit exited during startup:\n" + out);
    try { if ((await fetch(base + "/healthz")).ok) return proc; } catch {}
    if (Date.now() > deadline) throw new Error("CryoPit did not start:\n" + out);
    await sleep(100);
  }
}
async function stopServer(proc) {
  proc.kill("SIGTERM");
  for (let i = 0; i < 100 && proc.exitCode === null && proc.signalCode === null; i++) await sleep(50);
  if (proc.exitCode === null && proc.signalCode === null) proc.kill("SIGKILL");
  await sleep(200);
}

const pit = id => ({
  meta: { pit_id: id, location: "Grand Mesa, CO", site: "GM1", campaign: "WY2026", date: "2026-01-15",
          total_depth: 100, recorded_by: "Ann", surveyors: "Ben", density_resolution_method: "interval_precedence" },
  weather: {}, ground: {}, temperature: [{ height: 100, temp: -5 }, { height: 0, temp: -1 }],
  density: [], lwc: [], stratigraphy: [{ top: 100, bottom: 0, gtype: "RG", hardness: "1F", wetness: "D" }],
  ssa: [], instruments: [], attachment_manifest: [],
});

// ---- Part 1: real server ---------------------------------------------------
let server = await startServer();
try {
  const html = await (await fetch(base + "/")).text();
  const log = [];
  const vc = new VirtualConsole();
  const dom = new JSDOM(html, { runScripts: "dangerously", url: base + "/", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      // the page's fetch goes to the real server, and every request is logged
      // but its look at the backup every 3 s, which can come between two others
      w.fetch = async (url, opts = {}) => {
        const r = await fetch(new URL(url, base), opts), path = new URL(url, base).pathname;
        if (path !== "/api/backup") log.push(`${(opts.method || "GET").toUpperCase()} ${path} ${r.status}`);
        return r;
      };
    } });
  const w = dom.window;
  await sleep(500);
  const archive = id => w.apiFetch("/api/archive", { method: "POST", headers: { "Content-Type": "application/json" },
                                                     body: JSON.stringify(pit(id)) });

  let r = await archive("CSRF-BEFORE-RESTART");
  check(r.status === 200, `archive works with the page's own token (status ${r.status})`);

  await stopServer(server);
  // Restarting straight after a server that handled requests used to be
  // refused ("is another CryoPit instance running?") by the startup port
  // check, which tripped over the port's TIME_WAIT entries.
  server = await startServer();                 // new random secret: the page's token is now dead
  check(true, "CryoPit restarts immediately on the same port after serving requests");
  const stale = await fetch(base + "/api/archive", { method: "POST",
    headers: { "Content-Type": "application/json", "X-CryoPit-CSRF": w.eval("CSRF_TOKEN") },
    body: JSON.stringify(pit("CSRF-PROBE")) });
  const staleBody = await stale.json();
  check(stale.status === 403 && staleBody.error === "csrf_invalid",
        `after the restart the page's original token is refused, marked csrf_invalid (${stale.status})`);

  log.length = 0;
  r = await archive("CSRF-AFTER-RESTART");
  const body = await r.json();
  check(r.status === 200 && body.ok, `archive from the open tab succeeds after a server restart (status ${r.status}: ${body.msg || "ok"})`);
  check(JSON.stringify(log) === JSON.stringify(["POST /api/archive 403", "GET /api/csrf-token 200", "POST /api/archive 200"]),
        `it renews the token once and resends once (${log.join(", ")})`);

  log.length = 0;
  r = await archive("CSRF-SECOND");
  check(r.status === 200 && log.length === 1, `later writes use the renewed token directly (${log.join(", ")})`);

  // an old token is renewed BEFORE the write, so nothing is sent twice
  w.eval("_csrfAt = Date.now() - 11 * 60 * 1000");
  log.length = 0;
  r = await archive("CSRF-PROACTIVE");
  check(r.status === 200 && JSON.stringify(log) === JSON.stringify(["GET /api/csrf-token 200", "POST /api/archive 200"]),
        `a token over 10 minutes old is renewed first, so the write is sent once (${log.join(", ")})`);

  // ...while a genuine second instance on the same port is still refused
  const dup = await new Promise(res => {
    const env = { ...process.env, PYTHONPATH: ROOT, CRYOPIT_HOST: "127.0.0.1", CRYOPIT_PORT: String(port),
                  CRYOPIT_DATA_DIR: join(tmp, "dup") };
    const p = spawn(PY, ["-m", "cryopit"], { cwd: ROOT, env });
    let out = ""; p.stdout.on("data", d => out += d); p.stderr.on("data", d => out += d);
    const t = setTimeout(() => p.kill("SIGKILL"), 20000);
    p.on("exit", () => { clearTimeout(t); res(out); });
  });
  check(dup.includes("already in use"), "a second CryoPit on a port that is really in use is still refused");

  const tok = await fetch(base + "/api/csrf-token");
  check(tok.headers.get("cache-control") === "no-store", "the token endpoint is never cached");
  const cross = await fetch(base + "/api/csrf-token", { headers: { "Sec-Fetch-Site": "cross-site" } });
  check(cross.status === 403, `another site cannot request a token (status ${cross.status})`);
  w.close();
} finally {
  await stopServer(server);
}

// ---- Part 2: retry rules, scripted fetch -----------------------------------
let html2 = execSync(`${PY} -c "import sys; sys.path.insert(0,'.'); from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: ROOT, maxBuffer: 1 << 24 }).toString().replace(/__[A-Z0-9_]+__/g, "null");
html2 = html2.replace(/const CSRF_TOKEN = '[^']*'/, "const CSRF_TOKEN = 'old-token'");
if (!html2.includes("const CSRF_TOKEN = 'old-token'")) throw new Error("could not seed the page token");
async function scripted(handler) {
  const calls = [];
  const dom = new JSDOM(html2, { runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true,
    virtualConsole: new VirtualConsole(),
    beforeParse(w) {
      w.fetch = async (url, opts = {}) => {
        const method = (opts.method || "GET").toUpperCase();
        if (method === "GET" && !String(url).includes("csrf-token"))
          return new Response(JSON.stringify({ pits: [], attachments: [] }), { status: 200 });
        const h = opts.headers instanceof Headers ? opts.headers.get("X-CryoPit-CSRF") : (opts.headers || {})["X-CryoPit-CSRF"];
        calls.push(`${method} ${url}${h ? " [" + h + "]" : ""}`);
        return handler(method, String(url), h, calls);
      };
    } });
  await sleep(300);
  // These cases test the retry rules only, so the page's token must never
  // count as old: if the clock jumps forward (as a Docker VM's can when it
  // re-syncs), the "renew a token older than 10 minutes" rule would add a
  // token fetch these call counts do not expect. That age rule is tested
  // against the real server above.
  dom.window.eval("_csrfAt = Infinity");
  return { w: dom.window, calls, close: () => dom.window.close() };
}
const json = (status, obj) => new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
const post = w => w.apiFetch("/api/archive", { method: "POST", body: "{}" });

{ // a 403 for another reason is returned as-is, never retried
  const s = await scripted(() => json(403, { ok: false, msg: "Cross-site API requests are not permitted." }));
  const r = await post(s.w);
  check(r.status === 403 && s.calls.length === 1, `a 403 that is not an expired token is not retried (${s.calls.join(", ")})`);
  s.close();
}
{ // if the server cannot issue a token, the original refusal is returned, no loop
  const s = await scripted(method => method === "GET" ? json(503, { ok: false }) : json(403, { ok: false, error: "csrf_invalid" }));
  const r = await post(s.w);
  check(r.status === 403 && s.calls.length === 2, `if renewal fails, the original 403 comes back after one attempt (${s.calls.join(", ")})`);
  s.close();
}
{ // the retry carries the new token; two writes at once share one renewal
  const s = await scripted((method, url, h) => {
    if (method === "GET") return json(200, { ok: true, token: "new-token" });
    return h === "new-token" ? json(200, { ok: true }) : json(403, { ok: false, error: "csrf_invalid" });
  });
  const [a, b] = await Promise.all([post(s.w), post(s.w)]);
  const renewals = s.calls.filter(c => c.startsWith("GET")).length;
  check(a.status === 200 && b.status === 200, "both concurrent writes succeed after renewal");
  check(renewals === 1, `concurrent writes share one renewal (${s.calls.join(", ")})`);
  check(s.calls.filter(c => c.includes("[new-token]")).length === 2, "each resend carries the new token");
  s.close();
}
{ // Headers objects passed by callers keep their other headers
  const s = await scripted((method, url, h) => method === "GET" ? json(200, { ok: true, token: "t2" }) : json(200, { ok: true }));
  let seen;
  s.w.fetch = async (url, opts) => { seen = opts.headers; return json(200, { ok: true }); };
  const hdrs = new s.w.Headers({ "Content-Type": "application/json" });
  await s.w.apiFetch("/api/archive", { method: "POST", headers: hdrs, body: "{}" });
  check(seen.get("Content-Type") === "application/json" && seen.get("X-CryoPit-CSRF") === "old-token",
        "a caller's Headers object keeps its own headers and gains the token");
  s.close();
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
