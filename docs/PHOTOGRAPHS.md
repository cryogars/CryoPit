# Photographs

What happens to a photograph between the camera and the pit's folder.

| | |
|---|---|
| **Accepted** | JPEG, PNG, WebP and HEIC; PDF for the pit sheet only |
| **Resolution** | untouched: what the camera shot is what is stored |
| **HEIC** | converted to JPEG, with the same pixels |
| **JPEG, PNG, WebP** | stored exactly as uploaded |
| **Size** | 10 MB a file by default (`CRYOPIT_ATTACHMENT_MAX_MB`) |
| **Per pit** | 3 sheet images or 1 PDF, 6 pit-wall photos, 20 per stratigraphy layer, 150 in all |

## Full resolution

A 4032 × 3024 photograph is stored as 4032 × 3024. That is what matters for a
crystal card; a DPI tag only says how large to print it. Re-encoding or
shrinking a field photograph can lose detail needed later, so CryoPit stores
JPEG, PNG and WebP files as they arrive.

## HEIC

iPhones shoot HEIC, which much software outside Apple's still cannot open.
CryoPit converts it to JPEG on upload, keeping every pixel (quality 95, no
chroma subsampling), so the archive opens anywhere. If the server lacks the
`pillow-heif` library, the HEIC is stored as it arrived rather than refused.
One conversion runs at a time (`CRYOPIT_HEIC_CONCURRENCY`); raise it only
after measuring real iPhone photos on the server.

Uploading straight from an iPhone in Safari usually sends a JPEG already; a
real HEIC tends to arrive when photos are copied to a laptop first. Either
works. To avoid HEIC altogether: **Settings → Camera → Formats → Most
Compatible**.

## Checked by content

CryoPit identifies a file by its first bytes, not its name: a JPEG begins
`FF D8 FF`, a PNG `89 50 4E 47`, and a HEIC carries an `ftyp` box naming an
image brand (`heic`, `heix`, `mif1` and the rest of the HEIF family). Renaming
`notes.txt` to `photo.jpg` does not get it in.

## No duplicates

A photograph is the same one when it has the same bytes (by SHA-256), pit,
category and, for stratigraphy, layer. Adding it again is skipped, and §11
says where it already is: "1 skipped (already on 100-062cm)". The same wide
shot on two layers is two photographs, on purpose.

Anything that changes the bytes makes a new photograph, even if it looks the
same: re-exporting, stripping EXIF, another JPEG quality. Two computers with
different library versions may also convert one HEIC slightly differently,
so across laptops a duplicate check is a good hint, not a guarantee.

## Where they are kept

In the pit's folder, never in the database, and renamed to the pit's
convention (`WY2026_GM1_20260210_pitwall_01.jpg`), so a photograph found
loose on a USB stick still names its pit:

```text
exports/WY2026_GM1_20260210/uploads/
├── sheet/
├── pitwall/
└── stratigraphy/
    ├── 100-062cm/          named by the depth interval shown
    └── 062-045cm/
```

Stratigraphy photographs are filed by depth interval, not layer number,
because a layer's number changes when one is inserted above it.

**Photographs cannot be regenerated.** The CSVs and the figure can be made
again from the database; a photograph cannot. Back up
([BACKUP_RESTORE.md](BACKUP_RESTORE.md)).

## Before they reach the server

A chosen photograph is first kept in the browser (IndexedDB), with its
category, layer, name, size and checksum, and only then sent. If sending
fails, it stays and is marked **failed**, and Archive tries again; if the
browser closes mid-upload, the next visit queues it again. CryoPit asks the
browser to keep this storage, shows a status only while a photo is waiting
or something is wrong, and deletes its copy only once the server confirms
the photograph is stored. **New pit** says how many queued photographs it
would discard, and asks first.

Archive also tells the server which photographs to expect. So if the
browser's copy is lost, or the pit is opened on another device, §11 shows
the photograph as **expected · unavailable here**: choose the file again, or
cancel it. A photograph is cancelled only by doing so; a browser that simply
lacks it does not cancel it.

## How the server stays consistent

A photograph is written to a staging file first, then moved into `uploads/`
and recorded, with a journal at each step, so a crash or a lost response
mid-upload is finished or undone on the next start or upload, never left
half-done; sending it again is safe. Deleting one moves it aside first, the
same way. A full check also finds files that went missing (so the same
photograph can be sent again) and files the database does not know of,
which it moves to `.attachment-orphans/` rather than deleting. Downloads
include only recorded photographs.

## The profile figure is not a photograph

The `..._profile_v01_0.png` in each pit folder is drawn from the
measurements, and can be drawn again. It is 150 DPI by default
(`CRYOPIT_FIGURE_DPI`, 72–300) on a canvas from 9 × 7.2 inches up to 12 × 24,
depending on the pit; the on-screen preview is always 150 DPI. The PDF beside
it is vector, so it scales to any size. More in [PLOTS.md](PLOTS.md).
