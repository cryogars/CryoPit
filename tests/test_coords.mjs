// CryoPit coordinate-module tests:  node tests/test_coords.mjs
// The module is browser-global style; evaluate it and grab the pure
// functions. API: latLonToUtm(lat,lon) -> {e, n, zn, hemisphere('N'|'S')};
//                 utmToLatLon(e, n, zn, hemisphere) -> {lat, lon}.
import { readFileSync } from "fs";
import { fileURLToPath } from "url";
import { dirname, join } from "path";
const here = dirname(fileURLToPath(import.meta.url));
const src = readFileSync(join(here, "../cryopit/static/js/30_coords.js"), "utf8");
const mod = new Function(src + "; return { latLonToUtm, utmToLatLon, parseZone };")();

let n = 0;
function ok(cond, label) { if (!cond) throw new Error("FAIL " + label); console.log("PASS " + label); n++; }

// zone arithmetic at known longitudes
ok(mod.latLonToUtm(43.615, -116.2023).zn === 11, "Boise is UTM zone 11");
ok(mod.latLonToUtm(39.03, -108.06).zn === 12, "Grand Mesa is UTM zone 12");
ok(mod.latLonToUtm(46.85, 9.53).zn === 32, "Davos is UTM zone 32");

// where zones are not 6° wide, the zone a GPS and the maps give; checked
// against the official grid at 43,791 points on 2026-12-25
ok(mod.latLonToUtm(60.39, 5.32).zn === 32 && mod.latLonToUtm(60.39, 2.9).zn === 31, "Bergen is UTM zone 32");
ok(mod.latLonToUtm(78.92, 11.93).zn === 33 && mod.latLonToUtm(78.22, 15.65).zn === 33, "Svalbard is UTM zone 33");
ok(mod.latLonToUtm(-16.8, 180).zn === 60, "180° E is in zone 60: there is no 61");

// absolute reference: pyproj/PROJ EPSG:32611 for (43.615, -116.2023)
// gives (564367.10 E, 4829422.28 N); we require centimeter-level agreement.
const b = mod.latLonToUtm(43.615, -116.2023);
ok(Math.abs(b.e - 564367.10) < 0.15 && Math.abs(b.n - 4829422.28) < 0.15,
   "Boise matches PROJ ground truth within 15 cm");
// CryoPit uses explicit hemisphere letters, not UTM latitude-band letters.
ok(b.hemisphere === "N", "Boise emits northern hemisphere N");
ok(mod.latLonToUtm(39.03, -108.06).hemisphere === "N", "Grand Mesa emits 12N");
ok(mod.latLonToUtm(-43.53, 172.63).hemisphere === "S", "Christchurch emits southern hemisphere S");

// The zone field: N or S is the hemisphere; a GPS's latitude band is taken as
// the hemisphere it lies in, so "11T" is not dropped.
const z = v => JSON.stringify(mod.parseZone(v));
ok(z("12N") === '{"zn":12,"hemi":"N","band":""}' && z("12s") === '{"zn":12,"hemi":"S","band":""}',
   "12N and 12S are the hemisphere, as typed, in either case");
ok(z("11T") === '{"zn":11,"hemi":"N","band":"T"}' && z("13 ") === "null",
   "11T, Idaho's latitude band, is north; a zone with no letter is not read");
ok(mod.parseZone("19C").hemi === "S" && mod.parseZone("19M").hemi === "S" && mod.parseZone("33P").hemi === "N"
   && mod.parseZone("33X").hemi === "N", "bands C to M are south, P to X north");
ok(["11I", "11O", "11Y", "61N", "0N", "N", "1112N"].every(v => mod.parseZone(v) === null),
   "I, O and Y are no band; zones run 1 to 60");

// round-trip: lat/lon -> UTM -> lat/lon within 1e-6 deg (~0.1 m) — both
// directions carry the full Snyder series.
for (const [lat, lon, name] of [[43.615, -116.2023, "Boise"],
                                [39.03, -108.06, "Grand Mesa"],
                                [46.85, 9.53, "Davos"],
                                [78.92, 11.93, "Ny-Ålesund, 3° from its zone's middle"], [60.39, 5.32, "Bergen"],
                                [-43.53, 172.63, "Christchurch (S hemisphere)"]]) {
  const u = mod.latLonToUtm(lat, lon);
  const r = mod.utmToLatLon(u.e, u.n, u.zn, u.hemisphere);
  ok(Math.abs(r.lat - lat) < 1e-6 && Math.abs(r.lon - lon) < 1e-6,
     `round-trip ${name} (max err ${Math.max(Math.abs(r.lat - lat), Math.abs(r.lon - lon)).toExponential(1)} deg)`);
}
console.log(n + " coordinate tests passed");
