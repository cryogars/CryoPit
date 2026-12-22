# Errors and warnings

Every check CryoPit makes, what triggers it, and whether it stops you.

## Two severities

| | appearance | effect |
|---|---|---|
| **✖ Blocks archive** | red, solid box | Archive refuses until it is fixed |
| **⚠ Warning** | amber, solid box | advisory — Archive still works |

Both stay on screen until the condition clears. They appear in four places, all
driven from one state so they cannot disagree:

- the section's own box, with the specific message
- the section header, as a glyph — `✖` / `⚠` — which stays visible even
  when the section is **collapsed** (a complete section's header has none)
- the sidebar pip
- the section's row in the required items (the panel the top bar's % opens)

A section with warnings shows `⚠` in all four, not a green tick in the required
items and `⚠` on the header.

**Blocking rules mirror the server exactly, wording included.** Anything that
blocks in the form would also be refused by `save_pit()`; the point of showing
it live is that you find out while you are standing at the pit rather than at
the end.

The server does not rely on the form. A request sent to `/api/archive` or
`/api/download` by any other client meets the same rules, and the server also
refuses what no field of the form can hold:

- a measurement that is not a real number (text such as `"300"`,
  `true`/`false`, NaN or infinity), or one beyond ±1,000,000,000;
- text that is not a string, is not valid Unicode, or holds a control
  character (the form leaves those out of pasted text; tabs are kept);
- a line break anywhere but the comment boxes;
- text longer than its field: 24 characters for the Pit ID and the campaign,
  5,000 for a comment box, 200 for any other field (the form's fields stop
  typing there; the limits come from `text_limits.py`);
- a choice the form does not offer: weather, ground, vegetation, the GPS
  uncertainty unit, the UTM hemisphere, the SSA instrument, or an
  interval-board sample other than A, B or C, each once;
- a serial number on a survey/documentation row, which has no serial field;
- SSA measurements while §9's *SSA / NIR Box* is not marked used (the form
  sets it, see §8).

A request that breaks a rule is refused with a message naming the field, and
nothing is written. The profile preview (`/api/profile`) applies only the first
four, because it renders unfinished pits and writes nothing.
`tests/test_server_validation.py` covers this, and checks every fixed list
against the templates.

**Problems are named by where they are, not by row number.** §4–§8 name a
height or an interval as its table shows it (`40 cm`, `100–90 cm`, `50–? cm`)
and a reading by its value, and by its profile where a row has more than one.
Each rule is one line, however many rows break it; a long list names the first
six, then counts the rest:

> ✖ Blocks archive: Density intervals 50–60, 30–40 cm need a top greater than the bottom
>
> ✖ Blocks archive: Density 1000 kg/m³ in profile A at 100–90 cm is outside 1–917 kg/m³ (ice is 917)
>
> ⚠ +3 °C at 40 cm and +2 °C at 30 cm are above freezing. Check the readings.

A measurement cell is coloured exactly when a line says why: red for ✖, amber
for ⚠. The server refuses with the same words as the form's Archive message
(`_interval_error` and `_temperature_error` in `repository.py`); only its
field-type messages, which the form can never trigger, still number rows.

---

## §1 Identity

| | severity | rule |
|---|---|---|
| Missing location | required | Archive needs a location |
| Missing site | required | |
| Missing Pit ID | required | site + date, or typed by hand |
| Pit ID longer than 24 characters | ✖ | with the campaign it begins every file and folder name of the pit, so Excel opens its CSVs and Windows takes its paths; an automatic ID keeps the date and as much of the site as fits |
| Pit ID whose folder another pit has | ✖ | server: a folder name keeps only letters, digits, `-` and `_`, and ignores capitals, so on the same date and campaign `Pit 1` and `Pit_1`, or `Ridge` and `RIDGE`, would share one; refused before anything is saved |
| Missing Recorded by / Field observers | required | whitespace alone does not count |
| Missing date | required | |
| Date not a real `YYYYMMDD` date | ✖ | typed `YYYYMMDD` and read back under the field (*"Tue 10 Feb 2026"*). Eight digits that are no date (`20260230`) are flagged at once, fewer once you leave the field, as with times. The server refuses a date that is not a real `YYYY-MM-DD` |
| Time not a valid 24-hour `HHMM` | ✖ | Pit open here; Profile start/end (§4) and Calibration time (§8) follow the same rule, each in its own section. A time still being typed is checked once you leave the field, so `08` is not flagged on the way to `0830` |
| Time between `0000` and `0659` | ⚠ | *"reads 05:30. Working before dawn, or should that be 17:30?"*, the usual 12-hour slip |
| Total depth above 1200 cm | ✖ | deeper than any recorded seasonal snowpack (about 11.8 m) |
| Total depth negative | ✖ | |
| Total depth above 500 cm | ⚠ | *"unusually deep. Check the units (cm, not mm)"*; still archives |
| Slope outside 0–90° | ✖ | |
| Latitude outside −90 to 90°, longitude outside −180 to 180° | ✖ | when latitude and longitude were swapped, the place readout offers **Swap them** |
| Coordinates more than 50 km from the Location | ⚠ | *"Coordinates are 10,587 km from Grand Mesa, CO. Check their order and signs, or the Location"*. For the four sites in the list; the readout under the coordinates offers the change that brings them back (**Use −108.0600**, **Use 12N**), when one does |
| Coordinates at sea | ⚠ | *"Coordinates are at sea. Check their order and signs"*, for a Location not in the list |
| Easting of 7 digits, northing of 6 | ⚠ | *"Easting and northing look swapped: an easting has 6 digits"*, with **Swap them** |
| Elevation outside −430 to 8850 m | ✖ | Dead Sea shore to the summit of Everest |

The limits are inclusive: 1200 cm, 90°, and 8850 m are accepted.

**Required fields block Archive but are not shown as ✖.** A blank required
field leaves §1's sidebar pip and required item unticked, and is
listed by name when Archive is pressed. It is not painted red while empty:
every new pit starts with all of them blank, and a form that opens covered
in ✖ marks before anything has been typed says nothing useful.

## §2 Weather

Weather fields are multi-select because conditions can change while a pit is
open. Select every observed precipitation rate, precipitation type, sky
condition, and wind category. `None` cannot be combined with a specific
precipitation rate or type; choosing either side clears the other in the form,
and the server rejects contradictory payloads. Sequence is not inferred — use
the weather comments when the order or timing of a transition matters.

## §3 Ground

| | severity | rule |
|---|---|---|
| Interval board depth or SWE not above 0 | ✖ | |
| Interval board depth above 1200 cm | ✖ | the total depth's own limit (§1) |
| Interval board depth above the pit's total depth | ⚠ | *"Interval board sample A: depth (60 cm) is more than the 45 cm total depth. Check the reading."* Not ✖: the board stands beside the pit, where the wind may leave more snow |
| Interval board density outside 1–917 kg/m³ | ✖ | as in §5, whether typed or worked out from depth and SWE |

## §4 Temperature

Heights are measured **up from the ground**: a 40 cm pack runs 40, 30, 20, 10, 0.

| | severity | rule |
|---|---|---|
| Height more than 10 cm above total depth | ✖ | beyond any uneven surface; a typo |
| Height up to 10 cm above total depth | ⚠ | legitimate: total depth is measured at one spot, and the surface along the pit wall is rarely flat |
| Height below −10 cm | ✖ | a probe sits just under the interface; deeper is a typo |
| Height from −10 to 0 cm | — | a soil reading, labelled in the CSV header |
| Temperature below −40 °C | ✖ | below any plausible snow temperature; −40 itself warns |
| Temperature −40 to −25 °C | ⚠ | extreme but real in some climates |
| Temperature +1 to +10 °C | ⚠ | wet snow sits *at* zero and instruments read either side, so the threshold is +1, not 0 |
| Temperature above +10 °C | ✖ | not snow: a dropped minus sign, °F, or a typo; +10 itself warns |
| Temperature with no height | ⚠ | see *rows with no reading, readings with no position* below |
| Readings that do not reach the ground or the surface | ⚠ | *"Temperature readings stop at 43 cm, above the ground (0 cm)"* |
| Profile end before Profile start | ⚠ | *"Profile end (0830) is before Profile start (0900). Check the times."* Not ✖: a pit worked across midnight is real, if rare |
| Profile start before Pit open (§1) | ⚠ | the profile is measured in the open pit |

A warm reading carries its sign (`+3 °C`), since a missing minus is the usual
reason it is warm. The height limits say which end is wrong:

> ✖ Blocks archive: Temperature height 150 cm is more than 10 cm above the 100 cm snow surface
>
> ✖ Blocks archive: Temperature height -25 cm is more than 10 cm below the ground

**Soil temperature.** Occasionally a crew takes one reading below the
snow-ground interface, recorded as a negative height down to −10 cm.
Temperature is the only table where that is allowed — every other table
measures snow. The height column's tooltip says so.

## §5 Density

| | severity | rule |
|---|---|---|
| Top ≤ bottom | ✖ | *"Density interval 50–60 cm needs a top greater than the bottom"* |
| Top more than 10 cm above total depth | ✖ | *"… starts more than 10 cm above the 100 cm snow surface"* |
| Top up to 10 cm above total depth | ⚠ | *"… starts above the 100 cm snow surface; SWE counts it from 100 cm down"*. The surface along the pit wall is rarely flat, as in §4; bulk density and SWE describe the pit from its total depth down, see `DENSITY.md` |
| Negative depth | ✖ | *"… goes below the ground (0 cm)"* |
| Reading outside 1–917 kg/m³ | ✖ | 917 is solid ice |
| Reading outside 50–700 kg/m³ | ⚠ | unusual for snow; ice layers reach 917 |
| Profiles A, B and Extra disagree by more than 25% of their mean | ⚠ | *"Density profiles disagree by more than 25% at 100–90 cm. Check the readings."* |
| Reading whose interval lacks a top or a bottom | ⚠ | see *rows with no reading* |
| Overlapping measured intervals | ⚠ | *"Density interval 90–70 cm overlaps the interval above it; interval precedence clips it"*; resolved by the selected Density resolution method, see `DENSITY.md` |

## §6 LWC

| | severity | rule |
|---|---|---|
| Top ≤ bottom | ✖ | |
| Top more than 10 cm above total depth, negative depth | ✖ | |
| Top up to 10 cm above total depth | ⚠ | as in §5 |
| Permittivity not above 1 or above 12 | ✖ | *"Permittivity 13 in profile A at 100–90 cm is outside snow's range: above 1 (air), up to 12 (slush)"* |
| Readings present, and no sensor chosen, and Digital LWC not marked Used in §9 | ⚠ | *"LWC readings recorded, but no sensor is given. Choose it above, or for another sensor mark Digital LWC in §9."* |
| Sensor chosen (SLF SnowPro-40, -30 or -17, or A2 Photonic WISe) | | §9's Digital LWC row is set to Yes and locked, with §6's serial; clearing the choice gives the row back its earlier answer. The server refuses a choice while Digital LWC is not Used, or any other value |
| Permittivity whose interval lacks a top or a bottom | ⚠ | see *rows with no reading* |

## §7 Stratigraphy

| | severity | rule |
|---|---|---|
| Top ≤ bottom | ✖ | |
| Top more than 10 cm above total depth, negative depth | ✖ | |
| Top up to 10 cm above total depth | ⚠ | as in §5 |
| Layer density outside 1–917 kg/m³ | ✖ | *"Layer density 1000 kg/m³ in ρA at 100–50 cm is outside …"* |
| Layer density outside 50–700 kg/m³ | ⚠ | unusual for snow; ice layers can reach 917 |
| Layer missing its top or bottom | ⚠ | see *rows with no reading* |
| Layer with no grain type, hand hardness or wetness | ⚠ | *"Layer 100–90 cm has no hand hardness."* |

**Grain type, hardness and wetness start blank.** A choice is recorded only
when someone makes it: a layer left without one is exported blank, never as a
guessed first option, and §7 names it. It does not block Archive, since a
layer may honestly lack a wetness call.

**Only the dropdowns' own values are accepted.** In the form you can only pick
from the lists, so this matters for anything else that sends data to the
server: a script, an older client, or a field-transfer bundle. The server
refuses a grain type, hand hardness, or wetness (and the §8 SSA grain type)
that the form does not offer. A blank value means "not recorded" and is
allowed. The server's lists are kept identical to the form's, and to the
profile figure's, by `tests/test_server_validation.py`.

## §8 SSA

| | severity | rule |
|---|---|---|
| Calibration time not a valid 24-hour `HHMM` | ✖ | |
| Calibration time between `0000` and `0659` | ⚠ | the 12-hour slip, as in §1 |
| Spectralon levels or calibration values, no SSA instrument selected | ✖ | the database never guesses which device was calibrated |
| Height more than 10 cm above total depth | ✖ | *"SSA height 150 cm is more than 10 cm above the 100 cm snow surface"* |
| Height up to 10 cm above total depth | ⚠ | *"SSA height 105 cm is above the 100 cm snow surface. Check the reading."* As in §4 |
| Height below the ground | ✖ | *"SSA height -5 cm is below the ground (0 cm)"*: SSA measures snow; only §4 takes soil readings |
| Values with no height | ⚠ | named by what the row holds: *"SSA 23.76 has no height"*, or its reflectance, signal, or *"a note"*; see *rows with no reading* |

Recording SSA measurements forces *SSA / NIR Box* to Yes in §9 and locks it —
§8's instrument list (IceCube, IRIS2, IRIS) is entirely NIR boxes, so the data
identifies the instrument unambiguously. For the same reason *No instruments
used* is unticked and locked while SSA measurements exist; a pit cannot say
both. The server refuses SSA measurements without that Yes.

## §9 Instruments & tasks

Not a validation so much as a completeness rule: the section counts as answered
when **each of its two groups** has either a Yes or an explicit *"No instruments
used"* / *"No tasks done"*. N is both the default and a valid answer, so silence
cannot be read as "nothing was used".

Rows are forced and locked where evidence exists — attached photographs force
*Pit pictures* / *Stratigraphy pictures*; SSA measurements force *SSA / NIR
Box*. Removing the evidence unlocks the row but does **not** reset it: a Yes
with nothing attached stays valid, because "photographed, files on a separate
camera" is a real answer.

Survey/documentation rows have no serial field; the server refuses a serial
number on one.

---

## Rows with no reading, readings with no position

A table row is a **measurement** when it has its position and something
recorded at it. The two ways a row falls short are treated differently:

**A position with no reading is quiet.** "Fill every N cm" and "Copy intervals
from Density" make these, and a crew that skips a height leaves one. While the
pit is being filled they raise nothing: no ⚠, no marked rows. They do not count
towards completion, and they are **left out** when the pit is archived or
downloaded. Archive and Download name them first and ask:

> These have no reading, so they will not be archived:
>
> Temperature: 20, 10, 0 cm
> Density: 30–20, 20–10 cm
>
> Archive without them?

After Archive the form drops them too, so it shows what was saved. The server
applies the same rule to any client (`drop_unmeasured_rows` in
`repository.py`), after validation, so a refusal still names what was sent.

**A reading with no position warns** (⚠, never ✖), because it cannot be placed
in the profile. One line per table, naming the rows as the table shows them,
with `?` for a missing depth; each row is marked in its left gutter:

> ⚠ Density intervals ?–?, 90–? cm need a top and a bottom
>
> ⚠ -3.5, -2.1 °C have no height

| section | position | recorded |
|---|---|---|
| §4 Temperature | height | temperature |
| §5 Density | top and bottom | any of A / B / Extra |
| §6 LWC | top and bottom | a permittivity |
| §7 Stratigraphy | top and bottom | any entry, a chosen grain type, hardness or wetness included |
| §8 SSA | height | signal, reflectance, SSA, or a note (a grain type alone does not count) |

Coverage ("Temperature readings stop at 40 cm, above the ground (0 cm)",
"Density intervals start at 80 cm, below the 100 cm snow surface") counts measurements
only: an empty height cannot make a profile reach the ground.

## Photographs

| | severity | rule |
|---|---|---|
| Unrecognised file type | ✖ | JPEG, PNG, WebP, HEIC, or PDF (pit sheet only) — checked by the file's own bytes, not its name |
| Over 10 MB | ✖ | applies to the real file: photographs upload at full resolution, so a high-end camera can exceed it where a shrunk copy never would |
| Same photograph twice on one layer/category | — | silently skipped and reported: *"1 already attached (skipped)"* |
| More than 20 on one layer, or 150 on the pit | ✖ | the pit ceiling is what the download can assemble, not rationing |

**HEIC is accepted and converted.** iPhones have shot HEIC by default since
iOS 11, so it is the format a field crew is most likely to produce. CryoPit
converts it to JPEG on upload at **full resolution** — every pixel is kept, only
the compression changes — so the archive stays in one format that anything can
open. The response says so: *"Converted from HEIC to JPEG (full resolution)."*

If the server is missing `pillow-heif`, the HEIC is stored exactly as it
arrived rather than refused. Losing a field photograph because a server lacks a
dependency would be the worse failure.

## Rows that are archived incomplete

A partly-filled row does **not** block an archive — it is exported using the
SnowEx no-data convention, `-9999`:

```
100,-8,-9999          temperature: height 100, reading -8, no second sensor
50,-9999,-9999        height 50 recorded, no temperature taken
```

For density this is not merely tolerated but useful: an interval with no reading
is exactly what the gap-filler is for, and the derived product labels it
honestly.

```
100.0,90.0,250.0,250.0,measured [A measured]
90.0,80.0,275.0,275.0,gap-filled (neighbor-mean)
80.0,70.0,300.0,300.0,measured [A measured]
```

So nothing is silently invented. The ⚠ warning exists to catch the case where
you *meant* to finish the row, not to stop you archiving a pit where a
measurement genuinely was not taken.

## What is NOT checked

Deliberately: weather beyond precipitation rate, ground beyond condition, grain
size, comments, SSA calibration. These are optional and never block a pit the
form produced; the server only refuses values the form cannot send (see above).

**100% complete does not mean Archive will succeed.** The completion bar counts
required *items*; Archive additionally refuses on any ✖ above. A pit can show
100% while §5 holds a blocking error — which is why the `✖` glyph appears on the
section header and in the required items, where the bar alone would not show it.
