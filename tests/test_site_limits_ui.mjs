// §1 site-measurement limits in the form, and their parity with the server.
//
// Total depth over 1200 cm (deeper than any recorded seasonal snowpack),
// a negative depth, and slope / latitude / longitude / elevation outside
// their physical ranges block Archive and Download. Depth over 500 cm only
// warns (most likely mm typed as cm). Each blocking message must match the
// server's _site_limit_error() wording exactly (the server adds a full stop).
import { JSDOM, VirtualConsole } from "jsdom";
import { execSync } from "child_process";

const root = new URL("..", import.meta.url).pathname;
let html = execSync(
  `python3 -c "import sys; sys.path.insert(0,'.'); ` +
  `from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: root, maxBuffer: 1 << 24, env: { ...process.env, CRYOPIT_ENABLE_EDIT: "0" } }).toString();
html = html.replace(/__[A-Z0-9_]+__/g, "null");

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push(e.message));
const dom = new JSDOM(html, {
  runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) { w.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ pits: [], attachments: [] }) }); },
});
const w = dom.window, doc = w.document;
await sleep(500);

const FIELD = { depth: "total_depth", slope: "slope_angle", lat: "latitude", lon: "longitude", elev: "elevation" };
function clearSite() { for (const id of Object.keys(FIELD)) doc.getElementById(id).value = ""; }
async function setField(id, value) {
  clearSite();
  const el = doc.getElementById(id);
  el.value = String(value);
  el.dispatchEvent(new w.Event("input", { bubbles: true }));
  await sleep(450);   // the §1 box repaints after the 300 ms rail debounce
  const box = doc.getElementById("time-warn");
  return { errs: w.validate().e, box: box.textContent, cls: box.className, shown: box.style.display !== "none" };
}
function serverMessage(field, value) {
  const code = `import sys,json; sys.path.insert(0,'.'); from cryopit.repository import _site_limit_error; ` +
               `print(json.dumps(_site_limit_error({${JSON.stringify(field)}: ${value}})))`;
  return JSON.parse(execSync(`python3 -c ${JSON.stringify(code)}`, { cwd: root }).toString());
}

const blocking = [
  ["depth", 1201], ["depth", 5000], ["depth", -5], ["slope", 91], ["slope", -1],
  ["lat", 90.5], ["lat", -91], ["lon", 181], ["lon", -180.5], ["elev", 9000], ["elev", -500],
];
for (const [id, value] of blocking) {
  const r = await setField(id, value);
  const server = serverMessage(FIELD[id], value);
  const mine = r.errs.find(e => server && e === server.replace(/\.$/, ""));
  check(server !== null, `${id}=${value}: server refuses it`);
  check(!!mine, `${id}=${value}: form blocks with the server's exact wording (${server})`);
  check(r.cls.includes("has-block") && r.box.includes("Blocks archive"), `${id}=${value}: §1 shows ✖ live`);
}

const accepted = [["depth", 1200], ["depth", 0], ["slope", 90], ["slope", 0], ["lat", -90], ["lon", 180],
                  ["elev", 8850], ["elev", -430]];
for (const [id, value] of accepted) {
  const r = await setField(id, value);
  check(serverMessage(FIELD[id], value) === null, `${id}=${value}: server accepts the boundary`);
  check(!r.errs.some(e => /Total depth|Slope|Latitude|Longitude|Elevation/.test(e)) && !r.cls.includes("has-block"),
        `${id}=${value}: form accepts the boundary`);
}

for (const value of [501, 650, 1199]) {
  const r = await setField("depth", value);
  check(r.cls.includes("has-warn") && !r.cls.includes("has-block") && r.box.includes("unusually deep"),
        `depth=${value}: §1 warns (unusually deep) without blocking`);
  check(!r.errs.some(e => e.startsWith("Total depth")), `depth=${value}: Archive is not blocked`);
}
{
  const r = await setField("depth", 500);
  check(!r.box.includes("unusually deep"), "depth=500: no warning at the threshold itself");
}

check(errors.length === 0, `no script errors ${errors.join(" | ")}`);
w.close();
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
