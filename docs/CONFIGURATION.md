# CryoPit configuration reference

Every setting is an environment variable or a line in `.env` (copy
`.env.example` to `.env` and uncomment what you change). Nothing is required
— an empty `.env` runs the app in safe local mode.

CryoPit reads only the `.env` in the CryoPit folder (next to `README.md`),
wherever it is started from; a `.env` anywhere else is ignored. A variable set
in the environment wins over the same line in `.env`. Start CryoPit, Back up
CryoPit and the `cryopit.ops` and `cryopit.transfer` commands all use these same
settings, so a port or data folder set once applies everywhere.

## Installing

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_PYTHON` | unset: the installer finds Python 3.12, then 3.13, 3.14, 3.11 | Read only by the installer: the Python it builds CryoPit's environment (`.venv`) from, such as one from pyenv or Conda. A full path (`~/` allowed on macOS/Linux) or, on macOS/Linux, a command such as `python3.13`. Used as given: if it cannot run or is not 3.11 to 3.14, the install stops rather than searching instead. Changing it and installing again rebuilds `.venv`. On Windows, write it as `CRYOPIT_PYTHON=C:\full\path\python.exe`, with no spaces around `=`. |

## Serving

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_HOST` | `127.0.0.1` | Bind address. `0.0.0.0` accepts network connections — read DEPLOYMENT.md §2–3 first. |
| `CRYOPIT_PORT` | `8502` | A port conflict exits with a clear message. |
| `CRYOPIT_THREADS` | `8` | Waitress worker threads (ignored under Flask's dev fallback or an external WSGI host). Keep 8 as the shared-server starting point; tune only after representative load testing. |
| `CRYOPIT_MAX_BODY_MB` | `16` | Maximum request body in MB; must be larger than the attachment limit to allow multipart overhead. |
| `CRYOPIT_ATTACHMENT_MAX_MB` | `10` | Maximum bytes accepted for one attachment before conversion. |
| `CRYOPIT_HEIC_CONCURRENCY` | `1` | Maximum simultaneous HEIC→JPEG conversions per CryoPit process. Keep separate from `CRYOPIT_THREADS`; raise only after measuring representative iPhone files on the deployment host. |
| `CRYOPIT_FIGURE_DPI` | `150` | Archived profile PNG resolution; allowed range 72–300. The on-screen preview stays at 150 DPI. Use the vector PDF for arbitrary publication scaling rather than an extreme raster DPI. |
| `CRYOPIT_PROFILE_CONCURRENCY` | `2` | Maximum simultaneous server-side Matplotlib profile renders per process. Separate from HTTP threads and HEIC conversion so routine requests stay responsive while render memory is bounded. |
| `CRYOPIT_LOG_LEVEL` | `INFO` | `CRITICAL`, `ERROR`, `WARNING`, `INFO`, or `DEBUG`. |
| `CRYOPIT_ENABLE_HSTS` | `false` | Add a one-year HSTS header. Enable only when the public service is HTTPS-only. |

### HTTP thread tuning

`CRYOPIT_THREADS` controls how many requests the built-in Waitress server can service concurrently. It is intentionally independent from the expensive-operation limits. With the defaults, CryoPit allows one HEIC conversion and two profile renders at once while Waitress retains eight request threads. Those three active heavy operations can therefore leave five threads for routine form/database traffic.

Do not lower the shared-server default merely to control image/profile RAM. The HEIC and profile semaphores are the memory controls for those paths. Four HTTP threads are valid, but with the default heavy-operation limits they can leave only one immediately available request thread during one HEIC conversion plus two profile renders. Also note that a request waiting for an HEIC/profile permit still occupies its Waitress thread, so no thread count can guarantee responsiveness under an unlimited burst of heavy requests. Rate limits, normal browser behavior, and the resource qualification load/soak test are part of the capacity decision.

Raising the thread count does not raise HEIC or profile concurrency. It only gives the server more room to service or queue other requests. Keep one CryoPit application process per data folder unless the multi-process storage model has been explicitly validated.

## Storage

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_DATA_DIR` | `~/CryoPit-data` | The one folder for all of CryoPit's data, created on first use: `cryopit.db` (the SQLite database), `exports/` (pit folders plus archive/attachment staging, temporary download scratch files, trash, recovery journals and `.locks/storage.lock`) and `backups/` (Back up CryoPit's ZIPs). `~` means your home folder; give a full path otherwise. Real local disk only — never an iCloud/Drive/Dropbox/OneDrive-synced folder or a network filesystem (see the SQLite journal-mode guidance below). |
| `CRYOPIT_SQLITE_JOURNAL` | `WAL` | SQLite journal mode — see the table below. |

### SQLite journal modes

SQLite always keeps enough on disk to survive a crash mid-write; the journal
mode chooses *how*. CryoPit accepts all six; two are sensible, the rest exist
for completeness:

| Mode | How it works | When to use |
|---|---|---|
| `WAL` *(default)* | Changes append to a `-wal` sidecar, merged in periodically. Readers and the writer never block each other. | Local disk (laptop, Docker volume, lab server). The right choice almost always. |
| `DELETE` | Pages about to change are copied to a `-journal` undo file, deleted after commit. Whole-file locking; simple and conservative. | **Network-backed storage** (e.g. PythonAnywhere), where WAL's shared-memory coordination is unreliable. |
| `TRUNCATE` | DELETE, but the journal is truncated instead of unlinked (marginally faster on some filesystems). | Rarely worth choosing over DELETE. |
| `PERSIST` | DELETE, but the journal header is zeroed and the file left in place. | Same niche as TRUNCATE. |
| `MEMORY` | Journal kept in RAM only. **A crash mid-write can corrupt the database.** | Never for real data. |
| `OFF` | No journal at all. **Any interruption can corrupt the database.** | Never for real data. |

Case doesn't matter. Any other value stops CryoPit at startup with a message
naming the valid modes; it used to fall back to `WAL` silently. The `busy_timeout` (10 s) is
set regardless of mode.

### Storage lifecycle locking and durability

Archive, re-archive, attachment upload/deletion/reconciliation, and backup all
share one lock rooted at `exports/.locks/storage.lock` in the data folder. Threads are
always serialized in-process. POSIX `flock` adds cross-process exclusion when
supported. If `flock`, file `fsync`, or directory `fsync` is unavailable,
CryoPit logs a warning instead of silently claiming the stronger guarantee. In
that degraded mode, run exactly one CryoPit application process against the
data folder. Pending journals still make interrupted operations
recoverable.

Browser Download ZIPs are assembled temporarily under
`exports/.download-staging` in the data folder and streamed from disk so archive size
does not become server RAM usage. These ZIPs are scratch files, are excluded
from CryoPit backups, and are removed after the response closes. Startup also
sweeps leftovers from a killed process or host restart. Plan temporary free disk
space for approximately the size of the largest download that may be generated.

## Access & identity

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_ENABLE_EDIT` | `true` | Saved-pits sidebar + load-for-edit. Turn OFF on a shared instance without SSO — otherwise all visitors share one owner identity and can load or update the same saved pits. |
| `CRYOPIT_SAVED_PITS_LIMIT` | `10` | Saved Pits result-page size, per user. Values above 50 are capped by the API. |
| `CRYOPIT_TRUST_PROXY_AUTH` | `false` | Honor the SSO username header. Enable ONLY when an authenticating reverse proxy is the sole path to the app and strips client-supplied copies of the header (DEPLOYMENT.md §3). |
| `CRYOPIT_AUTH_HEADER` | `X-Remote-User` | Header the proxy injects. Ignored unless the trust flag is on. |
| `CRYOPIT_DEV_USER` | `local` | Identity used when proxy auth is off — everyone shares it. |
| `CRYOPIT_SECRET_KEY` | random per process locally | Stable HMAC secret. Required in trusted-proxy mode and must be at least 32 characters. Optional locally: a restart changes the random secret, and open tabs renew their token automatically. |
| `CRYOPIT_IDENTITY_MAX_LENGTH` | `255` | Maximum normalized SSO subject length. |
| `CRYOPIT_CSRF_TTL_SECONDS` | `43200` | Owner-bound CSRF token lifetime; current and previous time buckets are accepted. |
| `CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE` | `120` | Per-process state-changing request limit per owner. |
| `CRYOPIT_RATE_LIMIT_UPLOADS_PER_MINUTE` | `200` | Per-process attachment request limit per owner. Sized to allow a complete 150-photo pit outbox to flush in one archive operation. |
| `CRYOPIT_RATE_LIMIT_EXPORTS_PER_MINUTE` | `12` | Per-process profile/download request limit per owner. |

## Branding

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_RESEARCH_GROUP` | `CryoGARS` | Shown in the topbar. |
| `CRYOPIT_INSTITUTION` | `Boise State University` | Shown in the browser tab title. |
| `CRYOPIT_CAMPAIGN` | the water year of each pit's date | Fixed campaign code (e.g. `SnowEx2026`) for every pit. When unset, each pit's campaign is the water year of **its own date** (1 Oct – 30 Sep, named for the year it ends), so sheets entered months later land in the right year. A campaign typed in the form always wins. |

## Field-entry interface

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS` | `false` | Show sample-looking responses in otherwise-empty field-entry controls. This is presentation-only: it never changes stored data, configured defaults, calculations, or autofill/copy behavior. |

When the setting is `true`, CryoPit shows the following example placeholders.
When it is `false`, those fields are visually blank until the user enters data
or invokes a feature that generates real values.

| Section / field | `true` example | `false` |
|---|---|---|
| Identity — Site / transect | `LSOS, Transect A…` | blank |
| Identity — Total depth | `120` | blank |
| Identity — Pit open | `0830` | blank |
| Identity — Slope | `0` | blank |
| Identity — Field observers | `A. Jones, B. Lee` | blank |
| Identity — GPS device | `GAIA GPSMAP 66` | blank |
| Identity — GPS uncertainty | `3` | blank |
| Identity — UTM Easting / Northing / Zone | `476455` / `7226118` / `11N` | blank |
| Identity — Latitude / Longitude | `65.157650` / `-147.502260` | blank |
| Identity — Flags | `None` | blank |
| Ground — Vegetation height | `0` | blank |
| Temperature — Profile start / end | `0808` / `0828` | blank |
| Manually added Temperature row | height `100`, temperature `-2.0` | blank |
| Manually added Density row | top `120`, bottom `110` | blank |
| LWC — Device | `Snow Fork, WISe, Denoth…` | blank |
| Manually added LWC row | top `120`, bottom `110`, permittivity A `1.173` | blank |
| Manually added Stratigraphy row | top `120`, bottom `110`, grain sizes `0.5` / `1.0` / `0.7` | blank |
| Stratigraphy layer density ρA / ρB | `250` / `252` | blank |
| SSA — Calibration time | `0800` | blank |
| SSA — Spectralon levels | `99,60,40,20,5,0` | blank |
| SSA — Calibration values | `2.024,1.686,1.226,0.705,0.328,0.062` | blank |
| Manually added SSA row | height `35`, signal `1.147`, reflectance `36.22`, SSA `23.76` | blank |

The following are **unaffected** by this setting and always keep their existing
behavior:

| Content / feature | Behavior |
|---|---|
| Campaign | Uses `CRYOPIT_CAMPAIGN` when configured; otherwise follows the pit's Date (its water year), updating as the date changes unless a campaign has been typed. |
| Instructional placeholders | Prompts such as `Type location`, `Your name`, `notes…`, `Other instrument…`, and `if different from recorder` remain visible. |
| UI-state placeholders | `auto` and `—` remain visible where they describe an automatic or empty/derived state. |
| Temperature Auto-fill depths | Generated depth values remain available and populate normally. Example temperature placeholders remain hidden when this setting is `false`. |
| Density Auto-fill depths | Generated top/bottom intervals remain available and populate normally. |
| LWC Copy intervals from Density | Copied interval depths remain available and populate normally. Example permittivity placeholders remain hidden when this setting is `false`. |
| Calculated / derived values | Density averages, layer-density averages, interval-board calculations, and other computed values are unchanged. |
| Loaded saved pits and drafts | Real saved/restored values load identically regardless of this setting. |
| Saved/exported data | Unchanged. Placeholders are never treated as measurements or responses. |

Changing this variable requires an application restart, like the other
environment-driven settings.

## Health and maintenance

`/healthz` is a minimal liveness check. `/readyz` validates SQLite access, export-directory permissions, and the absence of the maintenance marker. `python -m cryopit.ops backup` creates that marker while taking a consistent database-plus-files bundle.

## Field-transfer commands

`python -m cryopit.transfer` reads the same `CRYOPIT_DATA_DIR` and local
`CRYOPIT_DEV_USER` settings as the application. A `--data-dir` option, placed
before the subcommand, points one operation at another data folder (for
example a field laptop's, copied to a mounted drive):

```bash
python -m cryopit.transfer --data-dir /field/CryoPit-data \
  export --owner local --output /transfer/field-day.zip
```

On a central installation, `import --owner` is mandatory. It is the trusted,
stable institutional identity that will own the imported pits. The importer does
not trust an owner requested by the bundle itself. Run a verified backup and a
`--dry-run` before a real import. See [MERGING.md](MERGING.md).
