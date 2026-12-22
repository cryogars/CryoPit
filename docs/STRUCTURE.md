# Where CryoPit puts things

The layout of the export root, and how a pit remains recoverable when its
campaign, date, or Pit ID is corrected.

## One readable folder per pit

```text
exports/
└── WY2026_GM120260210_20260210/
    ├── csv/
    │   ├── ..._siteDetails_v01_0.csv
    │   ├── ..._temperature_v01_0.csv
    │   ├── ..._density_v01_0.csv
    │   ├── ..._density_gap_filled_v01_0.csv
    │   ├── ..._LWC_v01_0.csv
    │   ├── ..._stratigraphy_v01_0.csv
    │   └── ..._SSA_v01_0.csv
    ├── figures/
    │   ├── ..._profile_v01_0.pdf
    │   └── ..._profile_v01_0.png
    ├── uploads/
    │   ├── sheet/
    │   ├── pitwall/
    │   └── stratigraphy/
    │       ├── 100-062cm/
    │       └── 062-045cm/
    └── .cryopit-archive.json
```

The `exports/` folder in the data folder (`CRYOPIT_DATA_DIR`) is the root for everything. CryoPit
also maintains private `.staging/` and `.locks/` directories beneath that root;
they are implementation details used to publish complete folders and serialize
archive operations.

A deleted pit's folder waits in `.deleted/<site_id>/` for 30 days, while the
pit is in Recently Deleted (its database rows wait in the `deleted_pits`
table), and returns to its own name on Restore. CryoPit commits the database
first and moves the folder second; a crash between the two is finished when
CryoPit next starts. Backups include `.deleted/`.

## Recorded location versus desired name

The friendly name is derived from `{campaign}_{pitID}_{date}`. The database,
however, records the current authoritative name in `sites.export_folder`.

The name keeps only letters, digits, `-` and `_`, and CryoPit ignores capitals
in it on every system, as macOS and Windows disks do. Archive refuses a Pit ID
whose folder another pit already has, such as `Pit_1` beside `Pit 1` or `RIDGE`
beside `Ridge` on the same date, before anything is saved.

On a first archive, CryoPit builds a complete folder privately, publishes it,
then records it as complete. On a re-archive it compares:

```text
recorded: sites.export_folder
wanted:   name derived from the edited form
```

If they differ, CryoPit records the wanted name in
`sites.pending_export_folder`, renames the **entire existing pit directory**, and
then finalizes the recorded location. The `uploads/` tree therefore moves with
the pit; photographs are not stranded when campaign, date, or Pit ID changes.

A pending value means an operation was interrupted. Such pits are left out of
the pit list and shown on Home under **Needs attention**. Recovery checks
which of the recorded and desired folders actually exists before continuing; it
never guesses when both or neither exists.

The pit list (`/api/pits`) is owner-scoped at the repository layer. Its one
query searches Pit ID, site, location, campaign, date, recorder, and normalized
observers, ignoring letter case in every alphabet ("émilie" finds "Émilie"),
and it returns pages of 50, campaign by campaign: the campaign with the newest
pit first, and newest observation first within each. Attachment-status counts
are calculated from the server manifest and attachment rows, not inferred from
the filesystem.

The Home page (called the workspace in the code) is the initial application
view and the one place to find a pit: a search field over the pit list,
grouped by campaign, which fetches the next page as its end comes into view.
`/api/workspace` adds what needs attention (interrupted archives, missing
attachment files), and the browser adds its own IndexedDB photo outbox. Home
and the field form remain in one assembled page, so opening a pit and coming
back keeps the search, the place in the list, the form state, and local
photo-queue contexts. Inside a pit, the sidebar lists only its sections.

## Data, figures, and photographs

| path | meaning | regenerable? |
|---|---|---|
| `csv/` | seven SnowEx-style exports | yes |
| `figures/` | profile PNG and vector PDF | yes |
| `uploads/` | sheet scans and field photographs | **no** |

During a normal re-archive, CryoPit replaces `csv/` and `figures/` from staged
output and leaves `uploads/` untouched.

Attachment writes have their own hidden recovery areas inside the stable pit
folder:

```text
.attachment-staging/   complete files awaiting publication
.attachment-trash/     files awaiting database deletion finalization
.attachment-orphans/   quarantined files that had no attachment row
```

These directories are implementation/recovery state and are not included in a
normal Download. Completed attachment files remain under `uploads/`. Startup
finishes journaled publication/deletion operations; an explicit full
reconciliation additionally scans for missing and orphan files.

Before pending browser photographs enter `uploads/`, their metadata lives in
SQLite `attachment_uploads`. That table records the expected queue UUID and its
pending/stored/cancelled state; the actual pending bytes remain in the
originating browser's IndexedDB outbox. A completed row links to `attachments`,
which identifies the file now stored under the recorded pit folder.

Do not delete the whole recorded pit folder merely because its generated output
can be recreated. The folder may contain irreplaceable photographs. If the
entire recorded folder is missing, CryoPit reports a storage-integrity problem
instead of silently creating a new empty folder that would conceal the loss.
Restore the directory from backup, then use **Needs attention** on Home or
**Archive Changes**.

## Why stratigraphy photographs use depth folders

`062-045cm` describes the measured interval and remains meaningful when layers
are inserted or split. `layer2` would not: ordinals shift whenever the
stratigraphy changes. Database `layer_id` values are also unsuitable because
form-derived layer rows are rebuilt on re-archive.

## File names

Each generated file repeats campaign, Pit ID, and date so that a loose file is
still identifiable:

```text
WY2026_GM120260210_20260210_density_v01_0.csv
WY2026_GM120260210_20260210_pitwall_01.jpg
```

Existing uploaded photographs retain the name assigned when they were stored;
the parent pit directory is what moves when identity metadata changes.

## What Download gives you

Download builds a ZIP from the current form: seven CSVs, both profile formats,
and any already-uploaded photographs belonging to the loaded `site_id`. It does
not create or update a database record or server export folder.

See [PHOTOGRAPHS.md](PHOTOGRAPHS.md) for image handling and
[MERGING.md](MERGING.md) for combining field deployments.

## Revision and field-transfer state

CryoPit stores revision identities and transfer audit state in SQLite rather than
embedding local integer database keys in transfer bundles:

```text
app_metadata.installation_id       persistent UUID for this CryoPit installation
sites.current_revision_id          accepted scientific revision tip
site_revisions                     append-only canonical JSON revision history
transfer_imports                   bundle-level audit record
transfer_import_items              per-pit import result
```

One-way field imports use two private export-root areas:

```text
.transfer-staging/<bundle_id>/<site_id>/
    complete pit folder being prepared for publication

.transfer-conflicts/<bundle_id>/<site_id>/
    small record.json + conflict.json review package
```

The original verified transfer ZIP remains the authoritative source of large
attachment bytes for a conflict. These private directories are not ordinary pit
archives and are excluded from pit downloads. A real import also creates the
existing `.cryopit-maintenance` marker and holds `.locks/storage.lock`, so
readiness fails and live storage writes cannot race the import.

See [MERGING.md](MERGING.md) for the one-way transfer protocol.
