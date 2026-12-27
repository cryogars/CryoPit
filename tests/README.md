# CryoPit tests

Run everything:

```bash
./tests/run_all.sh
```

CI runs exactly this (see `.github/workflows/ci.yml`), so a green laptop run
means a green pipeline.

| suite | needs | covers |
|---|---|---|
| `python3 tests/test_density.py` | nothing | backend gap-fill and edge-extension rules; depth-grid handling of thin samples, fractional boundaries and odd-length gaps; each profile resolved from its own readings |
| `python3 tests/test_csv_export.py` | nothing | what each CSV holds: derived density values once, in the gap-filled file; Source wording; each layer's density readings and their mean; temperature times as header lines; lists joined with "; "; heights as typed; LWC beside each permittivity with the formula of the sensor §6 names: the WISe's matching SnowEx's published values, the SnowPro-40/-30 and -17 formulas giving back the water their manual's equations put in, none without a sensor |
| `node tests/test_density_rail_parity.mjs` | Node | live-rail edge-gap parity with the backend, including gaps larger than 25% of HS |
| `node tests/test_density_exact_parity.mjs` | Python + Node | live rail and backend give the same bulk density to 1e-6 for both methods on 300+ whole-centimetre and fractional pits (thin samples, ice lenses, overlaps, gaps) |
| `python3 tests/test_instrument_state.py` | nothing | Y / N / unanswered persistence, CSV export, re-archive and contradiction validation, the §6 LWC sensor (the four allowed, §9's Digital LWC row Used, its CSV rows and stored serial; Lyte Probe a §9 row only) |
| `python3 tests/test_archive_integration.py` | nothing | cumulative site identity, refusal of a database CryoPit does not recognise, staged first archive, recovery, re-archive renaming, attachment preservation, duplicate-ID and instrument-state behavior |
| `python3 tests/test_sqlite_guard.py` | flask | CryoPit does not start on the two versions of SQLite that can freeze it, and no query needs a newer one than Ubuntu 18.04's (3.22) |
| `python3 tests/test_start_and_stop.py` | flask, waitress | a second CryoPit on one data folder is refused before it clears away what the first is working on, however it is started; told to stop, CryoPit finishes what is under way; one that was killed stops nobody; data it cannot use is said in a sentence; Start pressed twice opens the one there is |
| `python3 tests/test_photo_manifest.py` | nothing | expected-photo schema, archive registration (refused without a manifest), recovery, explicit cancellation, limits (including a raised `CRYOPIT_ATTACHMENT_MAX_MB`), queue-ID identity and idempotent server upload |
| `python3 tests/test_attachment_consistency.py` | nothing | staged publication, crash recovery, DB-failure compensation, missing/orphan reconciliation, stale-temp cleanup, safe deletion, and ownership |
| `python3 tests/test_pit_search.py` | nothing | Home's pit list on the server: owner-scoped search in every alphabet, paging with each campaign's pits together, interrupted pits kept apart, status counts, API validation, and indexes |
| `python3 tests/test_workspace.py` | nothing | owner-scoped Home summary (interrupted archives, missing files), API identity boundary, and the assembled Home: one search, no Recent pits |
| `python3 tests/test_security_core.py` | nothing | fail-closed identity parsing, owner-bound CSRF tokens, configuration requirements, and rate limiting |
| `python3 tests/test_backup_restore.py` | nothing | consistent backup, manifest verification, traversal/tamper rejection, restore, and rollback copies; a restore that fails half way gives everything back, and what is kept has the pits still in the database's log after a crash; a killed backup never stops CryoPit from taking pits; damaged ZIPs are refused in one sentence; Back up over two field days with the real app: after a start and a look around with nothing entered it keeps no duplicate, after a change it adds a complete second ZIP and keeps the first, a damaged newest backup is never trusted, `--output` always writes; starting CryoPit leaves an up-to-date database byte-for-byte unchanged |
| `python3 tests/test_backup_folder.py` | nothing | the backup folder, with several computers and drives made of plain folders: what is copied and when, a drive that is full, away or pulled out half way, a cloud folder that is offline or kept twice, a new laptop that gets everything back, what other computers offer, deletions, and that nothing in the folder is taken on trust |
| `python3 tests/test_backup_places.py` | nothing | the drives and cloud folders to choose from on macOS, Windows and Linux |
| `python3 tests/test_backup_api.py` | flask | the backup folder through the page's requests: the place is chosen only at the computer CryoPit runs on, and a server for several people has none |
| `node tests/test_backup_ui.mjs` | Python + jsdom | the button in the top bar, the Backup page and the pits other computers offer, against a stub server |
| `python3 tests/test_storage_lifecycle.py` | nothing | shared archive/attachment lock, stale-folder rejection, degraded-lock warnings, and rename durability |
| `python3 tests/test_interface_contract.py` | nothing | offline font independence, workspace hierarchy, no section subtitles, responsive/contrast/print modes, and explicit attachment-state styling |
| `python3 tests/test_send_receive.py` | nothing | Send a copy and Add from file: one file with each pit's own ZIP, with and without photographs; what has gone already, until it changes; everyone's pits from a server in one file; what a mail program, Safari or Windows makes of it (unpacked, renamed, nested) is still added; a pit's folder, a computer's backup folder, several files at once; the same pit twice is one; damaged, foreign and hostile ZIPs are refused in a sentence and stop no other pit; a pit changed on both computers waits for a choice, both choices keep the photographs of both, and two who choose alike agree afterwards |
| `python3 tests/test_mail_api.py` | flask | the same through the page's requests: a pit per request, pieces of a large file sent again, cancelled and forgotten files cleaned up, a full disk, another account's files out of reach, a server without edits |
| `node tests/test_mail_ui.mjs` | Python + jsdom | Home's Send a copy (what is ticked at first, search, sizes, photographs off, too large for an email, Cancel meanwhile, Safari's Share…) and Add from file (chosen or dropped, folders, pieces, what the message says, what was left out, "Which one counts?") |
| `python3 tests/test_layer_photos.py` | nothing | a layer's photographs go with it when its depth is corrected: two layers that change places, an answer that was lost, full layers, files with the same name, a crash half way, photographs that wait to upload; and between computers, whichever has the correction |
| `node tests/test_layer_photos_ui.mjs` | Python + jsdom | the same in the form: the camera's count, the open list and Attachments while a depth is typed; sorting, pasting, removing and Undo; a draft after a reload; what Archive sends the first and the second time |
| `python3 tests/test_field_transfer.py` | nothing | installation/revision identities, a pit's own file, dry-run, owner mapping, idempotency, fast-forward updates, multiple field databases, attachment transfer (pit-wall and stratigraphy photos), recovery resume, Recover on Home after an import was cut off (its photos come too), a pit changed only on the main computer, a photo file that went missing, tamper rejection, conflicts, and audit rows |
| `python3 tests/test_resource_downloads.py` | nothing | where a file for sending is made: a place of its own for each, cleanup, and startup stale-file recovery |
| `python3 tests/test_resource_uploads.py` | nothing | bounded upload-stream staging, incremental digest/header checks, rejection cleanup, photos arriving at the same moment, and startup stale-file recovery |
| `python3 tests/test_resource_heic.py` | Pillow | HEIC conversion semaphore, failure-safe permit release, disk-backed JPEG staging, crash cleanup, and conversion-before-storage-lock ordering |
| `python3 tests/test_resource_profiles.py` | matplotlib | profiles render one at a time (six simultaneous renders in fresh processes all succeed), a failed render releases the lock, single-build PNG+PDF equivalence, and 300-DPI guardrail |
| `python3 tests/test_resource_threads.py` | nothing | eight-thread shared-server default, four-thread override, Waitress thread wiring, and startup concurrency diagnostics |
| `python3 tests/test_resource_resilience.py` | nothing | abrupt-process-kill recovery for download/upload scratch files, the process-local HEIC permit and the profile render lock |
| `python3 tests/test_resource_live_server.py` | flask, waitress, matplotlib | boots the real eight-thread Waitress server, verifies startup scratch cleanup, runs two profile requests concurrently, and checks health traffic remains responsive |
| `python3 tests/test_resource_sizing.py` | nothing | server-sizing PASS/PROVISIONAL/FAIL boundaries for peak RSS, host headroom, HEIC mode, soak stability, swap, latency, and cleanup |
| `python3 tests/test_weather_multiselect.py` | nothing | weather as lists (text refused), validation, normalized reporting columns, and CSV export |
| `node tests/test_interface_ui.mjs` | nothing | automatic accessible field names and non-invasive populated-field presentation state |
| `node tests/test_table_enter_navigation.mjs` | nothing | Enter moves vertically through existing Temperature, Density, LWC, and Stratigraphy rows without adding rows or submitting; on a phone the last row's puts the keyboard away |
| `node tests/test_pills.mjs` | Python + jsdom | every pill is a Tab stop of its own and unselects by tapping it again; choosing one of a pick-one group takes the other off; Return picks, arrows move a pick-one choice; restored choices unselect on the first tap; the unanswered state reaches collect() and the draft; the mark (circle or square) says the kind, and no group carries a "Choose one." note |
| `node tests/test_topbar_home.mjs` | Python + jsdom | the top bar is a breadcrumb (CryoPit › pit) then actions; CryoPit is the one way Home (no Home button, no research-group label); the pit crumb is hidden on Home, reads "New pit" until Site and Date give an ID, and the tab title follows it; Home has no small card labels, and Needs attention / Photo queue appear only when they have something |
| `python3 tests/test_installers.py` | nothing | `install/` holds only the macOS, Windows and Linux folders, each holding only its installer; each installer writes Start CryoPit from its template in `cryopit/launchers/` into the CryoPit folder as a new file, so a download's quarantine mark is not carried over (checked for real on macOS); scripts are executable with the right line endings (LF for macOS/Linux, CRLF for Windows); installers accept only Python 3.11 to 3.14 preferring 3.12 and rebuild a half-made `.venv` without pip; `CRYOPIT_PYTHON` (read from `.env` exactly as python-dotenv reads it, the environment winning) is used as given or stops the install when it cannot run or is unsupported, a changed one rebuilds `.venv` and an unchanged one keeps it (run for real on the macOS and Linux installers up to the package install), and the Windows installer stops on a line it cannot read instead of searching; Start holds no paths or port and is git-ignored once installed; the macOS and Linux ones are installed into a path with a space and `&` and run for real, with the port and data folder set only in that folder's `.env`: Start opens that port, finds CryoPit already running the second time, and the backup command writes a verified ZIP into that data folder |
| `python3 tests/test_settings.py` | nothing | one setting, `CRYOPIT_DATA_DIR` (default `~/CryoPit-data`), places the database, pit folders and backups, and reading it creates nothing; only the CryoPit folder's `.env` is read, from any working directory, never one in a parent folder; removed settings have no effect; `.env.example` uncommented in full is refused for its placeholder secret; `.env.production.example` is refused until filled in, then accepted; a setting left blank is not set; true or false and nothing else; a name with a slip in it is mentioned |
| `python3 tests/stress.py` | flask, waitress, matplotlib; not in `run_all.sh` | hundreds of random pits archived, each one's CSVs, figures and reopened form checked against what was sent; Home paged and searched; hundreds of requests no form would send, each refused with a message and never a server error (see *Stress test* below) |
| `bash tests/linux_installer_docker.sh` | Docker, internet; not in `run_all.sh`, but in CI | the Linux installer end to end in a clean Ubuntu container with no Python or curl, as an ordinary user: clear stop without Python, the `python3-venv` hint, a successful rerun after installing it, Start (and Start again while running), and a verified backup |
| `node tests/test_weather_multiselect.mjs` | nothing | native checkbox coexistence, precipitation None exclusivity, array collection, and restore |
| `python3 tests/test_ground_multiselect.py`, `node tests/test_ground_multiselect.mjs` | nothing | ground condition takes several choices, the other ground groups one each |
| `node tests/test_grain_picker.mjs` | Python + jsdom | a grain type chosen in the picker by keyboard and mouse: its groups and search, the choice reaching the saved pit, Escape and Tab leaving it alone |
| `python3 tests/test_server_logging.py` | flask | `python -m cryopit` writes each log line once, in one format, at the configured level |
| `python3 tests/test_startup_address.py` | flask | the startup summary's addresses: this computer's, and with `CRYOPIT_HOST=0.0.0.0` the one a phone on the network can open (or that there is none); a container's is left to its host |
| `python3 tests/test_update_notice.py` | flask | once CryoPit's code changes on disk, the page stays the one built with the running code and says to restart, and the log says so once; a page edit alone still shows at the next load; the page is built at startup |
| `python3 tests/test_flask_security.py` | flask, matplotlib | real route-level CSRF, headers, health/readiness, size limits, generic errors, and Alice/Bob isolation |
| `python3 tests/test_server_validation.py` | flask, matplotlib | every blocking form rule is also refused by `/api/archive`: required identity fields, ISO date, HHMM times, ranges, and field types (numbers sent as text, booleans, NaN, malformed rows) return 400 and archive nothing; `/api/profile` checks types only and still previews unfinished pits; malformed input to either is never a 500; site-measurement limits and dropdown values are enforced, and the server's grain/hardness/wetness lists match the form's |
| `python3 tests/test_trash.py` | flask | Recently Deleted: a deleted pit leaves every live table and its folder moves to `exports/.deleted/`; Restore brings back every row and file byte for byte, and the pit opens and archives again; Delete removes it for good, as 30 days do; a crash between database and disk is finished at the next start, and a folder not provably the pit's is not moved; Restore refuses a Pit ID or folder taken since; an interrupted archive, a site ID that is not one, another window's archive or photo, a transfer import of the deleted pit, another owner and a server without edits are all refused |
| `python3 tests/test_campaign.py` | flask | a pit with no campaign is archived under its own date's water year in the folder name, CSV header and pit list; with `CRYOPIT_CAMPAIGN` set, under that name (re-runs itself with it set) |
| `node tests/test_csrf_ui.mjs` | nothing | browser API helper sends CSRF only on unsafe requests |
| `node tests/test_instrument_ui.mjs` | nothing | lightweight real-function checks for collect() and Y/N/unanswered button state |
| `node tests/test_lwc_instrument_ui.mjs` | Python + jsdom | §6 offers the server's four sensors in a dropdown like §8's, and no Model box; whichever is chosen sets §9's Digital LWC row to Yes, locked, with §6's serial; clearing the choice restores the row's earlier answer; "No instruments used" closes while one is chosen; the Lyte Probe is a §9 row like any other; LWC readings with no instrument warn until one is chosen or a device named; a loaded pit restores the choice and inherits no lock |
| `node tests/test_lwc_live.mjs` | Python + jsdom | §6's LWC beside each permittivity is the LWC file's, digit for digit: the page's formulas and rounding against lwc.py and Python's round() on a grid, then every sensor on a pit typed into the form and exported by Python; — with no density, nothing with no sensor; follows typing, deleting, loading |
| `node tests/test_record_workflow_ui.mjs` | nothing | lightweight execution of edit mode, pending recovery state, New pit, and site_id-based loading |
| `node tests/test_draft_restore_ui.mjs` | Python + jsdom | a draft holding data in any single section (density, LWC, SSA, weather, ground, instruments, comments) is restored after reload and survives the startup autosave; a blank draft is not announced; every saved-form field autosaves when edited on its own |
| `node tests/test_site_limits_ui.mjs` | Python + jsdom | §1 limits (depth above 1200 cm or negative, slope, latitude, longitude, elevation) block live and on Archive with the server's exact wording; boundaries are accepted; depth above 500 cm only warns |
| `node tests/test_validation_audit.mjs` | Python + jsdom | every documented warning and blocker, created by typing into the real page: the section box, header glyph, sidebar pip, and §12 checklist agree; blockers stop Archive and the server refuses the form's payload; warnings do neither; form-impossible §9 and weather combinations stay impossible |
| `node tests/test_csrf_refresh.mjs` | Python + jsdom | against a real server: an open tab archives after CryoPit restarts with a new secret (one renewal, one resend), an old token is renewed before the write, CryoPit restarts on the same port at once while a genuine second instance is refused; scripted: other 403s are not retried, a failed renewal does not loop, concurrent writes share one renewal |
| `node tests/test_campaign_ui.mjs` | Python + jsdom | the Campaign box follows the pit's Date (water-year edges), never overwrites a typed campaign, can be emptied to type another, refreshes an auto-filled one on load, ignores a stale auto campaign when deciding whether a draft is blank, is fixed when `CRYOPIT_CAMPAIGN` is set; form and server rules agree |
| `node tests/test_attachment_outbox.mjs` | nothing | durable queue persistence, restore, draft-to-site binding, quota failure, duplicate selection, and explicit discard |
| `node tests/test_attachment_flush.mjs` | nothing | failed upload retention, confirmed upload cleanup, duplicate confirmation, and network retry state |
| `node tests/test_attachment_manifest_ui.mjs` | nothing | archive manifest handoff, cancellation safety, server-only expectations, and stored-attachment deletion controls |
| `node tests/test_workspace_ui.mjs` | nothing | the cards around Home's list: Continue names the open pit, Needs attention, the photo queue, finding a pit opens Home with the cursor in search, New pit |
| `node tests/test_pit_list_ui.mjs` | Python + jsdom | Home's pit list against a stub server: rows lead with the site, grouped by campaign; only problems flagged; a row says what matched; marked matches; paging as the end nears; stale answers dropped; ↑/↓, Enter, Esc, / and ⌘K; the list kept while a pit is open; reopening turned off |
| `python3 tests/test_plot.py` | matplotlib | profile figure geometry, the wetness strip's width and each side's key; every form grain code has a bundled glyph and every glyph is used; tall glyphs never overlap |
| `python3 tests/test_grains.py` | nothing | the grain types of the form and of the server are the same list, and each has one symbol that stays inside its square |
| `python3 tests/test_profile_empty_state.py`, `node tests/test_profile_empty_state_ui.mjs` | nothing | what stands in place of the figure while there is nothing to draw |
| `node tests/test_print_ui.mjs` | Python + jsdom | the sheet printed from what the form holds, and Home's list on paper |
| `python3 tests/test_smoke.py` | flask, matplotlib | end-to-end: archive -> load -> a copy to send, the seven CSVs + PNG, attachment limits, the pit-sheet PDF/image rule |
| `node tests/test_coords.mjs` | nothing | UTM/WGS84 converter vs PROJ ground truth; the UTM zone field, with a GPS's latitude band |
| `node tests/test_place.mjs` | nothing | §1's place readout against the real outlines: places named, borders, the sites' reference points, and the checks and fixes for a sign, order or zone slip |
| `node tests/test_dom.mjs` | `npm ci --prefix tests`, **and Python** | loads the real assembled page in a DOM and checks runtime behaviour |

`test_dom.mjs` shells out to Python to assemble the page, so it needs both
runtimes — it is not a pure-JS suite.

## Stress test

`run_all.sh` checks each rule once. To see CryoPit hold up under many pits,
and under requests no form would send:

```bash
python3 tests/stress.py              # 300 pits, 800 broken requests: about 4 minutes
python3 tests/stress.py --pits 1000  # before a release: about 10 minutes
```

It starts its own CryoPit with a new data folder in the system's temporary
folder, so no pit of yours is touched, and stops it at the end. Any finding
is printed with examples, fails the run and keeps the data folder for a
look. The same `--seed` makes the same pits and requests, so a finding can be
reproduced; `--report` also writes every count, finding and timing as JSON.
The script's docstring says what it checks.

## Server resource qualification

The normal suite keeps tests bounded for CI. Before sizing or changing a shared
server, run the server-resource harness on that host after installing the locked
Python dependencies:

```bash
python3 tests/benchmark_server_resources.py --qualification --output server-resources.json
```

For a multi-hour stability check, add a wall-clock soak, for example:

```bash
python3 tests/benchmark_server_resources.py --qualification --soak-minutes 180 --output server-resource-soak.json
```

The harness reports peak/current RSS, host total RAM, minimum `MemAvailable`,
swap growth, staging-disk high-water marks, routine-job latency, open file
descriptors, cleanup leftovers, and whether image conversion used a real HEIC
codec or the clearly labelled decoded-image proxy. On Linux it uses `/proc` if
`psutil` is not installed; on other platforms install `psutil` only for
qualification. `psutil` is intentionally not a CryoPit runtime dependency.

Evaluate a completed target-host soak against the 3.5 GiB server-sizing policy with:

```bash
python3 tests/evaluate_server_sizing.py server-resource-soak.json --ram-gib 3.5
```

The evaluator returns `PASS`, `PROVISIONAL`, or `FAIL`. It deliberately refuses
to turn a proxy-HEIC run, a materially larger benchmark host, or a missing
180-minute soak into a final production-sizing pass.

## Adding a test

Every suite is a plain script with a `check(cond, label)` helper and an exit
code. No framework, no runner, matching the app's no-build-tooling design.

Prefer asserting **behaviour** over implementation strings. A test that read
`.rail`'s `onclick` attribute for the text `data-t=s10` broke when that handler
was extracted into a named function, despite nothing a user could observe
having changed — the replacement collapses the section, fires the event, and
checks that it opened.

## Dependency-limited runs

CryoPit supports Python 3.11 to 3.14. CI installs `requirements.lock` on each of them and runs the full dependency-backed suite on 3.11 (the oldest) and 3.12 (the recommended one). A separate floating-dependency job installs `requirements.txt` to detect future compatibility drift. On Windows and macOS, CI runs the real installer (`CRYOPIT_NO_PAUSE=1`), then the suites for archiving, backup, sending and adding, and layer photographs, and a short `stress.py`, with the CryoPit it installed.

The scientific, cumulative integration, operations, security-core, and lightweight JavaScript suites do not require Flask or jsdom. The end-to-end and route-isolation suites require the Python dependencies in `requirements.lock`; the DOM suite requires `npm ci --prefix tests`. A syntax-only pass is not reported as a runtime pass when those dependencies are unavailable. A release is not ready until the full dependency-backed suite passes in the target build environment. The interface also receives a real-browser layout/runtime check at representative desktop, tablet, and mobile widths; screenshot review supplements but does not replace the DOM assertions.

### DOM placeholder guard

`test_dom.mjs` records unsubstituted `__TOKEN__` placeholders as a failure but
continues running the remaining assertions, then fails at the end. It also keeps
a minimum assertion-count floor. This preserves the guard without allowing one
placeholder to hide the true state of the DOM suite.

