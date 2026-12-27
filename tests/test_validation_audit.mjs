// Every warning and blocker in docs/VALIDATION.md, end to end.
//
// Each case opens a fresh copy of the real page, fills a valid minimal pit,
// then creates one condition by typing into the fields the way a person would.
// It then checks the places a rule shows up, which must agree:
//
//   1. the section's own message box (✖ or ⚠ line)
//   2. the section header glyph
//   3. the sidebar pip
//   4. the §12 checklist row (where the section has one)
//   5. the Archive gate, validate()
//   6. the server: _validate_payload(), which /api/archive runs, on the exact
//      payload the form would send
//
// A blocker must show ✖ in 1–4, stop 5, and be refused by 6. A warning must
// show ⚠ in 1–4, and pass 5 and 6. Required §1 fields are the exception by
// design: they show as "not done" rather than ✖, so a blank new form is not
// painted red, and are listed when Archive is pressed.
//
// The first run of this audit found 19 of 60 cases wrong: a "Blocks archive"
// message that did not block, a §9 combination the form archived and the
// server refused, and six blockers invisible until Archive.
import { JSDOM, VirtualConsole } from "jsdom";
import { execFileSync, execSync } from "child_process";
import { readFileSync } from "fs";

const ROOT = new URL("..", import.meta.url).pathname;
let html = execSync(`python3 -c "import sys; sys.path.insert(0,'.'); from cryopit.web import _render_form; sys.stdout.write(_render_form())"`,
  { cwd: ROOT, maxBuffer: 1 << 24, env: { ...process.env, CRYOPIT_ENABLE_EDIT: "0" } }).toString()
  .replace(/__[A-Z0-9_]+__/g, "null");
const sleep = ms => new Promise(r => setTimeout(r, ms));
// The form checks itself 300 ms after the last change. On a busy computer Node may
// run a timer of 450 ms before one of 300 that was due first, but never two of the
// same length out of turn. So the wait for the form ends with one of 300.
const checked = async () => { await sleep(150); await sleep(300); };
// §1's place readout fetches its outlines; the page gets the real file.
const PLACES = JSON.parse(readFileSync(ROOT + "cryopit/static/places.json", "utf8"));

let pass = 0, fail = 0;
function check(cond, label) {
  if (cond) { console.log("PASS " + label); pass++; }
  else { console.log("FAIL " + label); fail++; }
}

async function open() {
  const errors = [];
  const vc = new VirtualConsole(); vc.on("jsdomError", e => errors.push(e.message));
  const dom = new JSDOM(html, { runScripts: "dangerously", url: "http://localhost:8502/", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) { w.fetch = url => Promise.resolve({ ok: true, json: () => Promise.resolve(
      String(url).endsWith("/static/places.json") ? PLACES : { pits: [], attachments: [] }) }); } });
  await sleep(300);
  const w = dom.window, d = w.document;
  const fire = el => { el.dispatchEvent(new w.Event("input", { bubbles: true })); el.dispatchEvent(new w.Event("change", { bubbles: true })); };
  return {
    w, d, errors,
    set(id, v) { const el = d.getElementById(id); el.value = String(v); fire(el); },
    // type into a field and leave it, as a person tabbing on would
    typeAndLeave(id, v) {
      const el = d.getElementById(id); el.focus(); el.value = String(v); fire(el);
      el.blur(); el.dispatchEvent(new w.FocusEvent("focusout", { bubbles: true }));
    },
    typeAndStay(id, v) { const el = d.getElementById(id); el.focus(); el.value = String(v); fire(el); },
    // vals fill a new row's editable inputs in screen order; null = leave blank
    row(t, vals) {
      w.addRow(t);
      const body = d.getElementById({ t: "tb", d: "db", l: "lb", s: "sb", sa: "ssab" }[t]);
      const tr = body.lastElementChild;
      const ins = [...tr.querySelectorAll("input[type=number]")].filter(i => !i.readOnly);
      vals.forEach((v, i) => { if (v !== null && ins[i]) { ins[i].value = String(v); fire(ins[i]); } });
      return tr;
    },
    click(sel) { d.querySelector(sel).click(); },
    close() { w.close(); },
  };
}

function baseline(h) {
  h.set("loc", "Grand Mesa, CO"); h.w.onLoc();
  h.set("site", "GM1"); h.set("date", "2026-01-15"); h.w.updateId();
  h.set("depth", 100); h.set("recby", "Ann"); h.set("surv", "Ben");
}

function state(h, sec) {
  const { d } = h;
  const s = d.getElementById(sec);
  const boxes = [...s.querySelectorAll(".warn-box,.soft-warn")].filter(b => b.style.display !== "none" && b.textContent.trim());
  const cls = (el, map) => { if (!el) return null; for (const [c, v] of map) if (el.classList.contains(c)) return v; return "none"; };
  const ci = d.querySelector(`#cl-items .ci[data-t="${sec}"] .cd`);
  return {
    box: boxes.some(b => b.classList.contains("has-block")) ? "block" : boxes.some(b => b.classList.contains("has-warn")) ? "warn" : "none",
    text: boxes.map(b => b.textContent.trim()).join(" | "),
    header: cls(s.querySelector(".sec-hd .sec-status"), [["is-block", "block"], ["is-warn", "warn"]]),
    pip: cls(d.getElementById("p" + sec.slice(1)), [["block", "block"], ["warn", "warn"], ["done", "done"]]),
    checklist: ci ? ({ "✖": "block", "⚠": "warn" }[ci.textContent.trim()] || "none") : null,
  };
}

// [id, section, kind, description, action, expected text in the section box]
// kind: block | warn | none | required
const CASES = [
  ["baseline", "s1", "none", "valid minimal pit", () => {}],
  // §1 identity: required fields
  ["s1-no-location", "s1", "required", "Location not selected", h => { h.set("loc", ""); h.w.onLoc(); }],
  ["s1-no-site", "s1", "required", "Site empty", h => { h.set("site", ""); h.w.updateId(); }],
  ["s1-no-recby", "s1", "required", "Recorded by empty", h => h.set("recby", "")],
  ["s1-recby-spaces", "s1", "required", "Recorded by only spaces", h => h.set("recby", "   ")],
  ["s1-surv-spaces", "s1", "required", "Field observers only spaces", h => h.set("surv", "  ")],
  ["s1-no-surv", "s1", "required", "Field observers empty", h => h.set("surv", "")],
  ["s1-no-date", "s1", "required", "Date empty", h => { h.set("date", ""); h.w.updateId(); }],
  // §1 times and site measurements
  ["s1-bad-date", "s1", "block", "Date 20260230", h => h.typeAndStay("date", "20260230"), "Date (20260230) must be a real date"],
  ["s1-short-date", "s1", "block", "Date 202602, field left", h => h.typeAndLeave("date", "202602"), "Date (202602)"],
  ["s1-typing-date", "s1", "required", "Date 202602, still typing (no ✖ yet, but no date)", h => h.typeAndStay("date", "202602")],
  ["s1-bad-time", "s1", "block", "Pit open 2575", h => h.typeAndLeave("po", "2575"), "Pit open (2575) must be a valid 24-hour time"],
  ["s1-short-time", "s1", "block", "Pit open 83, field left", h => h.typeAndLeave("po", "83"), "Pit open (83)"],
  ["s1-dawn-time", "s1", "warn", "Pit open 0530", h => h.set("po", "0530"), "should that be 17:30"],
  ["s1-depth-1201", "s1", "block", "Total depth 1201", h => h.set("depth", 1201), "exceeds 1200 cm"],
  ["s1-depth-neg", "s1", "block", "Total depth -5", h => h.set("depth", -5), "cannot be negative"],
  ["s1-depth-650", "s1", "warn", "Total depth 650", h => h.set("depth", 650), "unusually deep"],
  ["s1-no-depth", "s1", "warn", "Densities without a total depth", h => { h.set("depth", ""); h.row("d", [50, 0, 250]); }, "Total depth is missing. SWE counts from the highest cut or layer instead"],
  ["s1-slope-91", "s1", "block", "Slope 91", h => h.set("slope", 91), "Slope (91°)"],
  ["s1-lat-95", "s1", "block", "Latitude 95", h => h.set("lat", 95), "Latitude (95°)"],
  ["s1-lon-200", "s1", "block", "Longitude 200", h => h.set("lon", 200), "Longitude (200°)"],
  ["s1-elev-9000", "s1", "block", "Elevation 9000", h => h.set("elev", 9000), "Elevation (9000 m)"],
  // §1 coordinates, read as a place (31_place.js)
  ["s1-coords-fine", "s1", "none", "Coordinates on Grand Mesa", h => { h.set("lat", "39.03"); h.set("lon", "-108.06"); }],
  ["s1-coords-far", "s1", "warn", "Longitude 108.06 at Grand Mesa (minus left off)", h => { h.set("lat", "39.03"); h.set("lon", "108.06"); },
    "Coordinates are 10,587 km from Grand Mesa, CO. Check their order and signs, or the Location"],
  ["s1-coords-sea", "s1", "warn", "UTM 12S at a location not in the list", h => {
    h.set("loc", "__c"); h.w.onLoc(); h.set("loc-c", "Ridge"); h.set("utme", "754496"); h.set("utmn", "4324220"); h.set("utmz", "12S"); },
    "Coordinates are at sea. Check their order and signs"],
  ["s1-en-swapped", "s1", "warn", "Easting and northing swapped", h => { h.set("utme", "4324220"); h.set("utmn", "754496"); h.set("utmz", "12N"); },
    "Easting and northing look swapped: an easting has 6 digits"],
  // §2 weather: the form clears the contradictory side
  ["s2-none-then-snow", "s2", "none", "Precip type None, then Snow", h => {
    h.click('input[name=pt][value="None"]'); h.click('input[name=pt][value="Snow"]'); }],
  ["s2-rate-then-none", "s2", "none", "Precip rate Light, then None", h => {
    h.click('input[name=pr][value="Light (1 cm/hr)"]'); h.click('input[name=pr][value="None"]'); }],
  // §3 interval board: a density is snow's whether typed or worked out
  ["s3-density-5000", "s3", "block", "Sample B: depth 20, density 5000", h => { h.set("ib-d-b", 20); h.set("ib-r-b", 5000); },
    "Interval board sample B: density (5000 kg/m³) is outside 1–917 kg/m³ (ice is 917)"],
  ["s3-worked-out", "s3", "block", "Sample A: depth 1 cm, SWE 400 mm (works out to 40000 kg/m³)", h => { h.set("ib-d-a", 1); h.set("ib-s-a", 400); },
    "Interval board sample A: density (40000 kg/m³) is outside 1–917 kg/m³"],
  ["s3-depth-0", "s3", "block", "Sample C: depth 0, density 300", h => { h.set("ib-d-c", 0); h.set("ib-r-c", 300); },
    "Interval board sample C: depth (0 cm) must be above 0"],
  ["s3-depth-5000", "s3", "block", "Sample A: depth 5000, density 300", h => { h.set("ib-d-a", 5000); h.set("ib-r-a", 300); },
    "Interval board sample A: depth (5000 cm) exceeds 1200 cm, deeper than any recorded seasonal snowpack"],
  ["s3-deeper-than-pit", "s3", "warn", "Sample B: depth 120 in a 100 cm pit", h => { h.set("ib-d-b", 120); h.set("ib-r-b", 100); },
    "Interval board sample B: depth (120 cm) is more than the 100 cm total depth. Check the reading."],
  ["s3-as-deep-as-pit", "s3", "none", "Sample B: depth 100 in a 100 cm pit", h => { h.set("ib-d-b", 100); h.set("ib-r-b", 100); }],
  ["s3-fine", "s3", "none", "Sample A: depth 20, density 300", h => { h.set("ib-d-a", 20); h.set("ib-r-a", 300); }],
  ["s3-ice", "s3", "none", "Sample A: depth 10, density 917 (ice, the edge)", h => { h.set("ib-d-a", 10); h.set("ib-r-a", 917); }],
  // §4 temperature
  ["s4-height-above-hs", "s4", "block", "Height 150 in a 100 cm pit", h => { h.row("t", [150, -5]); h.row("t", [0, -1]); }, "Temperature height 150 cm is more than 10 cm above the 100 cm snow surface"],
  ["s4-height-below-10", "s4", "block", "Height -11", h => { h.row("t", [100, -5]); h.row("t", [-11, -1]); }, "Temperature height -11 cm is more than 10 cm below the ground"],
  ["s4-heights-out", "s4", "block", "Heights 150 and 120 in a 100 cm pit", h => { h.row("t", [150, -5]); h.row("t", [120, -4]); h.row("t", [0, -1]); }, "Temperature heights 150, 120 cm are more than 10 cm above the 100 cm snow surface"],
  ["s4-above-surface", "s4", "warn", "Height 105 in a 100 cm pit (uneven surface)", h => { h.row("t", [105, -5]); h.row("t", [0, -1]); }, "Temperature height 105 cm is above the 100 cm snow surface. Check the reading."],
  ["s4-above-surface-max", "s4", "warn", "Height 110, the edge of the band", h => { h.row("t", [110, -5]); h.row("t", [0, -1]); }, "above the 100 cm snow surface"],
  ["s4-above-band", "s4", "block", "Height 110.5, past the band", h => { h.row("t", [110.5, -5]); h.row("t", [0, -1]); }, "Temperature height 110.5 cm is more than 10 cm above the 100 cm snow surface"],
  ["s4-ground-reading", "s4", "quiet", "Height -5 (a soil reading, labelled in the CSV header)", h => { h.row("t", [100, -5]); h.row("t", [-5, -1]); }],
  ["s4-temp-minus41", "s4", "block", "-41 °C", h => { h.row("t", [100, -41]); h.row("t", [0, -1]); }, "-41 °C at 100 cm is below any plausible snow temperature"],
  ["s4-temp-minus40", "s4", "warn", "-40 °C exactly (warns, does not block)", h => { h.row("t", [100, -40]); h.row("t", [0, -1]); }, "-40 °C at 100 cm is unusually cold for snow. Check the reading."],
  ["s4-temp-minus30", "s4", "warn", "-30 °C", h => { h.row("t", [100, -30]); h.row("t", [0, -1]); }, "unusually cold for snow"],
  ["s4-temp-half", "s4", "quiet", "+0.5 °C (wet snow: instruments read either side of zero)", h => { h.row("t", [100, 0.5]); h.row("t", [0, 0]); }],
  ["s4-temp-plus2", "s4", "warn", "+2 °C", h => { h.row("t", [100, 2]); h.row("t", [0, -1]); }, "+2 °C at 100 cm is above freezing. Check the reading."],
  ["s4-temp-plus10", "s4", "warn", "+10 °C exactly (warns, does not block)", h => { h.row("t", [100, 10]); h.row("t", [0, -1]); }, "+10 °C at 100 cm is above freezing"],
  ["s4-temp-plus10.1", "s4", "block", "+10.1 °C", h => { h.row("t", [100, 10.1]); h.row("t", [0, -1]); }, "+10.1 °C at 100 cm is above any plausible snow temperature"],
  ["s4-temp-1000", "s4", "block", "+1000 °C", h => { h.row("t", [100, 1000]); h.row("t", [0, -1]); }, "+1000 °C at 100 cm is above any plausible snow temperature"],
  ["s4-temp-warm-pair", "s4", "block", "+20 and +15 °C", h => { h.row("t", [100, 20]); h.row("t", [50, 15]); h.row("t", [0, -1]); }, "+20 °C at 100 cm and +15 °C at 50 cm are above any plausible snow temperature"],
  ["s4-temp-hot-no-height", "s4", "block", "+20 °C with no height", h => { h.row("t", [100, -5]); h.row("t", [null, 20]); h.row("t", [0, -1]); }, "+20 °C with no height is above any plausible snow temperature"],
  ["s4-no-temp", "s4", "quiet", "Height with no temperature (left out at Archive)", h => { h.row("t", [100, -5]); h.row("t", [50, null]); h.row("t", [0, -1]); }],
  ["s4-temp-no-height", "s4", "warn", "Temperature with no height", h => { h.row("t", [100, -5]); h.row("t", [null, -3.5]); h.row("t", [0, -1]); }, "-3.5 °C has no height"],
  ["s4-coverage", "s4", "warn", "Readings only at 50 cm", h => h.row("t", [50, -5]), "Temperature readings stop at 50 cm, above the ground (0 cm)"],
  ["s4-coverage-top", "s4", "warn", "Readings start at 80 cm in a 100 cm pit", h => { h.row("t", [80, -5]); h.row("t", [0, -1]); }, "Temperature readings start at 80 cm, below the 100 cm snow surface"],
  ["s4-bad-start", "s4", "block", "Profile start 2500", h => h.typeAndLeave("ts", "2500"), "Profile start (2500)"],
  ["s4-dawn-end", "s4", "warn", "Profile end 0600", h => h.set("te", "0600"), "should that be 18:00"],
  ["s4-end-before-start", "s4", "warn", "Profile end 0830, start 0900", h => { h.set("ts", "0900"); h.set("te", "0830"); }, "Profile end (0830) is before Profile start (0900). Check the times."],
  ["s4-start-before-open", "s4", "warn", "Profile start 0845, pit open 0900", h => { h.set("po", "0900"); h.set("ts", "0845"); }, "Profile start (0845) is before Pit open (0900). Check the times."],
  ["s4-times-in-order", "s4", "quiet", "Pit open 0830, profile 0845 to 0900", h => { h.set("po", "0830"); h.set("ts", "0845"); h.set("te", "0900"); }],
  // §5 density
  ["s5-inverted", "s5", "block", "Interval 50–60", h => { h.row("d", [100, 0, 250]); h.row("d", [50, 60, 250]); }, "Density interval 50–60 cm needs a top greater than the bottom"],
  ["s5-inverted-pair", "s5", "block", "Intervals 50–60 and 30–40", h => { h.row("d", [100, 0, 250]); h.row("d", [50, 60, 250]); h.row("d", [30, 40, 250]); }, "Density intervals 50–60, 30–40 cm need a top greater than the bottom"],
  ["s5-top-above-hs", "s5", "block", "Top 120 > 100", h => h.row("d", [120, 0, 250]), "Density interval 120–0 cm starts more than 10 cm above the 100 cm snow surface"],
  ["s5-top-above-surface", "s5", "warn", "Top 105 in a 100 cm pit (uneven surface)", h => h.row("d", [105, 0, 250]), "Density interval 105–0 cm starts above the 100 cm snow surface; SWE counts it from 100 cm down"],
  ["s5-top-band-edge", "s5", "warn", "Top 110, the edge of the band", h => h.row("d", [110, 0, 250]), "starts above the 100 cm snow surface"],
  ["s5-top-past-band", "s5", "block", "Top 110.5, past the band", h => h.row("d", [110.5, 0, 250]), "Density interval 110.5–0 cm starts more than 10 cm above the 100 cm snow surface"],
  ["s5-negative", "s5", "block", "Bottom -5", h => h.row("d", [100, -5, 250]), "Density interval 100–-5 cm goes below the ground (0 cm)"],
  ["s5-rho-1000", "s5", "block", "Density 1000", h => h.row("d", [100, 0, 1000]), "Density 1000 kg/m³ in profile A at 100–0 cm is outside 1–917 kg/m³ (ice is 917)"],
  ["s5-rho-0", "s5", "block", "Density 0", h => h.row("d", [100, 0, 0]), "Density 0 kg/m³ in profile A at 100–0 cm is outside 1–917 kg/m³ (ice is 917)"],
  ["s5-rho-pair", "s5", "block", "A 1000 and B 950 in one interval", h => { h.row("d", [100, 50, 1000, 950]); h.row("d", [50, 0, 250]); }, "Densities 1000 kg/m³ in profile A at 100–50 cm and 950 kg/m³ in profile B at 100–50 cm are outside 1–917 kg/m³ (ice is 917)"],
  ["s5-rho-30", "s5", "warn", "Density 30", h => h.row("d", [100, 0, 30]), "Density 30 kg/m³ in profile A at 100–0 cm is unusual for snow (typical 50–700 kg/m³; ice layers reach 917). Check the reading."],
  ["s5-no-reading", "s5", "quiet", "Interval with no reading (left out at Archive)", h => { h.row("d", [100, 50, 250]); h.row("d", [50, 40]); h.row("d", [40, 0, 260]); }],
  ["s5-reading-no-interval", "s5", "warn", "Reading with no interval", h => { h.row("d", [100, 0, 250]); h.row("d", [null, null, 250]); }, "Density interval ?–? cm needs a top and a bottom"],
  ["s5-reading-no-bottom", "s5", "warn", "Reading with a top only", h => { h.row("d", [100, 0, 250]); h.row("d", [50, null, 250]); }, "Density interval 50–? cm needs a top and a bottom"],
  ["s5-overlap", "s5", "warn", "100–40 and 60–0 overlap", h => { h.row("d", [100, 40, 250]); h.row("d", [60, 0, 260]); }, "Density interval 60–0 cm overlaps the interval above it; interval precedence clips it"],
  ["s5-disagree", "s5", "warn", "A 200 vs B 400", h => h.row("d", [100, 0, 200, 400]), "Density profiles disagree by more than 25% at 100–0 cm. Check the readings."],
  ["s5-coverage", "s5", "warn", "Only 50–40 sampled", h => h.row("d", [50, 40, 250]), "Density intervals stop at 40 cm, above the ground (0 cm)"],
  // §6 LWC
  ["s6-inverted", "s6", "block", "40–60", h => h.row("l", [40, 60, 1.5]), "LWC interval 40–60 cm needs a top greater than the bottom"],
  ["s6-top-above-hs", "s6", "block", "Top 120", h => h.row("l", [120, 100, 1.5]), "LWC interval 120–100 cm starts more than 10 cm above the 100 cm snow surface"],
  ["s6-top-above-surface", "s6", "warn", "Top 105 (uneven surface)", h => h.row("l", [105, 95, 1.5]), "LWC interval 105–95 cm starts above the 100 cm snow surface"],
  ["s6-negative", "s6", "block", "Bottom -5", h => h.row("l", [10, -5, 1.5]), "LWC interval 10–-5 cm goes below the ground (0 cm)"],
  ["s6-perm-13", "s6", "block", "Permittivity 13", h => h.row("l", [100, 90, 13]), "Permittivity 13 in profile A at 100–90 cm is outside snow's range: above 1 (air), up to 12 (slush)"],
  ["s6-perm-1", "s6", "block", "Permittivity 1", h => h.row("l", [100, 90, 1]), "Permittivity 1 in profile A at 100–90 cm is outside snow's range"],
  ["s6-no-sensor", "s6", "warn", "Readings, no LWC sensor", h => h.row("l", [100, 90, 1.5]), "no sensor is given"],
  ["s6-no-perm", "s6", "quiet", "Interval with no permittivity (left out at Archive)", h => h.row("l", [100, 90])],
  ["s6-perm-no-interval", "s6", "warn", "Permittivity with no interval", h => h.row("l", [null, null, 1.5]), "LWC interval ?–? cm needs a top and a bottom"],
  ["s6-coverage", "s6", "warn", "Only 100–40 sampled", h => { h.set("lwc-inst", "A2 Photonic WISe"); h.row("l", [100, 40, 1.5]); }, "LWC intervals stop at 40 cm, above the ground (0 cm)"],
  ["s6-coverage-top", "s6", "warn", "Only 80–0 sampled", h => { h.set("lwc-inst", "A2 Photonic WISe"); h.row("l", [80, 0, 1.5]); }, "LWC intervals start at 80 cm, below the 100 cm snow surface"],
  ["s6-whole", "s6", "quiet", "100–0 sampled", h => { h.set("lwc-inst", "A2 Photonic WISe"); h.row("l", [100, 50, 1.5]); h.row("l", [50, 0, 1.6]); }],
  // §7 stratigraphy (row inputs: top, bottom, 3 grain sizes, ρA, ρB)
  ["s7-inverted", "s7", "block", "Layer 40–60", h => { h.row("s", [100, 60]); h.row("s", [40, 60]); }, "Stratigraphy layer 40–60 cm needs a top greater than the bottom"],
  ["s7-top-above-hs", "s7", "block", "Top 120", h => h.row("s", [120, 0]), "Stratigraphy layer 120–0 cm starts more than 10 cm above the 100 cm snow surface"],
  ["s7-top-above-surface", "s7", "warn", "Top 105 (uneven surface)", h => h.row("s", [105, 0]), "Stratigraphy layer 105–0 cm starts above the 100 cm snow surface"],
  ["s7-negative", "s7", "block", "Bottom -5", h => h.row("s", [100, -5]), "Stratigraphy layer 100–-5 cm goes below the ground (0 cm)"],
  ["s7-rho-1000", "s7", "block", "Layer ρA 1000", h => { h.w.setLayerDensity(true); h.row("s", [100, 0, null, null, null, 1000]); }, "Layer density 1000 kg/m³ in ρA at 100–0 cm is outside 1–917 kg/m³ (ice is 917)"],
  ["s7-rho-row2-b", "s7", "block", "Layer 50–0 ρB 0 is named by its layer", h => {
    h.w.setLayerDensity(true); h.row("s", [100, 50, null, null, null, 250, 250]); h.row("s", [50, 0, null, null, null, 250, 0]); }, "Layer density 0 kg/m³ in ρB at 50–0 cm is outside 1–917 kg/m³ (ice is 917)"],
  ["s7-rho-30", "s7", "warn", "Layer density 30", h => { h.w.setLayerDensity(true); h.row("s", [100, 0, null, null, null, 30]); }, "Layer density 30 kg/m³ in ρA at 100–0 cm is unusual for snow"],
  ["s7-no-bottom", "s7", "warn", "Top only", h => { h.row("s", [100, 50]); h.row("s", [50, null]); }, "Stratigraphy layer 50–? cm needs a top and a bottom"],
  ["s7-coverage", "s7", "warn", "Layers 100–50 only", h => h.row("s", [100, 50]), "Stratigraphy layers stop at 50 cm, above the ground (0 cm)"],
  // §8 SSA
  ["s8-no-value", "s8", "quiet", "Height with no SSA value (left out at Archive)", h => h.row("sa", [30])],
  ["s8-value-no-height", "s8", "warn", "SSA values with no height", h => h.row("sa", [null, 1.1, 20.5, 25]), "SSA 25 has no height"],
  ["s8-signal-no-height", "s8", "warn", "A signal alone, with no height", h => h.row("sa", [null, 1.1]), "Signal 1.1 has no height"],
  ["s8-height-above-hs", "s8", "block", "SSA height 150 in a 100 cm pit", h => h.row("sa", [150, 1.1, 20.5, 25]), "SSA height 150 cm is more than 10 cm above the 100 cm snow surface"],
  ["s8-height-above-surface", "s8", "warn", "SSA height 105 (uneven surface)", h => h.row("sa", [105, 1.1, 20.5, 25]), "SSA height 105 cm is above the 100 cm snow surface. Check the reading."],
  ["s8-height-below-ground", "s8", "block", "SSA height -5", h => h.row("sa", [-5, 1.1, 20.5, 25]), "SSA height -5 cm is below the ground (0 cm)"],
  ["s8-bad-cal-time", "s8", "block", "Calibration time 2500", h => h.typeAndLeave("ssa-cal-time", "2500"), "Calibration time (2500)"],
  ["s8-dawn-cal-time", "s8", "warn", "Calibration time 0600", h => h.set("ssa-cal-time", "0600"), "should that be 18:00"],
  ["s8-cal-no-inst", "s8", "block", "Spectralon levels, no SSA instrument", h => h.set("ssa-spec", "99,60,40"), "Select the SSA instrument"],
  // §9: combinations the server refuses must be impossible in the form
  ["s9-none-inst-then-ssa", "s9", "none", "Tick 'No instruments used', then record SSA", h => {
    h.click("#none-inst"); h.row("sa", [30, 1.1, 20.5, 25]); }],
  ["s9-ssa-then-none-inst", "s9", "none", "Record SSA, then tick 'No instruments used'", h => {
    h.row("sa", [30, 1.1, 20.5, 25]); h.click("#none-inst"); }],
];

// Six pages at a time: each case mostly waits for its own page's timers.
const results = new Array(CASES.length);
let next = 0;
async function worker() {
  while (next < CASES.length) { const i = next++; results[i] = await runCase(CASES[i]); }
}
async function runCase([id, sec, kind, desc, act, text]) {
  const h = await open();
  baseline(h);
  await sleep(100);
  await act(h);
  await checked();
  // the map of places is fetched on the first coordinates; on a busy computer it
  // may still be on its way, or have come too late to be painted yet
  if (h.w.eval("!!_placesWait")) { await h.w.eval("_placesWait"); await sleep(300); }
  const st = state(h, sec);
  const v = h.w.validate();
  const others = ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9"]
    .filter(s => s !== sec && state(h, s).box === "block");
  const result = { id, sec, kind, desc, text, st, gate: v.e, payload: JSON.parse(JSON.stringify(v.p)), others, errors: h.errors };
  if (id.startsWith("s9")) {
    result.noInstChecked = h.d.getElementById("none-inst").checked;
    result.noInstDisabled = h.d.getElementById("none-inst").disabled;
  }
  h.close();
  return result;
}
await Promise.all(Array.from({ length: 6 }, worker));

// server verdicts in one batch, on the payloads the form produced
const server = JSON.parse(execFileSync("python3", ["-c", `
import json, sys
sys.path.insert(0, '.')
from cryopit.repository import _validate_payload
print(json.dumps([_validate_payload(p) for p in json.load(sys.stdin)]))
`], { cwd: ROOT, input: JSON.stringify(results.map(r => r.payload)), maxBuffer: 1 << 24 }).toString());

results.forEach((r, i) => {
  const refused = server[i];
  const tag = `${r.id} (${r.desc})`;
  const where = `box=${r.st.box} header=${r.st.header} pip=${r.st.pip} checklist=${r.st.checklist}`;
  if (r.kind === "block") {
    check(r.st.box === "block", `${tag}: ✖ in the section box [${where}]`);
    check(r.st.header === "block" && r.st.pip === "block" && (r.st.checklist ?? "block") === "block",
          `${tag}: header, pip and checklist agree on ✖ [${where}]`);
    if (r.text) check(r.st.text.includes(r.text), `${tag}: message names the problem ("${r.text}")`);
    check(r.gate.length > 0, `${tag}: Archive is blocked`);
    check(!!refused, `${tag}: server refuses${refused ? ` ("${refused}")` : ""}`);
    // measurement refusals are worded once, so the server says what Archive said
    if (/^s(4-(height|heights|above-band|temp)|[3567]-)/.test(r.id))
      check(r.gate.some(g => g + "." === refused),
            `${tag}: the server's refusal is the form's, word for word (form: ${JSON.stringify(r.gate)})`);
  } else if (r.kind === "warn") {
    check(r.st.box === "warn", `${tag}: ⚠ in the section box [${where}]`);
    check(r.st.header === "warn" && r.st.pip === "warn" && (r.st.checklist ?? "warn") === "warn",
          `${tag}: header, pip and checklist agree on ⚠ [${where}]`);
    if (r.text) check(r.st.text.includes(r.text), `${tag}: message names the problem ("${r.text}")`);
    check(r.gate.length === 0, `${tag}: Archive still allowed${r.gate.length ? ` (blocked: ${r.gate.join("; ")})` : ""}`);
    check(!refused, `${tag}: server accepts${refused ? ` (refused: ${refused})` : ""}`);
  } else if (r.kind === "quiet") {
    // in progress, not wrong: nothing is raised anywhere, and Archive goes on
    check(r.st.box === "none" && r.st.header !== "warn" && r.st.header !== "block"
          && r.st.pip !== "warn" && r.st.pip !== "block" && !r.st.checklist?.match(/warn|block/),
          `${tag}: nothing raised anywhere [${where}]`);
    check(r.gate.length === 0, `${tag}: Archive still allowed${r.gate.length ? ` (blocked: ${r.gate.join("; ")})` : ""}`);
    check(!refused, `${tag}: server accepts${refused ? ` (refused: ${refused})` : ""}`);
  } else if (r.kind === "required") {
    check(r.st.pip !== "done", `${tag}: §1 is not marked done`);
    check(r.gate.length > 0, `${tag}: Archive lists the missing field`);
    check(!!refused, `${tag}: server refuses${refused ? ` ("${refused}")` : ""}`);
  } else {
    check(r.gate.length === 0, `${tag}: Archive allowed${r.gate.length ? ` (blocked: ${r.gate.join("; ")})` : ""}`);
    check(!refused, `${tag}: server accepts${refused ? ` (refused: ${refused})` : ""}`);
  }
  check(r.others.length === 0, `${tag}: no stray ✖ in other sections${r.others.length ? " (" + r.others.join(",") + ")" : ""}`);
  check(r.errors.length === 0, `${tag}: no script errors${r.errors.length ? " " + r.errors.join(" | ") : ""}`);
  if (r.id.startsWith("s9")) {
    check(!r.noInstChecked && r.noInstDisabled, `${tag}: 'No instruments used' is unticked and locked while SSA data exists`);
  }
});

// A time being typed is not flagged until the field is left.
{
  const h = await open(); baseline(h);
  h.typeAndStay("po", "08"); await checked();
  check(!state(h, "s1").text.includes("Pit open"), "a part-typed time is not flagged while its field has focus");
  h.d.getElementById("po").blur(); h.d.getElementById("po").dispatchEvent(new h.w.FocusEvent("focusout", { bubbles: true }));
  await sleep(100);
  check(state(h, "s1").text.includes("Pit open (08)"), "it is flagged as soon as the field is left");
  h.typeAndLeave("po", "0830"); await checked();
  check(state(h, "s1").box === "none", "and the flag clears once it is corrected");
  h.close();
}

console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
