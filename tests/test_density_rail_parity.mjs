// Regression: the live rail must use the same edge-gap rule as
// cryopit/density.py. In particular, large edge gaps extend the nearest
// measured interval; they never fall back to a whole-pit weighted mean.
import fs from 'node:fs';
import vm from 'node:vm';

const rail = fs.readFileSync(new URL('../cryopit/static/js/75_rail.js', import.meta.url), 'utf8');

function runRail(payload) {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, { textContent: '', innerHTML: '', style: {}, addEventListener: () => {} });
    return nodes.get(id);
  };
  const context = {
    grainColor: () => '#888',
    console,
    setTimeout,
    clearTimeout,
    collect: () => structuredClone(payload),
    document: {
      getElementById: id => node(id),
      querySelectorAll: () => [],
    },
    getComputedStyle: () => ({ getPropertyValue: () => '' }),
  };
  vm.createContext(context);
  vm.runInContext(rail, context, { filename: '75_rail.js' });
  context.drawMini();
  return {
    bulk: node('mc-den').textContent,
    swe: node('mc-swe').textContent,
    coverageLabel: node('mc-cov-lbl').textContent,
    coverage: node('mc-cov').textContent,
    core: node('mini-core').innerHTML,
  };
}

function check(condition, message) {
  if (!condition) throw new Error(`FAIL ${message}`);
  console.log(`PASS ${message}`);
}

// No total depth: the highest cut or layer is the surface, and the panel says so.
{
  const pit = { meta: { total_depth: null }, temperature: [],
    density: [{ top: 50, bottom: 0, a: 260, b: null, c: null }], stratigraphy: [] };
  let out = runRail(pit);
  check(out.swe === '130 mm' && out.coverageLabel === 'no total depth' && out.coverage === 'from 50 cm', 'without a total depth SWE counts from the highest cut');
  out = runRail({ ...pit, stratigraphy: [{ top: 60, bottom: 0, gtype: 'RG' }] });
  check(out.swe === '156 mm' && out.coverage === 'from 60 cm', 'or from the highest layer');
  check(out.core.includes('>60</text>') && !out.core.includes('empty'), 'and the layers are drawn');
}

// Large TOP gap: backend extends 100 kg/m3 from 40 cm all the way to HS=100.
// Expected bulk = (100*80 + 400*20)/100 = 160 kg/m3; SWE = 160 mm.
// The obsolete >25% weighted-mean fallback would have returned 250/250.
{
  const out = runRail({
    meta: { total_depth: 100 },
    density: [
      { top: 40, bottom: 20, a: 100, b: null, c: null },
      { top: 20, bottom: 0, a: 400, b: null, c: null },
    ],
    stratigraphy: [],
    temperature: [],
  });
  check(out.bulk === '160 kg/m³', 'large top edge gap extends nearest interval in live bulk density');
  check(out.swe === '160 mm', 'large top edge gap extends nearest interval in live SWE');
  check(out.coverageLabel === 'gap-filled density', 'top edge extension remains labeled as gap-filled density coverage');
  check(out.coverage === '60 cm', 'top edge extension reports the filled extent');
}

// Large BOTTOM gap: backend extends 400 kg/m3 from 60 cm to ground.
// Expected bulk = (100*20 + 400*80)/100 = 340 kg/m3; SWE = 340 mm.
{
  const out = runRail({
    meta: { total_depth: 100 },
    density: [
      { top: 100, bottom: 80, a: 100, b: null, c: null },
      { top: 80, bottom: 60, a: 400, b: null, c: null },
    ],
    stratigraphy: [],
    temperature: [],
  });
  check(out.bulk === '340 kg/m³', 'large bottom edge gap extends nearest interval in live bulk density');
  check(out.swe === '340 mm', 'large bottom edge gap extends nearest interval in live SWE');
  check(out.coverage === '60 cm', 'bottom edge extension reports the filled extent');
}


// A swallowed interval must be dropped before the next overlap is resolved.
// This mirrors the backend's historical interval-precedence geometry exactly.
{
  const out = runRail({
    meta: { total_depth: 100, density_resolution_method: 'interval_precedence' },
    density: [
      { top: 100, bottom: 50, a: 200, b: null, c: null },
      { top: 80, bottom: 60, a: 900, b: null, c: null }, // swallowed by first
      { top: 70, bottom: 40, a: 400, b: null, c: null },
    ],
    stratigraphy: [], temperature: [],
  });
  // Backend resolves 100-50=200, 50-40=400, then extends 400 to ground.
  // Bulk = (50*200 + 50*400) / 100 = 300.
  check(out.bulk === '300 kg/m³', 'precedence live rail ignores swallowed interval for subsequent clipping');
  check(out.swe === '300 mm', 'precedence swallowed-interval SWE matches backend');
}


// Canonical overlap + gap case used in docs/DENSITY.md. The live rail must
// follow the selected pit-level method exactly.
for (const [method, expectedBulk, expectedSwe] of [
  ['interval_precedence', '315 kg/m³', '315 mm'],
  ['depth_grid_averaging', '320 kg/m³', '320 mm'],
]) {
  const out = runRail({
    meta: { total_depth: 100, density_resolution_method: method },
    density: [
      { top: 100, bottom: 70, a: 200, b: null, c: null },
      { top: 80, bottom: 50, a: 300, b: null, c: null },
      { top: 40, bottom: 20, a: 400, b: null, c: null },
    ],
    stratigraphy: [],
    temperature: [],
  });
  check(out.bulk === expectedBulk, `${method} live bulk matches backend canonical result`);
  check(out.swe === expectedSwe, `${method} live SWE matches backend canonical result`);
}

console.log('density live-rail parity tests passed');
