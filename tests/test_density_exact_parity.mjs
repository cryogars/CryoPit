// The live rail (75_rail.js) and the server (cryopit/density.py) must give
// the SAME bulk density and SWE, to full precision, for every method. The
// rail display rounds to whole numbers, so this calls resolveDensityLive()
// directly and compares it with density.analyze() on the same pits:
// whole-centimetre pits and fractional ones (thin samples, ice lenses,
// boundaries such as 10.3-12.9), with overlaps, gaps and edge gaps.
import fs from 'node:fs';
import vm from 'node:vm';
import { execFileSync } from 'node:child_process';

const PY = process.env.PYTHON || 'python3';
const rail = fs.readFileSync(new URL('../cryopit/static/js/75_rail.js', import.meta.url), 'utf8');
const ctx = { console, setTimeout, clearTimeout,
  document: { querySelectorAll: () => [], getElementById: () => null } };
vm.createContext(ctx);
vm.runInContext(rail, ctx, { filename: '75_rail.js' });

let seed = 20261215;
const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
const pick = (lo, hi, step) => lo + Math.floor(rnd() * ((hi - lo) / step + 1)) * step;
const pits = [
  // hand-picked cases from the depth-grid review
  { hs: 100, rows: [{ top: 70.9, bottom: 70.6, a: 300 }, { top: 30.9, bottom: 30.6, a: 400 }] },
  { hs: 100, rows: [{ top: 100, bottom: 51, a: 250 }, { top: 50.8, bottom: 50.2, a: 900 }, { top: 50, bottom: 0, a: 300 }] },
  { hs: 13, rows: [{ top: 12.9, bottom: 10.3, a: 300 }] },
  { hs: 100, rows: [{ top: 100, bottom: 55, a: 200 }, { top: 50, bottom: 0, a: 400 }] },
  { hs: 87.4, rows: [{ top: 87.4, bottom: 60.2, a: 180, b: 200 }, { top: 61, bottom: 40.5, a: 260 }] },
  // tops above the surface (an uneven pit wall): both cut at HS
  { hs: 100, rows: [{ top: 108, bottom: 98, a: 300 }, { top: 98, bottom: 0, a: 250 }] },
  { hs: 100, rows: [{ top: 110, bottom: 104, a: 200 }, { top: 105, bottom: 95, a: 300 }, { top: 95, bottom: 0, a: 280 }] },
  { hs: 100, rows: [{ top: 106, bottom: 99, a: 200 }, { top: 102, bottom: 99.5, a: 400 }, { top: 99, bottom: 0, a: 300 }] },
  { hs: 50, rows: [{ top: 58, bottom: 52, a: 250 }] },
];
for (let i = 0; i < 300; i++) {
  const fractional = i % 2 === 1;
  const step = fractional ? 0.1 : 1;
  const hs = Number(pick(15, 250, step).toFixed(1));
  const rows = [];
  for (let k = pick(1, 7, 1); k > 0; k--) {
    const thin = fractional && rnd() < 0.3;
    const top = Number(pick(1, hs, step).toFixed(1));
    const bottom = Number(Math.max(0, thin ? top - pick(0.1, 0.9, 0.1) : pick(0, top - step, step)).toFixed(1));
    if (top - bottom < 0.05) continue;
    rows.push({ top, bottom, a: pick(80, 900, 1), b: rnd() < 0.5 ? pick(80, 900, 1) : null });
  }
  if (rows.length) pits.push({ hs, rows });
}

// and random pits whose tops reach up to 10 cm above the surface
for (let i = 0; i < 120; i++) {
  const step = i % 2 === 1 ? 0.1 : 1;
  const hs = Number(pick(15, 250, step).toFixed(1));
  const rows = [];
  for (let k = pick(1, 6, 1); k > 0; k--) {
    const top = Number(pick(1, hs + 10, step).toFixed(1));
    const bottom = Number(Math.max(0, pick(0, top - step, step)).toFixed(1));
    if (top - bottom < 0.05) continue;
    rows.push({ top, bottom, a: pick(80, 900, 1), b: rnd() < 0.5 ? pick(80, 900, 1) : null });
  }
  if (rows.length) pits.push({ hs, rows });
}

// Every fourth again without a total depth, half of those with layers: both
// count from the highest cut or layer then.
pits.filter((_, i) => i % 4 === 0).forEach((p, i) => pits.push({ ...p, hs: null,
  layers: i % 2 ? [{ top: Number((p.hs + pick(-12, 12, 0.1)).toFixed(1)), bottom: 0 }] : [] }));

const methods = ['interval_precedence', 'depth_grid_averaging'];
const server = JSON.parse(execFileSync(PY, ['-c', `
import json, sys
sys.path.insert(0, '.')
from cryopit.density import analyze
pits, methods = json.load(sys.stdin)
print(json.dumps([[[r["bulk"], r["swe"]] for r in (analyze(p["rows"], p["hs"], p.get("layers"), method=m) for m in methods)]
                  for p in pits]))
`], { input: JSON.stringify([pits, methods]), maxBuffer: 1 << 26 }).toString());

let failures = 0, checked = 0;
pits.forEach((p, i) => {
  // the rail's input: each row's measured-profile mean (density.interval_value)
  const meas = p.rows.map(r => {
    const vals = [r.a, r.b].filter(v => v != null && v > 0);
    return { top: r.top, bottom: r.bottom, rho: vals.reduce((s, v) => s + v, 0) / vals.length };
  });
  methods.forEach((m, j) => {
    const live = ctx.resolveDensityLive(meas, ctx.snowSurface(p.hs, p.rows, p.layers || []), m);
    const [bulk, swe] = server[i][j];
    checked++;
    const same = (a, b) => (a == null && b == null) || (a != null && b != null && Math.abs(a - b) < 1e-6);
    if (!same(live.bulk, bulk) || !same(live.swe, swe)) {
      failures++;
      if (failures <= 5) console.log(`FAIL ${m} pit ${i}: rail ${live.bulk} / ${live.swe} vs server ${bulk} / ${swe}\n     ${JSON.stringify(p)}`);
    }
  });
});
// the thin-only pit is the one depth-grid averaging used to drop entirely
const thinOnly = ctx.resolveDensityLive([{ top: 70.9, bottom: 70.6, rho: 300 }, { top: 30.9, bottom: 30.6, rho: 400 }], 100, 'depth_grid_averaging');
if (thinOnly.bulk == null) { failures++; console.log('FAIL thin-only pit has no depth-grid bulk density'); }
else console.log(`PASS thin-only pit resolves under depth-grid averaging (${thinOnly.bulk.toFixed(2)} kg/m³)`);
if (failures) { console.log(`${failures} of ${checked} rail/server comparisons differ`); process.exit(1); }
console.log(`PASS ${checked} rail/server comparisons of bulk density and SWE agree to 1e-6 (${pits.length} pits x ${methods.length} methods)`);
console.log('exact density parity tests passed');
