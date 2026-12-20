# Combining field laptops

Each field laptop runs its own CryoPit. To bring their pits together in one
central CryoPit, export a transfer file on each laptop and import it on the
central computer. Each pit arrives with its revisions, photos and files.
Nothing goes back to the laptops.

```text
laptop A ─┐
laptop B ─┼─ transfer files (.zip) ─→ central CryoPit
laptop C ─┘
```

Run the commands in a terminal, in the CryoPit folder; on a server, as the
account that runs CryoPit. On Windows, type `.venv\Scripts\python` where they
say `.venv/bin/python`, and close CryoPit first. On macOS and Linux it can
stay open: it holds off archiving while a transfer runs.

## 1. Export, on each laptop

```bash
.venv/bin/python -m cryopit.transfer export --output ~/Desktop/laptop-A.zip
```

This puts every pit on the laptop in one file, except those in Recently
Deleted. If a pit is not ready to move, because its last archive was
interrupted or a photo file is missing, export stops and says which. Open
CryoPit, deal with it under **Needs attention** on Home, and export again.

Copy the file to the central computer, on a USB drive for example.

## 2. Import, on the central computer

Back up first (**Back up CryoPit**). Then see what the import would do, which
changes nothing:

```bash
.venv/bin/python -m cryopit.transfer import ~/Desktop/laptop-A.zip --owner local --dry-run
```

and import:

```bash
.venv/bin/python -m cryopit.transfer import ~/Desktop/laptop-A.zip --owner local
```

`--owner` is who the pits belong to here: `local`, unless `CRYOPIT_DEV_USER`
names someone else. Behind institutional sign-in, it is the sign-in identity
of the person whose pits these are. Pits imported for another owner do not
appear in the list.

Each pit is listed with what happens to it:

| Result | Meaning |
|---|---|
| `new` | not here yet: added |
| `fast_forward` | here, and edited since on the laptop: updated |
| `attachments` | here, with photos the laptop added: photos added |
| `already` | here as it is: nothing to do |
| `resume` | an earlier import of it was interrupted: finished |
| `conflict` | left as it is here: see below |

After a real import, the pits added or updated read `imported`. One that
fails reads `error`, with the reason: fix it and import the same file again.
Importing a file twice is always safe.

## Conflicts

A conflict never changes what is here. The usual ones:

| The import says | Do this |
|---|---|
| Pit changed independently on the field and central installations | It was edited in both places since it was last imported. Compare the two and make the changes in the central one. |
| Pit ID '…' is already used | A different pit here has that Pit ID. Give one of them another, then import again. |
| … is in Recently Deleted here | Restore it, or delete it for good, then import again. |
| Destination folder '…' is already occupied | Move that folder out of `exports`, then import again. |

The laptop's version of each pit that conflicted or failed is kept for review
in `exports/.transfer-conflicts/`.

## Good to know

- Photos still queued in a browser are not in the file. Upload them before
  exporting; otherwise the central CryoPit lists them as expected but missing.
- Deleting a pit or a photo on a laptop does not delete it centrally.
- Keep each laptop's data until its pits are in the central CryoPit and
  that has been backed up.
- A transfer file is checked for damage, not signed: move it by a route you
  trust.
- To export some pits only, add `--site-id <id>` for each; a pit's id is in
  the `.cryopit-archive.json` in its folder.
- `--report result.json` keeps a record of an import.
- A backup restores one CryoPit as a whole ([BACKUP_RESTORE.md](BACKUP_RESTORE.md));
  a transfer moves pits from one CryoPit to another.

## How it works

Every pit has a permanent ID (`site_id`) and a chain of revisions, each
naming the one it was edited from. The import takes a laptop's revision only
when it continues the central one; if both were edited since they parted,
that is a conflict, whatever the timestamps say. Each revision is checked
against the current rules and rebuilt in the central database, never copied
row by row: a database's own row numbers (layers, observers, photos) mean
nothing in another. Each import is recorded in the `transfer_imports` and
`transfer_import_items` tables.
