# Backup and restore

A backup is a second copy of your pits in another place, for the day a laptop is
lost, broken or replaced.

## Turn it on

Press **Back up** at the top right of Home and choose a place. You do this once.
CryoPit then keeps a copy of every pit there, photographs included, and copies a
pit again whenever you change it.

- **In the field, use a USB drive.** It needs no internet.
- **iCloud Drive, OneDrive, Dropbox and Google Drive** suit places with internet.
  The copies leave the laptop once it is online.
- **Another folder…** is for any other place, such as a folder your team shares.
  A folder on the laptop's own disk is lost with the laptop.

A Mac may ask whether **Terminal**, the window CryoPit runs in, may use the
drive. Choose **Allow**.

## What the button says

| Button | Meaning |
|---|---|
| **Back up** | It is off. Press it to choose a place. |
| **Backing up** | Copying. Leave the drive in. |
| **✓ Backed up** | Every pit is there. You can take the drive out. |
| **2 pits not backed up** | The drive is not connected. Plug it in and they are copied. |
| The same with a dot in front | Something needs you. Press it to see what. |

If the drive comes out too early, or the power goes, nothing is damaged. CryoPit
carries on when the drive is back.

## Get your pits back

1. Install CryoPit on the new computer and start it.
2. Plug in the drive. Home shows the old computer's name and how many pits it
   has. If you used a cloud folder, press **Back up** and choose that folder; the
   pits are listed under it.
3. Press **Add**.

The pits come back as they were, with their photographs and history. A pit that
is already on the computer is replaced only by a newer version of itself.

If a pit or a photograph goes missing on the same computer, Home offers it from
the backup in the same way.

## Good to know

- **Several computers can share one drive or folder.** Each has a folder of its
  own in **CryoPit backup**, and [can add the others' pits](MERGING.md).
- **Each file is a ZIP of one pit** and opens on any computer, with or without
  CryoPit. Copy a ZIP elsewhere to work with it, and leave the folder as it is.
- **A pit you delete** keeps its copy while it is in Recently Deleted. Then the
  copy goes too.
- **Keep the CryoPit-data folder itself out of cloud folders.** Syncing can damage
  the database. The backup folder is made for it.

## One ZIP of everything

For anyone who wants all of CryoPit's data in one file. It takes a few commands. On
a server it is [the way to back up](DEPLOYMENT.md#backups).

**Open a terminal in the CryoPit folder.**

- Mac: open the Terminal app, type `cd ` with a space after it, drag the CryoPit
  folder into the window, and press Return.
- Windows: open the CryoPit folder, click the address bar, type `powershell`, and
  press Enter. Type `.\.venv\Scripts\python` in place of `.venv/bin/python` below.

**Make it.** The ZIP goes to `CryoPit-data/backups`, and is checked:

```bash
.venv/bin/python -m cryopit.ops backup
```

**Bring it back.** Close CryoPit first. What you have now is kept beside it, with
`.pre-restore-` and the time in its name:

```bash
.venv/bin/python -m cryopit.ops restore ~/CryoPit-data/backups/cryopit-DATE.zip --force
```

`--force` means "yes, replace what is there". Leave it out on a computer with no
pits yet. If it says `NOT DONE`, nothing has changed: do what it says and try
again.
