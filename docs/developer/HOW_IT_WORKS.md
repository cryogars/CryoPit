# How CryoPit works inside

## Checks

The form and the server apply the same blocking rules in the same words
(`repository.py`; `80_layer_density.js`). The server does not trust the form. It
also refuses what no field can hold: numbers sent as text, NaN, control
characters, over-long text (`text_limits.py`), and choices the form does not
offer. `/api/profile` checks types only, because it draws unfinished pits.

Rows with no reading are dropped after validation (`drop_unmeasured_rows`), so a
refusal still names what was sent.

## Archiving

The folder name comes from campaign, Pit ID and date, with only letters, digits,
`-` and `_`, and capitals ignored. `sites.export_folder` records the name in use.

- **First archive:** the folder is built in `exports/.staging/`, moved into
  place, then recorded.
- **Archive again:** `csv/` and `figures/` are replaced and `uploads/` is left
  alone. If the name changed, the new one goes in `sites.pending_export_folder`,
  the whole folder is renamed, and then the record is updated.
- A pending name means the work was interrupted. The pit is listed under **Needs
  attention**, and recovery looks at which folder exists before going on. It
  never guesses when both do.
- When neither does, someone moved or deleted the folder. It is made again: all
  that is in it comes from the database, but for the photographs, which are marked
  as missing.

## Revisions

Every archive adds a row to `site_revisions`, naming the revision it was edited
from. **Archive Changes** sends the revision the form opened
(`base_revision_id`). If the pit was archived elsewhere since, with other
content, nothing is saved until the user agrees to replace it.

A new pit's form chooses the `site_id` itself (`new_site_id`), before it first
sends the pit. When the answer gets lost and the form sends it again, the server
knows it is the same pit.

## Photographs

1. The bytes of a chosen photo are kept in the browser (IndexedDB), with an id and a
   SHA-256. Not the file: it may be on a camera's card, and Safari cannot send a file
   that comes out of IndexedDB.
2. Archive sends the list of photos to expect (`attachment_uploads`), then each
   photo. Its id, size and SHA-256 say which one it is; its name is only shown.
3. The server writes it to `.attachment-staging/`, moves it into `uploads/` and
   records it, with a journal at each step. A crash is finished or undone at the
   next start.
4. The browser deletes its copy once the server confirms.

`/api/attachment/<site_id>/<attachment_id>` returns a stored file to its owner;
with `?small`, a 320-pixel JPEG made on request and never stored. A browser that
will not store photos keeps them in the page instead.

The type is read from the file's first bytes, not its name. HEIC becomes JPEG at
quality 95 with no chroma subsampling, or is stored as it is if `pillow-heif` is
missing. A photo is a duplicate when its bytes, pit, category and layer match.
Files the database does not know are left out of every copy;
`POST /api/attachments/<site_id>/reconcile` moves them to `.attachment-orphans/`.

- **A file that is gone** is marked `missing` by `check_files()`: when CryoPit starts,
  and when the pit is opened or archived. Home and the pit say so, and a backup that
  has the file offers it. The mark goes when the file is back.
- **A photo that is deleted** waits in `.attachment-trash/` until the database has
  forgotten it. Its row in `attachment_uploads` stays, as `cancelled` and with the
  file's fingerprint, so that adding another laptop's copy of the pit does not bring
  the photo back (`transfer.deleted_photos()`). When another tab still has it waiting,
  the archive goes on without it.

### A layer's photographs

They are filed by the layer's depths, not its number, because numbers change when a
layer is inserted. Depths get corrected, though, and the photographs go along:

- **In the form** each row of Stratigraphy remembers under which depths its photographs
  are (`data-at`, `83_layer_photos.js`), also while it is typed into, sorted, pasted
  over or restored from a draft. Archive sends `photo_moves`: which layer has other
  depths now, since which revision. Sent twice, or after the pit was archived elsewhere,
  it does nothing the second time.
- **Between computers** there is no such list (`layer_photos.followed()`). The pit's
  versions say which layer became which. They are compared where their layers meet, for
  the way that changes least: a corrected depth moved such a place, a split layer has one
  more. Where they do not say it, a photograph that both have does, and the others of its
  layer go along. What nothing says stays under its old depth, visible in Attachments.
- **The files follow the database.** `check_files()` finds a file that is not where its
  row says elsewhere in `uploads/`, by its fingerprint, and puts it there. So a crash
  between the two needs no journal, and a photo moved by hand comes back too. One that
  is on two layers is copied from the other.

## Deleting

A deleted pit's rows move to `deleted_pits` and its folder to
`exports/.deleted/<site_id>/` for 30 days. The database is committed first; a
crash between the two is finished at the next start.

## Locks

Archiving, photos, backups and transfers share `exports/.locks/storage.lock`.
Backups, transfers and restores also lock `.cryopit-maintenance` in the data
folder while the data must stand still. The server then keeps changes waiting,
and refuses them after 15 seconds. The lock counts, not the file: the system
releases a lock when its program ends, so a killed backup blocks nothing. A
running CryoPit holds `.cryopit-running` in the same way, so a restore can tell
that it is open.

They copy into `.cryopit-copy-…` beside the data, then rename. A server backup takes
every file there before it asks for the locks, as a hard link where the disk can, and
again only what changed by then: with 3,000 pits, changes wait 3 seconds, not 15. A
restore moves everything or, when one move fails, nothing. What a command run as root
wrote then goes to the account that has the data folder (`give_to_its_account()`).

## Pits as files

A pit's ZIP is its folder and `cryopit.json`: the revisions, the list of photographs and
a SHA-256 of every file. **Send a copy**, the backup folder and the command all write it
with `transfer.create_transfer()`, and all read it with `import_transfer()`, one pit at a
time.

- **Sending** (`send.py`) puts the ZIPs of several pits in one file, as they are. What went
  is noted in `sent_pits` as a mark of its revision and photographs, once the browser took
  the file or shared it. While the mark fits, the pit is not ticked. A pit that went without
  its photographs has another mark, and is.
- **Adding** (`receive.py`) takes that file, a pit's own ZIP, a computer's folder from
  **CryoPit backup**, or what Safari made of them when it unpacked. The page sends it in
  pieces, each a request of its own, so no proxy has to allow a large one.
- **A newer version** is taken when it continues the one here. Rows are rebuilt from the
  revision and checked again, never copied: row numbers mean nothing in another
  database. When only the pit here changed, just new photographs are taken.
- **Changed on both sides** (`both`), someone has to say which counts, whatever the clocks
  say. `differences.py` lists what differs. The choice becomes a revision that continues
  both, so the next copy from either computer knows it. The same typed twice is no choice.
- **Work in progress** is in `exports/.transfer-staging/`, where **Recover** on Home finds
  the photographs of an import that was cut off. What no pit waits for is cleared at the
  next start. The record of each import is in
  `transfer_imports` and `transfer_import_items`.

## Backup folder

`backup_folder.py` keeps a copy of every pit where the user chose. Each computer
writes only in its own folder there, which `pits.json` marks with a random id; the
id, the place, the switch and what is already copied are in `backup.json` in the data
folder.

- **One file per pit**, its ZIP, so a change copies one pit.
  A pit is copied again when its fingerprint changes: its revision, its
  photographs, its folder name. One that could not be copied is tried again when
  anything is saved, or after 5 minutes. Until its own copy is made, a pit does not
  count as backed up (`_to_copy()`).
- **A photograph whose file is gone** is left out, and the rest of its pit is copied.
  But a copy that still has the photograph is never replaced by one without it: it
  waits until the photograph is restored or deleted (`create_transfer(replaces=)`).
- **One thread** does the work. It looks every 3 seconds at which drives are there
  and at least once a minute at the rest. Requests read its last status and leave
  word (`/api/backup`), so none waits for a drive.
- **With Back up automatically off** (`automatic()`) a round only looks (`_only_look()`):
  nothing is written at the place, not even a folder. It copies when someone asked, by
  choosing a place or with **Back up now** (`_asked`), and what went wrong then stays
  until they ask again. Turned off while it copies, it stops after the pit it is at,
  unless someone asked for that copy.
- **A file gets its name when it is whole**, flushed to the drive and read back.
  The ZIPs count, not the index: lines it lacks are read from the ZIPs, so a drive
  can come out at any moment.
- **Nothing newer is lost.** A folder holding a revision unknown here, as after an
  older backup was restored, is left alone. The computer starts another beside it
  and is offered the pits of the first.
- **Adding** compares each line of the other folders with the pits here
  (`transfer.compare()`) and imports what is new, one pit at a time. A pit in
  several folders is offered once: its latest version, from this computer's own
  backup if that has it, or else from the computer it was recorded on.
- **Deleting** a pit for good notes it in `forgotten_pits`. Its copy goes, now or when
  the drive is back, and other computers' copies of it are not offered. Added again
  from a file, it takes the place of the old copy, and the note goes.

`backup_places.py` finds the drives and cloud folders. It opens nothing on them,
because a Mac asks the user before a program may. `backup_files.py` reads and
writes one computer's folder and trusts nothing it finds there.

Cloud folders need three things that drives do not:

- Two laptops can make **CryoPit backup** before either sees the other's, and the
  service then keeps both, one as **CryoPit backup (1)**. All of them are read (`TWIN`).
- The service can take a file off the disk. An index that cannot be read offline
  is waited for (`Unread`), never taken for missing.
- Google Drive's own folder takes no files. **My Drive** in it stands for it, and
  its shared drives are reached through **Another folder…** (`_google()`).

## Density

`density.py` is the authority. The live panel repeats its rules in JavaScript,
and tests hold the two to the same answers. Depth-grid averaging uses 1 cm cells
with extra edges at every sample's top and bottom and at the middle of every gap,
then joins equal neighbors that came about the same way.
