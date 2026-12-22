// §1's place readout: where the coordinates are, in words, and the checks on
// them (31_place.js), against the real outlines (static/places.json).
//   node tests/test_place.mjs
import { readFileSync, statSync } from "fs";
import vm from "vm";

const ROOT = new URL("..", import.meta.url).pathname;
const read = f => readFileSync(ROOT + f, "utf8");
let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}

// The form's fields, as far as these checks read them.
const els = {};
const field = (id, value = "") => (els[id] = { id, value, textContent: "" });
["lat", "lon", "utme", "utmn", "utmz", "lat-note", "loc-c"].forEach(id => field(id));
const template = read("cryopit/templates/sections/01_identity.html");
const options = [...template.matchAll(/<option data-lat="([^"]+)" data-lon="([^"]+)">([^<]+)<\/option>/g)]
  .map(m => ({ textContent: m[3], dataset: { lat: m[1], lon: m[2] } }));
els.loc = { id: "loc", value: "", get selectedOptions() { return [options.find(o => o.textContent === this.value) || { textContent: this.value, dataset: {} }]; } };
const ctx = {
  console, Math, Number, String, JSON, Float64Array, Object, Promise,
  atob: s => Buffer.from(s, "base64").toString("latin1"),
  document: { getElementById: id => els[id] || null, querySelectorAll: s => (s === "#loc option" ? options : []) },
  gv: id => (els[id] ? els[id].value : ""),
  num: v => { const s = String(v ?? "").trim(); if (!s) return null; const n = Number(s); return Number.isFinite(n) ? n : null; },
  apiFetch: () => Promise.reject(new Error("offline")),
};
vm.createContext(ctx);
for (const f of ["30_coords.js", "31_place.js"]) vm.runInContext(read("cryopit/static/js/" + f), ctx);
const data = JSON.parse(read("cryopit/static/places.json"));
ctx.__data = data;
vm.runInContext("_places=__data.places.map(p=>_placeFrom(p,__data.scale))", ctx);

// The file: what it is, and small enough to fetch on a phone in the field.
const kb = statSync(ROOT + "cryopit/static/places.json").size / 1024;
check(kb < 260 && /Natural Earth/.test(data.source), `the outlines are Natural Earth's, ${Math.round(kb)} KB`);
check(data.places.every(p => p.n && p.t > 0 && p.r.length), `${data.places.length} places, each named, with a tolerance and outlines`);

// Where a point is.
const place = (lat, lon) => { const w = vm.runInContext(`placeOf(${lat},${lon})`, ctx); return w.sea ? "at sea" : w.name; };
for (const [lat, lon, want, what] of [
  [39.03, -108.06, "Colorado, United States", "Grand Mesa"],
  [43.93, -115.67, "Idaho, United States", "Mores Creek"],
  [61.2, -149.9, "Alaska, United States", "Anchorage"],
  [50.9, -115.5, "Alberta, Canada", "the Rockies in Alberta"],
  [46.83, 9.81, "Switzerland", "Davos"],
  [36.58, 138.2, "Japan", "the Japanese Alps"],
  [-77.85, 166.67, "Antarctica", "McMurdo"],
  [39.03, 108.06, "China", "Grand Mesa with the minus left off"],
  [-51.18, -107.37, "at sea", "Grand Mesa in the southern hemisphere"],
  [47.6, -122.33, "Washington, United States", "Seattle, on the coast"],
]) check(place(lat, lon) === want, `${what} is ${want} (got ${place(lat, lon)})`);
check(/^Montana–Idaho border|^Idaho–Montana border/.test(place(46.635, -114.58)),
      `Lolo Pass, on the state line, is named as the border (got ${place(46.635, -114.58)})`);
check(place(49.0, -120.0) === "Canada–United States border", "the 49th parallel is the Canada–United States border");

// Each site in the Location list lies in its state.
const STATE = { CO: "Colorado", ID: "Idaho" };
check(options.length === 4, "the four sites in the Location list have reference points");
for (const o of options) {
  const st = STATE[o.textContent.slice(-2)];
  check(place(+o.dataset.lat, +o.dataset.lon) === `${st}, United States`, `${o.textContent}'s reference point is in ${st}`);
}

// The checks, as §1 makes them. set() types the coordinates as a person would:
// UTM converts to latitude and longitude, or latitude and longitude are typed.
function set({ loc = "", typed = "", utm, ll }) {
  Object.keys(els).forEach(id => { if (id !== "loc") { els[id].value = ""; els[id].textContent = ""; } });
  els.loc.value = typed ? "__c" : loc; els["loc-c"].value = typed;
  if (utm) {
    [els.utme.value, els.utmn.value, els.utmz.value] = utm;
    const z = vm.runInContext(`parseZone(${JSON.stringify(utm[2])})`, ctx);
    const r = vm.runInContext(`utmToLatLon(${+utm[0]},${+utm[1]},${z.zn},${JSON.stringify(z.hemi)})`, ctx);
    els.lat.value = String(r.lat); els.lon.value = String(r.lon); els["lat-note"].textContent = "from UTM";
  } else [els.lat.value, els.lon.value] = ll;
  return vm.runInContext("placeCheck()", ctx);
}
const GM = "Grand Mesa, CO", E = "754496", N = "4324220";   // Grand Mesa's reference point, 12N

let c = set({ loc: GM, ll: ["39.0300", "-108.0600"] });
check(c.where === "Colorado, United States" && c.at === "39.0300° N, 108.0600° W" && c.tie === "under 1 km from Grand Mesa, CO" && !c.warn && !c.fix,
      `fine coordinates read "${c.where} · ${c.at} · ${c.tie}", and nothing more`);

// The Location and the coordinates, tied both ways.
c = set({ ll: ["39.031", "-108.062"] });
check(c.fix && c.fix.site === GM && c.fix.act === "Set as Location" && !c.warn, `no Location yet: "${c.fix && c.fix.say}" [${c.fix && c.fix.act}]`);
c = set({ ll: ["46.83", "9.81"] });
check(!c.fix && !c.warn, "coordinates away from every listed site offer none");
c = set({ typed: "Togwotee Pass, WY", ll: ["39.03", "-108.06"] });
check(/^Location says Wyoming, but the coordinates are in Colorado, United States\./.test(c.warn), `a typed Location in another state: "${c.warn}"`);
c = set({ typed: "Togwotee Pass, WY", ll: ["43.75", "110.07"] });
check(c.fix && c.fix.act === "Use −110.07", `and the minus left off is offered back [${c.fix && c.fix.act}]`);
c = set({ typed: "Togwotee Pass, Wyoming", ll: ["43.75", "-110.07"] });
check(!c.warn && c.tie === "as the Location says", "a state written out that agrees says so");
c = set({ typed: "Davos, Switzerland", ll: ["39.03", "-108.06"] });
check(/^Location says Switzerland/.test(c.warn), "a country is checked too");
c = set({ typed: "Munich, DE", ll: ["47.6", "11.2"] });
check(!c.warn, "DE abroad is not read as Delaware");
c = set({ typed: "Lolo Pass, MT", ll: ["46.635", "-114.58"] });
check(!c.warn, "a pass on the state line agrees with either state");
for (const typed of ["North bowl", "Ridge, upper"]) { c = set({ typed, ll: ["39.03", "-108.06"] }); check(!c.warn && !c.tie, `"${typed}" names no region, so nothing is claimed`); }

c = set({ loc: GM, utm: [E, N, "12S"] });
check(c.where === "At sea" && c.warn === "Coordinates are 10,031 km from Grand Mesa, CO. Check their order and signs, or the Location",
      `a GPS's 12S on Grand Mesa: "${c.warn}"`);
check(c.fix && c.fix.act === "Use 12N" && c.fix.say === "In zone 12N, it is under 1 km from Grand Mesa, CO.",
      `and the fix: "${c.fix && c.fix.say}" [${c.fix && c.fix.act}]`);
check(JSON.stringify(c.fix.utm) === JSON.stringify([E, N, 12, "N"]), "which keeps the easting and northing as typed");

c = set({ loc: GM, ll: ["39.0300", "108.0600"] });
check(c.where === "China" && /^Coordinates are 10,587 km from Grand Mesa, CO/.test(c.warn), `the minus left off: ${c.where}, "${c.warn}"`);
check(c.fix && c.fix.act === "Use −108.0600" && JSON.stringify(c.fix.ll) === '["39.0300","-108.0600"]',
      `and the fix: [${c.fix && c.fix.act}]`);

c = set({ loc: GM, ll: ["-108.0600", "39.0300"] });
check(!c.warn && c.fix && c.fix.act === "Swap them" && c.fix.say === "With latitude and longitude swapped, it is under 1 km from Grand Mesa, CO.",
      "latitude and longitude swapped: the range check blocks it, and the readout offers the swap");

c = set({ loc: GM, utm: [N, E, "12N"] });
check(c.warn === "Easting and northing look swapped: an easting has 6 digits" && c.fix && c.fix.act === "Swap them",
      `easting and northing swapped: "${c.warn}" [${c.fix && c.fix.act}]`);

c = set({ loc: GM, utm: [E, N, "13N"] });
check(c.fix && c.fix.act === "Use 12N", "Grand Mesa's coordinates with the neighbouring zone: use 12N");

c = set({ loc: "Grand Mesa, CO", ll: ["37.9070", "-107.7260"] });
check(/^Coordinates are 1\d\d km from Grand Mesa, CO/.test(c.warn) && !c.fix,
      `Senator Beck's coordinates with Grand Mesa chosen: "${c.warn}", and no fix to offer`);

c = set({ loc: "Other…", utm: [E, N, "12S"] });
check(c.warn === "Coordinates are at sea. Check their order and signs" && c.fix && c.fix.say === "In zone 12N, it is in Colorado, United States.",
      `a place not in the list, at sea: "${c.warn}" ${c.fix && c.fix.say}`);

c = set({ loc: "Other…", ll: ["46.8300", "9.8100"] });
check(c.where === "Switzerland" && !c.warn, "a place not in the list, on land: named, nothing more");

c = set({ loc: GM, ll: ["39.0300", ""] });
check(c === null, "half-typed coordinates: nothing yet");

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
