# Changelog

Notable changes to CryoPit.

## 1.0.0 (2026-12-20)

The first release. New since the test build of August 2026:

- **Install with a double-click** on macOS or Windows (one command on
  Linux), then **Start CryoPit** and **Back up CryoPit** from the CryoPit
  folder.
- **§1 takes the date as YYYYMMDD** and reads it back, and **says where the
  coordinates are** in words, so a swapped pair, a missing minus or a GPS's
  zone letter shows before Archive.
- **Delete a pit.** It waits 30 days in Recently Deleted, where it can be
  restored.
- **Use it from a phone or tablet** on the same Wi-Fi: CryoPit's window
  shows the address to open, and two devices editing one pit are told
  before one replaces the other.
- **A grain-type picker** with every ICSSG grain shape, a live temperature
  profile in §4, and liquid water content worked out in §6 and in the LWC
  file.
- **The server checks every value the form checks**, in the same words.
- **A calmer form**: fields start blank, Home is the list of pits, and each
  section says only what is wrong.
- **Shorter docs**, including a how-to for combining field laptops
  ([docs/MERGING.md](docs/MERGING.md)).

The details follow.

### Fixed

- **§3's interval board is checked.** A sample's depth and SWE must be above
  0 and its density 1–917 kg/m³, as in §5, whether typed or worked out from
  the other two; §3 shows ✖ beside the samples and the server refuses the
  same values in the same words. A density of 5000 kg/m³ used to be saved
  and exported without a word. Found by the release stress test. On a
  phone the board now fits its card: its Density column was cut off.

- **One pit's photographs in another pit's form.** Opening an archived pit
  straight after another one locked its §9 Pit pictures or Stratigraphy
  pictures to Y on the last pit's photographs (stored or still queued in
  the browser), which Archive Changes then saved; on a slow link §11 could
  also show the last pit's photographs. A pit's form now holds only its own,
  locks §9 as soon as its photograph list arrives (that waited for the next
  change), and fills in with one request for the list instead of one per
  §9 row. Found by the release stress test.

- **Enter in §8's SSA table** moves down a row, as it does in the
  temperature, density, LWC and stratigraphy tables. It did nothing there.

- **A GPS's UTM zone was dropped without a word.** A GPS shows the zone with
  its latitude band (`11T` in Idaho), and the form took only N or S, so the
  pit was archived with no zone and nothing converted to latitude and
  longitude. A band is now taken as the hemisphere it lies in (C to M
  south, P to X north), and the field's hint says so: *band T: north of
  the equator*. `S` is both a band and "south", and stays south, the
  field's own meaning; §1's place readout shows when the band was meant.

- **Two devices editing one pit overwrote each other unseen.** With a pit
  open on a laptop and a phone, the second Archive Changes replaced the
  first without a word. The form now names the revision it opened; if
  the pit was archived elsewhere since, with other content, it says so
  ("NARNIA-03 was archived from another window or device at 10:42, after
  this form opened it") and asks before replacing that version. Cancel
  keeps the edits in the form. A retry of its own save goes through.

- **Any web page could use CryoPit through the browser.** CryoPit
  answered under any host name, so a page that gave a name of its own
  this computer's address (DNS rebinding) could list every pit, get a
  token and archive, as same-origin. CryoPit now answers only to
  localhost, IP addresses and the names in the new
  `CRYOPIT_ALLOWED_HOSTS`; anything else gets 400. A shared server opened
  by name needs that name there.

- **LWC beyond what the sensor measures.** The form takes permittivities
  up to 12, but from about 10 the SnowPro-17's formula gave more than
  100 % water and did not settle (425 % at 12 and 550 kg/m³), in §6 and in
  the LWC file. Each SnowPro measures 0–20 % by volume (its manual, p. 4),
  so beyond 20 % §6 shows "> 20 %" in amber and the file -9999, under a
  new `# LWC-vol Range` line. The reading is kept. The WISe is held to
  the same 20 % until a source gives its range.

- **Two Pit IDs with one folder name locked a pit.** A folder name keeps
  only letters, digits, - and _, and macOS and Windows disks ignore
  capitals, so "Pit 1" and "Pit_1", or "Ridge" and "RIDGE", on the same
  date got one folder. The second pit was saved but never published, and
  renaming an archived pit into such a clash left it unopenable: Recover
  failed and renaming it back did not help. Archive now refuses the Pit
  ID before anything is saved and names the pit that has the folder. A pit
  can still change only the capitals of its own ID.

- **On a phone, §5's Avg shows the whole number.** The column was as narrow
  as its heading, so 185 showed as 18.

- **On a phone, a table's buttons stay put when the table scrolls
  sideways.** Below 900 px most measurement tables are wider than the
  screen and scroll; + Add, Copy, Fill every and Sort scrolled off with
  them, leaving a blank strip. Now only the table scrolls.

- **After an update, a running CryoPit served a broken page.** The page is
  rebuilt from the files on disk at each load, but the code stays the code
  CryoPit started with, so new page files could need code it did not have:
  a placeholder the old code did not fill stopped the page's script, and
  Home showed the form's buttons. Now, once CryoPit's code changes on disk,
  it keeps serving the page it built with the code it runs, with one line at
  the bottom, "CryoPit was updated. Restart it to use the new version.", and
  says so once in its log. A change to the page alone still shows at the
  next load.

- **Text fields had no length limit.** In the stress run a 30,000-character
  location took 11 s to draw into the figure, and 300,000 characters about
  100 s, while every other archive and photo upload waited for the storage
  lock; a Pit ID of a few hundred characters left its pit pending with "File
  name too long". The form's fields now stop typing at their limit and the
  server refuses anything longer, naming the field: 24 characters for the Pit
  ID and the campaign, which begin every file and folder name (at 24 Excel
  still opens every CSV, within its 218 characters, and every path fits
  Windows' 260), 5,000 for a
  comment box, 200 for any other field. The limits are defined once, in
  `cryopit/text_limits.py`, and written into the page. The Pit ID is not an
  input, so §1 shows a ✖ when it is too long, and an automatic Pit ID keeps
  the date and as much of the site as fits. A `CRYOPIT_CAMPAIGN` longer than
  24 characters stops startup.
- **The server saved, or failed on, values the form cannot send.** The
  stress run's fuzzing found them: an integer past 2^63 failed with "The pit
  could not be saved"; half of an emoji (a lone surrogate) failed the archive
  with a raw codec message and the download with a 500; a numeric `site_id`
  was a 500; NUL and escape characters went into the CSVs; and ground
  choices, vegetation, units, the UTM hemisphere, the SSA instrument and
  interval-board sample letters outside the form's lists were saved and
  exported but not shown when the pit was opened again. Each is now refused
  with a message naming the field: a number beyond ±1,000,000,000, text that
  is not valid Unicode, a control character, a line break outside the comment
  boxes, or a fixed choice the form does not offer (a test checks every list
  against the templates). The server also refuses a serial number on a
  survey/documentation row, which has no serial field, and SSA measurements
  while §9's *SSA / NIR Box* is not marked used, which the form sets and
  locks. The form leaves control characters out of pasted text, so it never
  meets these refusals.
- **The profile preview could show "Too many requests; retry shortly." in
  place of the figure.** While the figure is on screen it redraws after each
  pause in typing, and those redraws counted against the download limit, 12 a
  minute: a minute of typing with the figure in view had 18 of 31 redraws
  refused. Previews now have their own limit,
  `CRYOPIT_RATE_LIMIT_PREVIEWS_PER_MINUTE` (60), and when it is reached the
  figure stays on screen and redraws once the server's `Retry-After` has
  passed. Downloads keep `CRYOPIT_RATE_LIMIT_EXPORTS_PER_MINUTE` (12). Photo
  uploads and the preview share one Retry-After reader, now in `00_core.js`.
- **Every server error was logged twice,** in two formats: once by Flask's
  handler on the app's logger and once by the root handler that Waitress's
  `serve()` sets up with `logging.basicConfig()`. `python -m cryopit` now
  sets up the one root handler itself and drops Flask's, so each line is
  written once, as `[time] LEVEL in logger: message`, Waitress's included.
- **"archiving…" stayed on screen beside the outcome.** The result of an
  archive was meant to replace the "archiving…" toast, but that toast was
  posted without the id the result uses, so for up to six seconds both showed:
  "archiving…" above "Pit archived", or above an error. Every outcome now
  replaces it: archived, refused, Pit ID already exists, interrupted, or no
  response.
- **Two profile figures drawn at once could fail** with an HTTP 500 on
  Archive, Download or the profile preview. Matplotlib is not thread-safe, and
  CryoPit drew up to two figures at a time: on a cold cache, two threads
  drawing the density axis label made its mathtext parser raise a
  ParseException in one of them (in 21 of 30 fresh processes with four
  renders at once). A process now draws one figure at a time, and a second
  request waits its turn, about half a second for a preview.
- **With interval precedence, one profile's intervals cut another's.** Each
  profile (A, B, Extra) is meant to be resolved from its own readings, but
  its intervals were clipped where another profile's interval started higher.
  An Extra cut at 55–45 cm over A and B readings at 60–50 and 50–40 cm took
  50–45 cm from A and B: A's reading of 260 there was replaced by a
  neighbour mean of 252, and A's coverage dropped from 98.0% to 93.1% on a
  102 cm pit. The per-profile columns, bulk densities, SWEs and coverages in
  the CSVs are now each profile's own. The pit's resolved column, its bulk
  density and SWE, the profile figure and the rail did not change: the
  method still gives an overlap to the interval that starts higher.
- **Six grain types drew the wrong symbol.** `PPsd`, `PPgp` and `PPrm` drew
  the + of precipitation particles; `MM` drew the rounded-polycrystal cluster
  of melt forms instead of its two circles; `MF` drew clustered rounded grains
  (`MFcl`) instead of its one circle; `DHla` drew the hollow-cup symbol. Each
  now draws the classification's own.
- **The stratigraphy table did not fit a laptop's card.** At 1280 px it was
  803 px wide in a 784 px card, and the card cut off what did not fit: only
  half of each delete button showed, and a top of 168 read "16", its last
  digit under the number spinner. The spinners are gone from the measurement
  tables (numbers are typed), the columns are sized to their values, and a
  table wider than its card now scrolls sideways.

- **SSA heights were never checked.** A reading at 500 cm in a 100 cm pit, or
  below the ground, archived without a word. SSA heights now follow the band
  the other tables use (below), and a height below the ground blocks: SSA
  measures snow, and only temperature takes soil readings.

- **A layer with no hardness drew as F in the profile**, the softest class:
  a value nobody gave. It is a grey dashed outline, named in the key as
  "Hardness not recorded".
- **On SQLite 3.51.0 and 3.51.1 the server could freeze**, every request
  hanging: a deadlock in SQLite's Unix file layer, fixed in 3.51.2. CryoPit
  now refuses to start on those versions (not on Windows, which never had the
  bug) and says how to update. Homebrew's Python uses Homebrew's `sqlite`, so
  `brew upgrade sqlite` is the fix there.

- **A reopened layer with no hardness showed F, and Archive Changes saved
  it.** Stratigraphy and SSA dropdowns started on their first option (PP, F,
  D), so an untouched layer read as recorded, and a missing value came back
  as that first option.

- **The §10 profile cut readings off.** A reading below the ground (a soil
  temperature) got 2 cm of margin, so the frame cut its dot in half; and the
  temperature axis stopped at +0.5 °C, so a reading from there to +10 °C,
  which the form accepts with a warning, was drawn off the edge. The figure
  now holds every reading, with 0 °C always in view.
- **The sidebar kept naming the section last clicked**, however far the form
  had scrolled since. It now marks the section at the top of the form.
- **A phone's top bar had no room for the pit's name**, and the §7 comments
  column was cut to a word or two.

- **"Edit existing pit" opened a blank New pit form.** It switched to the
  form, headed "New pit", and put the cursor in a small search box at the foot
  of its sidebar. Pits are now found on Home, where the search is (see
  Changed).
- **The form's "● editing · Pit ID" status showed on Home** once a pit had
  been opened or archived: updating it dropped the class that hides it there.
- **"Start new" on Home took two clicks when the form held unsaved work.** It
  asked, cleared the form, and reloaded onto Home, so you pressed Start new
  again. It now opens the new form. "New pit" in the top bar does the same,
  and on a form with nothing to lose it no longer asks at all. The question
  now says that what you entered will be cleared. A form holding only a site,
  density or weather readings also counts as work now: it counted as empty
  (only Pit ID, Recorded by, temperature and stratigraphy did), so Start new
  opened it unchanged, Home offered no Continue, and loading a saved pit
  replaced it without asking.
- **A profile could end before it started.** §4 now warns when Profile end is
  before Profile start, or Profile start is before Pit open (§1). A warning,
  not a block: a pit worked across midnight is real, if rare.

- **Any temperature above freezing archived, even 1000 °C.** Only the cold
  side had a limit (−40 °C). Above +10 °C now blocks Archive, in the form and
  on the server: it is not snow, but a dropped minus sign, °F, or a typo.
  +1 to +10 °C still warns.
- **A temperature cell went amber with nothing to say why.** The cell turned
  amber above 0 °C, but the message waited for +1 °C, so 0.05 or 0.5 °C in wet
  snow was flagged without a reason. The cells, the §4 box, Archive and the
  server now read one set of bands, so a cell is coloured exactly when a line
  explains it.

- **The live profile's density read "P BULK".** Its labels are upper-cased,
  and a capital ρ is drawn exactly like P. The rail now says **Density**, and
  its coverage line says **measured density** or **gap-filled density** in
  words. The per-layer density headings in Stratigraphy keep ρ lower-case.
- **Drafts could be lost on reload.** A draft was restored only if it held a
  Pit ID, Recorded by, temperature rows, or stratigraphy rows. A draft holding
  only density, LWC, SSA, weather, ground, instrument, or comment data was
  skipped, and the startup autosave then overwrote it with the empty form. A
  draft is now restored when any field differs from a blank form
  (`static/js/60_api.js`).
- **21 fields did not autosave on their own**, including every comment box,
  slope, elevation, GPS, campaign, and the SSA calibration fields. Text typed
  there after the last other edit was lost on a refresh or crash. Every edit
  in the form now autosaves through one delegated listener
  (`initFormAutosave()`).
- **The server did not enforce the form's rules.** Numbers sent as text
  skipped every range check, so a 5000 kg/m³ density and a 400 cm interval in
  a 100 cm pit could be archived. `/api/archive` and `/api/download` now check
  field types and apply every blocking rule the form applies, including the
  required Location, Site, Recorded by, Field observers, and Date, a real
  `YYYY-MM-DD` date, `HHMM` times, and layer densities A/B
  (`repository.py`).
- **Malformed requests crashed with HTTP 500.** Archive, Download, and the
  profile preview now answer malformed input with a 400 that names the field.
  The profile preview checks types only, so unfinished pits still preview.

- **Backup and transfer dry run could fail to open the database** with
  "unable to open database file" on SQLite builds (Apple's among them) that
  cannot open a WAL database read-only when its `-wal` file is absent, as
  after a restore. Both now fall back to a read-only (`query_only`)
  connection (`db.open_readonly()`). The backup test now covers both sidecar
  states on every platform instead of assuming one, and passes on macOS.

- **A temperature below −40 °C said "Blocks archive" but did not block.**
  The form and the server now both refuse it; −40 itself still only warns.
- **"No instruments used" plus SSA measurements could not be archived.**
  Recording SSA data forces *SSA / NIR Box* to Yes, so the form archived a
  pit the server then refused with "conflicts with 'No instruments used'".
  The checkbox is now unticked and locked while SSA data exists, as *No tasks
  done* already was for photographs.
- **Whitespace-only Recorded by / Field observers passed the form** and was
  refused by the server only after Archive was pressed.
- **Six blockers were invisible until Archive**: permittivity outside (1, 12]
  (§6), layer density outside 1–917 (§7), an invalid Pit open, Profile
  start/end, or Calibration time, and calibration data with no SSA
  instrument (§8). Each now shows ✖ in its own section as you type.
- **§7 layer-density blockers named the wrong layer**: they counted input
  cells, two per layer, so layer 2's ρA was reported as "Layer 3". The
  message now names the row and the cell (`Layer 2 density ρA`), on the
  server too.
- **§8 "height with no SSA value"** was documented as a warning but never
  implemented.

- **Soil temperatures below −3 cm were cut off the profile figure.** The
  height axis started at a fixed −3 cm although readings down to −10 cm are
  valid. It now stretches to fit every temperature reading.

- **A tab left open across a server restart, or for more than 12–24 hours,
  could not archive or upload photos** ("Missing or invalid CryoPit CSRF
  token") until reloaded: the page kept the token it loaded with. It now
  renews it from `GET /api/csrf-token` when it is over 10 minutes old, and
  if a write is still refused as expired (the server restarted) it renews
  and resends once. Queued photos no longer fail for this reason.
- **Restarting CryoPit right after stopping it was refused** with "Port … is
  already in use — is another CryoPit instance running?" for up to a minute:
  the startup port check tripped over the port's TIME_WAIT entries (macOS and
  Linux). A real second instance is still refused.

- **Pits entered later got the wrong water year.** Without
  `CRYOPIT_CAMPAIGN`, the campaign defaulted to today's water year as of the
  server's last restart: February 2026 sheets typed up in December 2026 were
  archived as `WY2027`, and a server started in September kept `WY2026` into
  November. The campaign now follows the pit's own date, live in the form and
  on the server (`config.campaign_for()`), in the folder name, CSV header and
  Saved Pits alike. A typed campaign is never overwritten; with
  `CRYOPIT_CAMPAIGN` set, every pit gets that fixed name. Field-transfer
  import, which fell back to the literal word `campaign`, uses the same rule.

- **A template placeholder could reach production.** CryoPit started with
  `CHANGE_ME` values in place, showing them as the research group and
  institution. The secret-key placeholder,
  `CHANGE_ME_TO_AT_LEAST_32_RANDOM_CHARACTERS`, passed the length rule, so a
  server could have run with a publicly known secret and forgeable CSRF
  tokens. Startup now refuses any `CRYOPIT_*` value beginning with
  `CHANGE_ME` and names each one.

- **Depth-grid averaging dropped or stretched thin samples.** Each 1 cm cell
  took the samples covering its centre point, so a sample that missed every
  centre (for example 70.6-70.9 cm) was ignored, and a pit made only of such
  samples got no bulk density or SWE. A thin sample that did hit a centre was
  stretched to a full 1 cm: a 0.6 cm ice lens at 900 kg/m3 counted as 1 cm.
  Fractional boundaries were rounded (10.3-12.9 became 10-13). The grid now
  also places an edge at every sample boundary and gap midpoint, so samples
  count at their true thickness and boundaries are kept. Pits with
  whole-centimetre samples and no interior gap give exactly the same result.
- **Depth-grid averaging split odd-length gaps unevenly.** The middle cell of a
  5 cm gap was a tie that went to the sample below (2 cm / 3 cm). Gaps now split
  exactly halfway. This changes the result of whole-centimetre pits with an
  odd-length gap, by a few kg/m3 at most.
- **Doubled edge label.** A single interval stretched to both HS and 0 was
  labelled "measured (extended to HS) (extended to 0)" under interval averaging
  and only "measured (extended to HS)" under interval precedence. Both now say
  "measured (extended to HS and 0)".

- **A draft that could not be saved failed silently.** When the browser's
  storage was full or blocked, autosave stopped without a word, so a crew could
  trust a refresh that would lose their entries. An error message now says so
  once, and another says when saving works again.
- **An invalid `CRYOPIT_SQLITE_JOURNAL` was silently replaced with WAL.** A
  typo such as `DELET` on network storage ran the one mode the docs warn
  against there. Startup now refuses an invalid value and lists the valid ones.

- **Saved Pits search ignored case only for A-Z.** SQLite folds plain letters
  only, so "émilie" did not find "Émilie" and "cañón" did not find "CAÑÓN".
  Search now folds case in every alphabet, and an accent typed as a separate
  mark matches the same letter typed as one character.
- **Density messages from the server used plain-text units** (`kg/m3`,
  `1-917`) while the form showed `kg/m³` and `1–917`. Both now match.

- **The Windows install could fail on a current Python.** The README said
  "Python 3.11+" and used `py -m venv`, which picks the newest Python installed.
  The pinned packages have no ready-made Windows builds for Python 3.15, and
  Windows cannot build them, so the install stopped at MarkupSafe. The docs now
  state 3.11 to 3.14, the Windows steps name the version (`py -3.12`), and the
  lock pins `colorama`, which `click` needs on Windows. The README also gives
  the PowerShell form of the data-path example and warns against running from
  a OneDrive-synced folder.

- **Unselecting a pill worked two different ways.** Pick-several pills (all of
  §2, ground condition, vegetation) unselected by tapping them again, while
  the five pick-one groups in §3 ignored a second tap and showed a separate
  Clear selection button. The pills look identical, so crews could not tell
  which rule applied. Every pill now unselects by tapping it again; the Clear
  selection buttons are gone, and each §3 group says **Choose one.** or
  **Select all that apply.**

- **Rerunning the installer after a failed first try could not recover.**
  On Debian/Ubuntu without `python3-venv`, the installer correctly stopped and
  named the package, but it left a half-made `.venv` behind. After installing
  the package, the rerun reused it and stopped with "could not update pip;
  check the internet connection". An environment without pip is now rebuilt
  (all three installers; Windows hits this when pip was left out of Python).
- **Every start rewrote the database.** The instrument seed (`INSERT OR
  IGNORE`) advanced the row counter by 17 on each start, and an upgrade step
  dropped and rebuilt two attachment indexes each time. No data changed, but
  the file did, so Back up could not tell an untouched dataset from a changed
  one. Starting CryoPit now leaves an up-to-date database byte-for-byte
  unchanged; older index definitions are still upgraded.
- **Start CryoPit could open the wrong address.** The Start files worked the
  port out for themselves: the Windows one always used 8502, and none read
  `.env`. With `CRYOPIT_PORT` set in `.env`, CryoPit served one port while Start
  waited for and opened another, which could be a different CryoPit. Start now
  runs `python -m cryopit --open`: CryoPit opens its own address once it
  answers, or only opens it when it is already running.
- **A `.env` outside the CryoPit folder could configure CryoPit.** With none
  in the CryoPit folder, python-dotenv searched upward, so a `~/.env` written
  for something else was read. Where it searched from also depended on how
  Python was started. Only the CryoPit folder's `.env` is read now.
- **`.env.example` shipped a usable SSO secret.** Its 42-character sample
  sentence passed the length check, and uncommenting the whole file switched
  SSO on (the second of two `CRYOPIT_TRUST_PROXY_AUTH` lines won), so CryoPit
  ran with a published secret. The sample is now a `CHANGE_ME` value that
  CryoPit refuses, and the setting is listed once.
- **Pits with stratigraphy photos could not be field-transferred.** Bundle
  verification checked each photo's category against the per-pit caps, which
  have no stratigraphy entry (it is capped per layer), so creating a bundle
  for any pit with a layer photo stopped with "invalid attachment metadata".
- **Raising `CRYOPIT_ATTACHMENT_MAX_MB` could block Archive.** The upload
  route and the form honoured the setting, but the archive's photo manifest
  kept a hardcoded 10 MB cap, so a larger photo was accepted into the queue
  and then refused the whole pit. The attachment limits are now defined once
  (`attachment_limits.py`) instead of separately in `web.py` and
  `repository.py`.
- **A high-severity advisory in the test tools.** `ws`, which jsdom uses in
  the DOM tests, moved from 8.21.1 to 8.23.3 (GHSA-37g9-w4hg-h9qr, memory
  exhaustion). It was never part of CryoPit itself; `npm audit --prefix
  tests` now reports nothing.

### Added

- **One download per kind of computer.** `python3 tools/build_release.py`
  builds CryoPit-<version>-macOS.zip, -Windows.zip and -Linux.zip from the
  release tag, each with only its own installer, checks each against the
  tag, and writes their SHA-256 sums.

- **Delete a pit, and Recently Deleted.** An archived pit's form ends with
  **Delete Pit**, which asks first. The pit leaves the list and the archive
  at once and waits whole, revisions and photos included, in **Recently
  Deleted** on Home for 30 days, where **Restore** puts it back as it was
  and **Delete** removes it for good; after 30 days it is removed. Its rows
  wait in a new `deleted_pits` table and its folder in `exports/.deleted/`,
  so nothing else meets it; a crash between the two is finished at the next
  start. Restore refuses, saying why, if the Pit ID or folder was taken
  since. Deleting is editing: off with `CRYOPIT_ENABLE_EDIT`, as a shared
  server without sign-in should be, and owner-scoped with it. A field
  transfer does not import a pit that is in Recently Deleted. Asked for by
  an early tester.

- **§1 says where the coordinates are.** Under them, in words: *Colorado,
  United States · 39.0300° N, 108.0600° W*. A minus sign left off,
  latitude and longitude swapped, easting and northing swapped, or a GPS's
  `12S` (its latitude band, read as south) puts the pit thousands of km
  away: the place turns amber, §1's box warns, and the change that would
  put it right is offered as a button (**Use 12N**). A pit more than 50 km
  from its Location, or at sea, is warned of; it still archives. The
  outlines are Natural Earth's (public domain), about 200 KB, served by
  CryoPit itself, so it works with no internet. Asked for by an early
  tester.
- **§1's date is typed YYYYMMDD.** It was the browser's own date picker,
  which shows dates as the computer's region has them (02/10/2026 on a US
  laptop). Now it is a plain field that takes `20260210`, as the file names
  have it, with the number keypad on a phone, and reads the date back under
  it: *Tue 10 Feb 2026*. Eight digits that are no date (`20260230`) read
  *not a date* and block Archive. A pasted `2026-02-10` is taken too. The
  database and the CSVs keep `YYYY-MM-DD`. Asked for by an early tester.

- **CI installs and runs CryoPit on Windows and macOS.** It ran only on
  Linux, so the macOS installer had never run in CI and the Windows one
  had only been read. Each now installs as a user would, then runs the
  smoke, archive and backup suites and a short stress test with the
  CryoPit it installed. The Windows installer, like the others, runs
  unattended with `CRYOPIT_NO_PAUSE=1`.

- **The LWC file gives the liquid water content beside each permittivity**,
  in SnowEx's own columns, `LWC-vol A (%)` and `LWC-vol B (%)`. It is worked
  out from the permittivity and the row's Avg Density with the formula of
  the sensor §6 names, since each has its own calibration: for the SLF
  SnowPro-40 and -30, Denoth's 1989 relation as the SnowPro manual (3.01)
  gives it; for the SnowPro-17, the manual's own fit; for the A2 Photonic
  WISe, the formula the SnowEx user guides use, solved as SnowEx solves it
  (a test reproduces SnowEx23's published values to two decimals). The
  cutter's density includes the water, so the water found is taken back out
  of it and the value worked out again, as SnowEx does and the SnowPro
  manual suggests. With no sensor named, and where a row has no density at
  its height, the values are -9999. Below zero is written as 0.0, as SnowEx
  writes it, and a header line names the formula. docs/LWC.md gives each
  formula and its source. §6 shows each value beside its reading as it is
  typed, the same digits the file will hold.

- **A stress test, run by hand: `python3 tests/stress.py`.** It archives
  hundreds of random pits of seven kinds and checks each one's seven CSVs,
  figures and reopened form against what was sent, pages and searches Home,
  then sends hundreds of requests no form would send and expects each to be
  refused with a message, never a server error. It starts its own CryoPit
  with a new data folder in the system's temporary folder and takes about
  four minutes, so it is not part of `run_all.sh`. Its first runs found the
  problems fixed above.

- **Startup shows the address a phone can open.** With `CRYOPIT_HOST=0.0.0.0`
  the summary said `serving : http://0.0.0.0:8502`, which opens nowhere. It
  now gives `http://localhost:8502` for this computer and the computer's
  network address, such as `http://192.168.1.23:8502`, for phones and other
  computers on the same network, or says that none was found. In a container
  it points to the host's address and published port instead, since the
  container's own address is not the one phones reach. The README says how to
  use CryoPit from a phone.

- **§4 draws the temperature profile as it is typed**, beside the table
  (above it on a phone): 0 °C dashed, the surface and the ground marked, a
  reading outside its usual range amber and one that blocks Archive red. The
  row being typed in is ringed; clicking a point moves to its row.

- **One-click install.** `install/macOS/Install CryoPit.command` (double-click),
  `install/Windows/Install CryoPit.bat` (double-click) and
  `install/Linux/install.sh` find Python 3.11 to 3.14 (3.12 first), install the
  pinned packages, and put **Start CryoPit** and **Back up CryoPit** in the
  CryoPit folder. Safe to re-run; data is never touched. `install/` holds only
  the three OS folders, each holding only its installer, so the file a user
  clicks after installing cannot be a template (one beside the installer
  opened in Pages). Start and Back up are written from `cryopit/launchers/` as
  new files, so they do not inherit the download's warning mark. Tested end
  to end on macOS and in a clean Linux container
  (`tests/linux_installer_docker.sh`); the Windows installer is not yet tested
  on Windows. The README leads with it; the manual steps remain below.

- The Home page credits CryoPit's designers at its foot: "Designed by the
  CryoGARS group at Boise State University", linking to cryogars.com. It is
  fixed text, so it stays when another group runs CryoPit under its own name.

- **Every ICSSG grain shape** (Fierz et al., 2009): the nine classes and
  their 37 subclasses, 46 codes, in the stratigraphy and SSA dropdowns grouped
  by class, and on the server. Sixteen subclasses are new: `PPco` columns,
  `PPnd` needles, `PPpl` plates, `PPir` irregular crystals, `PPhl` hail, `PPip`
  ice pellets, `MMrp` round polycrystalline particles, `MMci` crushed ice,
  `DFdc` partly decomposed particles, `DFbk` wind-broken particles, `RGsr`
  small rounded particles, `DHch` chains of depth hoar, `SHsu` surface hoar
  crystals, `SHcv` cavity or crevasse hoar, `MFpc` rounded polycrystals and
  `IFic` ice column. The figure draws each with its symbol.
- **A grain-type picker.** Clicking a grain-type dropdown, or pressing Space,
  Enter or an arrow key on it, lists every class and subclass with its symbol
  and name, and a search field: "hoar" finds every hoar, "fcx" finds FCxr. The
  dropdown itself still shows the code, and typing a code on it still picks
  it. Touch screens keep the system menu, which lists the codes under their
  class names.
- **Site-measurement limits** in §1, in the form and on the server with the
  same wording: total depth above 1200 cm or negative, slope outside 0–90°,
  latitude/longitude outside their ranges, and elevation outside −430 to
  8850 m block Archive. Total depth above 500 cm warns.
- **Dropdown values are checked on the server.** Grain type, hand hardness,
  and wetness must be values the form offers (blank is allowed).
- Tests: `test_validation_audit.mjs` (every warning and blocker, end to end),
  `test_draft_restore_ui.mjs`, `test_site_limits_ui.mjs`,
  `test_server_validation.py`, `test_grains.py`, `test_grain_picker.mjs`, and
  new checks in `test_plot.py`.
- **`CRYOPIT_PYTHON` names the Python the installer builds CryoPit from**,
  such as one from pyenv or Conda, in `.env` or the environment. Unset, the
  installer searches as before. Set, it is used as given: a Python that
  cannot run or is not 3.11 to 3.14 stops the install instead of a search
  picking another. Changing it and installing again rebuilds `.venv`.
- This changelog.

### Changed

- **The docs are shorter and plainer, and say each thing once.**
  - MERGING.md is a short how-to: export on each laptop, a dry run, then
    import on the central computer, what each result means, and what to do
    about each usual conflict; how it works comes last, in a paragraph.
  - DEPLOYMENT.md no longer covers hosting on PythonAnywhere, and is about
    half as long. It now says plainly to run one CryoPit per data folder: a
    second one starting clears the first one's uploads in progress. A
    shared server without sign-in is told to set
    `CRYOPIT_ENABLE_EDIT=false`; "leave it off" read as if off were the
    default, which it is not.
  - SECURITY.md and FUTURE_WORK.md are in plain words. Future work begins
    with a phone app that finds the field laptop and opens CryoPit on it.
  - UPGRADE_ROLLBACK.md covers upgrading a laptop, which it did not, as
    well as a server.
  - The README says what CryoPit does in one paragraph and lists the docs
    once, in one table (they were listed three times).
  - PHOTOGRAPHS.md is a third of its length. It listed three HEIC brands
    where CryoPit accepts the whole HEIF family.

- **The form's top bar no longer has a New pit button.** A new pit read "New
  pit" twice in the bar, as its name and as the button beside it. A pit is
  started from Home's **New pit**, one tap away through **CryoPit**, or from
  the note that follows Archive; phones already worked this way.

- **The CSVs say each thing once.** The six measurement files hold what was
  recorded, and everything derived from the density profile is in
  `density_gap_filled` alone, as SnowEx keeps its gap-filled density apart:
  - The density resolution method, bulk density, SWE and coverage were also
    in the density file and siteDetails, coverage spelled three ways
    (`93.1 / 93.1 / 4.9`, `93.1,93.1,4.9`). The gap-filled file now has the
    pit's bulk density and SWE, and one coverage, bulk density and SWE line
    for each profile measured. Extra no longer reads `0.0` when it was never
    measured, and a pit without densities no longer gets a broken
    `# Measured coverage  (%)` line.
  - `# Derivation,see docs/DENSITY.md` pointed at a file that whoever
    receives the CSV does not have. It is `# Derived By,CryoPit <version>`.
  - Source says "measured" once and names the profiles in one order:
    `measured (extended to HS) [A+B measured]` is `A+B measured, extended to
    HS`, and an interval both clipped and extended says both
    (`A+B measured, clipped, extended to 0`), where it said only "clipped".
    The gap-filled profile columns have the density file's names.
  - The temperature profile's start and end times are header lines
    (`# Temperature Start Time`, `# Temperature End Time`), not a column that
    was -9999 on every row but the first and last.
  - Lists are joined with `; ` everywhere: Spectralon levels and calibration
    values were `"5,25,50,99"` in quotes, vegetation `grass,shrub`, and the
    form saved density cutters as `100, 250 cc`, now `100 cc; 250 cc`.
  - Heights in the gap-filled file are written as typed, `102` not `102.0`,
    and every header key is in title case (`# Soil Temperature`).

  -9999 for anything not recorded, and all seven files even when one holds no
  measurement, stay: both are SnowEx conventions.
- **The stratigraphy CSV has each layer's density readings**, ρA and ρB, as
  `Density A` and `Density B`, beside their mean (`Avg Density`, was
  `Density`). It had only the mean, which hides the readings and how far
  apart they were, as the density file never did.
- **Grain symbols are CryoPit's own vector drawings** of the classification's
  figures (`cryopit/grains.py`), one per code. The profile figure and the
  grain picker draw the same paths, so the symbols stay sharp in the PDF at any
  zoom; they were bitmaps, 43 of them embedded in a 22-layer pit's PDF. Every
  symbol fits the same 16 pt square, so the lane no longer grows for one tall
  symbol.

- **Stratigraphy, density, LWC and SSA allow up to 10 cm above the total
  depth, as temperature does.** The surface along a pit wall is rarely flat, so
  a top (or an SSA height) up to 10 cm above the total depth warns; beyond, it
  blocks Archive, as before. Bulk density, SWE and coverage count from the
  total depth down: the part above is cut off, by both density methods and in
  the live rail, and the §5 warning says so. The figure draws layers where they
  were recorded.

- **Empty fields are empty.** Elevation, LWC serial no., SSA calibration notes
  and Permittivity B showed a "—" placeholder, which read like an entry. Pit ID
  started as a literal "—" that the form and the server had to treat as blank;
  it now starts empty, and the hint under it says it fills from site and date.
  The density table's read-only average keeps its "—": there it means nothing
  to calculate yet.

- **The README no longer reads as if python.org's Python were required.** Any
  Python 3.11 to 3.14 works, from any source; python.org is where to get one
  if you have none.

- **Stratigraphy and SSA choices start blank.** A layer with its depths but
  no grain type, hand hardness or wetness is named in §7's box. It is a
  warning, not a block.

- **The form is set in the system font, in sentence case.** Labels, headings,
  tables, the rail and messages were monospace capitals; figures keep
  fixed-width digits, so columns still line up. Inputs are 16 px, so an iPhone
  no longer zooms the page on every tap.
- **A field's label sits inside its card**, with no shaded strip, and the
  whole card shows focus.
- **Section headers hold no buttons.** Sort, "ρ per layer" and "Copy
  intervals from density" moved to the table footers, beside Add: in the
  header they stacked over the title on a phone.
- **§1 is grouped by what it records:** place and date; the pit; who
  recorded it; the GPS device, its uncertainty (with the unit) and elevation;
  then UTM, or latitude and longitude.
- **The edit banner appears only when an archive needs recovery.** A reopened
  pit is named in the top bar, which says "editing archived pit" and offers
  Archive Changes. The status no longer repeats the Pit ID.
- **§10's title box shows the title the figure will get** when left blank,
  with "No title" beside it.
- **On a phone, Download and the light/dark switch moved to the ☰ drawer**,
  and Archive Changes reads Archive. Below 1100 px the archive state is a
  coloured dot, its words in the tooltip.

- **Home is the list of pits.** A **Pits** title with **New pit**, one search
  field, then every archived pit, newest observation first and grouped by
  water year, loading 50 at a time as the list scrolls. A row leads with the
  site, then location, observers and date. Only problems get a label (photos
  to upload, files missing), and a row says what a search matched when it is
  not already showing (Pit ID, recorder); matches are highlighted. `/` or ⌘K
  goes to the search; ↑/↓, Enter and Esc work the list. This replaces the
  "Edit existing pit" card, Recent pits and the sidebar's Saved pits, so each
  pit is listed once and the sidebar lists only the open pit's sections.
  Coming back from a pit keeps the search and your place in the list.
  Continue, Needs attention and the photo queue appear above the list only
  when they have something. Continue and Needs attention name a pit by its
  site, as the list does, and the photo card counts only photos queued in
  this browser: a pit's expected photos show on its row.
- **`/api/pits` takes a search (`q`) and a page offset**, 50 pits a page,
  newest observation first. `/api/workspace` returns only what needs
  attention: `recovery` (now with each pit's site, location and date) and
  `missing_attachments`.
- **Every measurement table names its rows by where they are, one line per
  rule.** Density, LWC, stratigraphy and SSA now say what temperature says:
  "Density intervals 50–60, 30–40 cm need a top greater than the bottom"
  instead of one "Density interval 2: top (50) must be greater than bottom
  (60)" per row, and "Density 1000 kg/m³ in profile A at 100–90 cm is outside
  1–917 kg/m³ (ice is 917)". Permittivity says "outside snow's range: above 1
  (air), up to 12 (slush)" instead of "(1, 12]", and an SSA row with no height
  is named by what it holds ("SSA 23.76 has no height"). An unusual density
  now colours its cell amber, like every other warned reading. The server
  refuses with the form's words.
- **Temperature heights outside the band say which end is wrong.** "Temperature
  heights 150, 120 cm are outside -10 to 110 cm" is now "… are more than 10 cm
  above the 100 cm snow surface", or "… more than 10 cm below the ground".

- **Temperature names rows by height and reading, one line per rule.**
  "Temperature row 7: 18 °C is well above freezing" is now "+18 °C at 40 cm is
  above freezing. Check the reading.", and a dropped minus sign down a whole
  profile is one line ("+3 °C at 40 cm and +2 °C at 30 cm are above
  freezing"), not one per row. A warm reading carries its sign. Archive's
  refusal and the server's use the same words.
- **A soil reading no longer warns.** A height from −10 to 0 cm is a real
  measurement, labelled in the CSV header; it was amber every time. The height
  column's tooltip says how to record one.
- **Coverage says "the ground (0 cm)" and "the snow surface".** "Readings stop
  at 43 cm, not the ground surface" read as the snow's surface. §4, §5 and §7
  now say "stop at 43 cm, above the ground (0 cm)" and "start at 120 cm, below
  the 143 cm snow surface". §4 now checks the ground end before Total depth
  is entered, as §5 and §7 already did.

- **One button for the section list.** The top bar's ☰ now works at every
  width: on wide screens it shrinks the list to its section numbers (what the
  « row at the top of the sidebar did), and below 900 px it opens the drawer,
  as before. The « row is gone, so the list starts at 01 Identity. ⌘/Ctrl + \\
  does the same as ☰. Fixed: the shortcut's tooltip showed two backslashes.
- **Rows with no reading are quiet, and left out at Archive.** A height or
  interval with nothing recorded (what "Fill every" and "Copy intervals" make)
  no longer raises "rows 1, 2, 3, 4… started but no temperature entered" with ⚠
  on every row, the header, the sidebar and the required items. It is not
  saved or exported: Archive and Download name those rows ("Temperature: 20,
  10, 0 cm") and ask first, and the server applies the same rule. A reading
  with no position still warns, now named as the table shows it ("interval
  90–? cm needs a top and a bottom", "-3.5 °C has no height"). Completion and
  the coverage check count measurements only, so filled heights no longer
  complete LWC or SSA, nor make a temperature profile reach the ground; an
  SSA height alone no longer forces *SSA / NIR Box*, and LWC intervals alone
  no longer warn that no instrument is named. Each table's header counts
  measurements as you type ("0 measurements" after Fill, not "11"), in the
  singular for one.
- **"Fill every N cm" sits under the table.** Temperature and Density fill
  their heights from Total depth with "↧ Fill every [10] cm" beside "+ add",
  replacing the "Auto-fill depths" card above the table. It now asks before
  replacing rows that hold readings (it used to clear them silently).
- **Attachments open from buttons.** "+ Add pit sheet" and "+ Add wall photos"
  replace the browser's raw file inputs; how many files each takes is a hint
  under the button, and the formats are listed once with the limits. A closed
  picker is greyed and says why on hover.
- **Completion is said in two places, not five.** The top bar's % is now a
  button that opens the **required items** (each one goes to its section);
  the Checklist section that listed them is gone, so the form has 11
  sections. The sidebar's pips say which sections are done. The green dot on
  every filled field is gone (it also lit for values the form fills in by
  itself, such as Campaign and the GPS unit), and so is the ✓ on every
  finished section header: a header shows ⚠ or ✖ only when something needs
  attention. The % now shows on phones too.
- **The profile figure draws itself.** Profile (§10) is drawn when its figure
  comes on screen, and redrawn about a second after typing pauses while it is
  on screen; off screen, edits only mark it out of date, so the server draws
  nothing nobody is looking at. The "render profile" button is gone; clicking
  the live rail still jumps there and draws at once.
- **The LWC sensor is entered once, in LWC.** LWC asks which sensor took
  the readings, from a dropdown like SSA's: **SLF SnowPro-40**, **-30** or
  **-17**, or **A2 Photonic WISe**; then its Serial no. Instruments & tasks
  follows it: its **Digital LWC** row, the paper sheet's name for the
  sensor, is Yes and locked, with LWC's serial, so neither is typed twice.
  Clearing the choice gives the row back its earlier answer. A group using
  another sensor leaves the choice empty and marks Digital LWC in
  Instruments. The pit gains one saved field, `lwc_instrument`, exported as
  `# LWC Instrument`; the Model field and its `# LWC Device` line are gone,
  since the choice names the sensor, and `# LWC Device SN` is now
  `# LWC Instrument SN`. The server refuses a choice that Instruments does
  not mark Digital LWC Used.
- **Notes sit in the section they are about.** Weather notes are in Weather,
  Hardness notes below the Stratigraphy table, and Instruments keeps one
  **Other notes** box; all four used to sit together at the bottom of
  Instruments. Identity's "Comments / notes" is now **Pit notes**.
- **A pill shows whether its group is pick-one or pick-several**, as on a
  paper form: a circle (selected: a dot) for pick-one, a square (selected: a
  tick) for pick-several. Ground's seven "Choose one." / "Select all that
  apply." notes are gone. **Standing water is Yes or No**; "N/A" is gone
  (leave it unanswered instead).
- **Plainer form labels, fewer notes.** Stratigraphy's headings carry their
  units (Top (cm), Bottom (cm), Grain min/max/avg (mm), Grain type, Wetness)
  instead of Bot, Gmin, Gmax, Gavg and Wet. Section subtitles, which restated
  the titles, are gone, as are the "Extra = Profile C" line, LWC's two
  explanatory lines, and Stratigraphy's photo-limit line (the per-layer limit
  joins the other limits in Attachments; each camera button still shows its
  count). The section index starts with its sections: no "HIDE" word and no
  "Pit record · 12 sections" row above them.
- **One way Home: a breadcrumb.** The top bar reads **CryoPit › pit ID**
  ("New pit" until Site and Date give one), and CryoPit is the way Home. The
  Home button beside it did the same as the logo and, on Home, pointed at the
  page already open; it is gone, as is the "—" chip that stood for a pit
  without an ID. The browser tab names the open pit ("UPPERRIDGE20260215 ·
  CryoPit"). On a phone the pit ID now shows, shortened with "…" if long.
- **One name per action on Home.** **New pit** everywhere (it was also
  "Start New Pit"), and **Edit existing pit** is the one way to search for a
  pit; Recent pits' "Find pit to edit" and the current-draft card's second
  new-pit button did the same thing.
- **The welcome page's credit is its footer**, at the bottom of the window
  instead of just below the cards.
- **The installers show the Python they actually use.** They printed the
  command they found, which for a pyenv shim hid the real interpreter (on one
  Mac, `~/.pyenv/shims/python3.12` was Homebrew's 3.12). They now print its
  version and real path.
- **CI covers Python 3.11 to 3.14.** 3.14 joins the locked-environment check,
  and the full suite runs on 3.11 as well as 3.12 (it ran on 3.11 only under
  Conda).
- **The top of the CryoPit folder holds only what users and GitHub expect.**
  The test-only `package.json` and `package-lock.json` (they pin jsdom for the
  DOM tests) moved into `tests/`; install with `npm ci --prefix tests`. Their
  `npm test` script, which ran 2 of the 24 JavaScript suites, is gone:
  `tests/run_all.sh` runs everything. The one-file `deploy/` folder's Nginx
  example moved to `docs/nginx-auth-request.conf`.
- **One setting places all data: `CRYOPIT_DATA_DIR`, default `CryoPit-data` in
  the home folder.** It holds `cryopit.db`, `exports/` and `backups/`. It
  replaces `CRYOPIT_DB_PATH` and `CRYOPIT_EXPORT_DIR`, whose default was the
  folder CryoPit happened to be started from, and the installers'
  `CRYOPIT_DATA_HOME`. The Start and Back up files used to set the two paths
  themselves, which silently overrode `.env`; now they set nothing, so `.env`
  decides everywhere. They sit in the CryoPit folder rather than the data
  folder. `cryopit.ops` and `cryopit.transfer` take `--data-dir` instead of
  `--db` and `--exports`.
- **`python -m cryopit.ops backup` needs no arguments** and verifies what it
  writes: the ZIP goes to `backups/` in the data folder unless `--output` says
  otherwise, and "Backup created and verified" is printed only after the check.
- **Back up no longer makes a duplicate.** When nothing changed since the
  newest backup in `backups/` (every file's checksum matches, and that backup
  still verifies), it says so and keeps no new ZIP. A crew backing up before
  a session no longer copies the previous crew's backup.
- **A temperature up to 10 cm above total depth now warns instead of
  blocking**: total depth is measured at one spot and the pit-wall surface is
  rarely flat. More than 10 cm above still blocks. Form and server agree.

- Field-transfer import uses the same validation. A pit archived by an older
  CryoPit without one of the required identity fields is refused at import
  with a message naming the field.
- `docs/VALIDATION.md`, `docs/INTERFACE.md`, `docs/PLOTS.md`, and
  `tests/README.md` describe the behavior above.
- The start page is called **Home** (it was "Workspace"), matching the house
  icon on its button.
- The top bar puts navigation first: Home now sits right after the CryoPit
  name, before the current pit's ID. The logo and name also go Home, and the
  pit ID chip, which only showed "—" on Home, appears only in the pit form.
  So does the ☰ section-list button on narrow screens: on Home it opened a
  list that was hidden, so it did nothing visible.
- A simpler Home page: the "Field workspace" heading, the three feature
  badges (Owner-scoped, Offline-capable, Recoverable archive) and the small
  card labels (Your archive, Operations, This browser) are gone. Needs
  attention and Photo queue appear only when they have something to act on,
  instead of showing "nothing to do" messages every day; Recent pits then
  takes the full width.
- The "Hosted CryoPit is designed to use your institution's SSO identity"
  note appears only behind institutional sign-in. On a laptop there is no
  sign-in and every pit appears, so the note was misleading there.
- Development-stage names are gone from the code: `95_stage13.css` is now
  `95_interface.css`, `95_stage13_ui.js` is now `95_accessibility.js`, and
  comments that cited internal milestones ("Stage 11", "pre-Stage-3") now
  say what they mean. Field-transfer inspection of an uninitialized database
  no longer reports that it "is not initialized for Stage 14".

### Removed

- **`CRYOPIT_PROFILE_CONCURRENCY`.** It allowed two profile renders at once,
  which Matplotlib cannot do safely. Profiles now render one at a time in
  each process, so the setting has nothing left to set; a `.env` that still
  names it is ignored. With the default eight HTTP threads, one HEIC
  conversion and one profile render leave six for routine requests (were
  five).
- **Database migrations.** Each start upgraded databases from earlier builds:
  it rebuilt one keyed by Pit ID around `site_id`, added columns the schema
  already has, turned UTM latitude bands into N/S, merged duplicate
  attachments, and gave pits older than revision history a first revision.
  Before the first release there is nothing to upgrade, so `schema.sql` is the
  database's whole shape: a start creates what is missing, and refuses a
  database it does not recognise without changing it. Two duplicate indexes
  went with them (`idx_sites_pending_updated`, `idx_sites_owner_pit_id`).

- **Reading pits in the shapes earlier builds saved.** Opening a pit turned a
  UTM latitude band into N/S, a weather or ground condition saved as text
  into a selection, and a lone layer density into ρA; it also still filled
  in new-snow depth and SWE, fields the form no longer has. The server accepted
  weather and ground conditions as text, split at semicolons, and
  range-checked a layer density sent without ρA or ρB. Now only the form's
  own shape is accepted: selections are lists (text is refused, and the
  message names the field), and a layer density without ρA or ρB is refused.

- **A density method filled in for pits that name none.** The server gave
  such a pit interval precedence and wrote it into the record, and opening
  one chose it in the form. The form always sends its method, so a pit
  without one is now refused ("Density resolution method must be
  interval_precedence or depth_grid_averaging."), by the profile preview too.

- **Archive requests without a photo manifest.** The server read a missing
  manifest as "no photographs", for clients older than the photo outbox. The
  form always sends one, an empty list when nothing is queued, so a request
  without one is now refused. Only Archive checks it: Download and field
  transfer never carry one.

- **`cryopit/assets/iacs/`**: the 25 grain-symbol PNGs from the snowpyt
  package and their attribution file. The figure draws its own symbols.

- **`CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS`.** The setting filled empty fields with
  sample values (coordinates, depths, times); off by default, and a sample in an
  empty field reads as data. The setting, its markers and its docs are gone.

- **The "Interval averaging" density method.** Two remain: interval
  precedence (the default) and depth-grid averaging. A pit that names the
  removed method is refused at Archive.

- **The Saved pits finder's campaign, date-range and sort controls**, with
  `/api/pits`'s `campaign`, `date_from`, `date_to` and `sort` parameters and
  its `pending` and `campaigns` fields. The one search covers them: "wy2025",
  "2026-02", a name.
- **`CRYOPIT_SAVED_PITS_LIMIT`.** Home pages through pits 50 at a time.
- **Recent pits** on Home, and `recent`, `total_pits`, `recovery_count` and
  `expected_photos` in `/api/workspace`.
- The database indexes that served only the removed sort and filter options
  (new databases no longer create them).
- **The second pit-notes box.** Instruments had a "Pit" notes box beside
  Identity's; Identity's is the one. Its `comment_pit` field and the export's
  `# Pit Notes` row are gone (`# Pit Comments` remains).
- `chrome-options/`, an alternative theme that the app never loaded.
- Unused code: `export_all()` and `save_csvs_to_folder()` in `export.py`,
  `_weighted_mean()` in `density.py`, `_sha256_bytes()` and `_key_json()` in
  `transfer.py`, and unused imports across the app and tests.
- Dead code: a no-op assignment in `10_instruments.js`, unused variables in
  `40_ui.js` and `85_attachments.js`, and a branch of the photo outbox's
  database setup that could never run (`84_attachment_outbox.js`).
- Test-only resource warnings: tests now close the files, images and child
  process pipes they open.
- Duplicated helpers. `_safe_name()` (in `db.py` and `export.py`), the
  file SHA-256 (in `ops.py`, `transfer.py` and `attachment_storage.py`) and
  the ZIP-member digest (in `ops.py` and `transfer.py`) were identical
  copies; each now exists once in `fileutil.py`. `web.py`'s `_layer_folder()`
  duplicated `attachment_storage.layer_folder()`.
- `CRYOPIT_API_PORT`, an undocumented old name for `CRYOPIT_PORT`.
- `CRYOPIT_RESEARCH_GROUP` and `CRYOPIT_INSTITUTION`. They only labelled the
  top bar and the tab, defaulted to CryoGARS and Boise State for everyone,
  and a server would not start until both were filled in. The footer credits
  CryoPit's designers.
- `environment.yml` and its CI job. Conda users point `CRYOPIT_PYTHON` at a
  Conda environment's Python and run the installer, like everyone else.
- Test scaffolding in the app: a fallback `apiFetch` at the top of four JS
  modules existed only for tests that load a module on its own (they now
  supply it), and `repository.list_pits()` was used only by tests.

### Known issues

None open.
