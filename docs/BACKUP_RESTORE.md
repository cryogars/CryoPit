# Backup and restore

A backup is a second copy of your pits in another place, for the day a laptop is
lost, broken or replaced.

## How it works

You choose a place once: a USB drive or a cloud folder. CryoPit makes a folder
there called **CryoPit backup** and copies every pit into it by itself. When you
change a pit, it copies that pit again.

```text
KINGSTON                    the USB drive
└── CryoPit backup          the folder CryoPit makes
    ├── Ana's laptop        a folder for each laptop
    │   ├── WY2027_SKYWAY20261221_20261221.zip          a ZIP for each pit
    │   └── WY2027_COUNTYLINE20261221_20261221.zip
    └── Ben's laptop
        └── WY2027_PINEFLAT20261221_20261221.zip
```

Each ZIP is one whole pit: its measurements, CSV files, figures and photographs.
The CryoPit program and its database are not in there. They stay on the laptop.

Any laptop with CryoPit can add the pits in that folder to its own. This is how a
new laptop gets your pits back, and one way for
[several laptops to bring theirs together](MERGING.md). Nothing is added by itself:
Home, the page CryoPit opens on, shows what is there, and you press **Add**.

CryoPit finds a **CryoPit backup** folder by itself on any drive you plug in. It looks
nowhere else on the computer, only in the place you chose.

## Turn it on

Press **Back up** at the top right of Home and choose a place from the list.

- **In the field, use a USB drive.** It needs no internet. Plug it in, and it
  appears in the list.
- **iCloud Drive, OneDrive, Dropbox and Google Drive** appear when they are set up
  on the laptop. (Google Drive needs its app; its website alone is not enough.)
  They suit places with internet: the copies leave the laptop once it is online.
- **Another folder…** is for any other place, such as a folder your team shares
  or a shared drive in Google Drive. A folder on the laptop's own disk is lost
  with the laptop.

A Mac may ask whether **Terminal**, the window CryoPit runs in, may use the
place. Choose **Allow**.

**To turn it off,** choose **Off** in the same list. The copies stay where they are.

## Copy only when you press a button

Ana's USB drive has her music on it, too. She often plugs it in for that, and does not
want CryoPit to start copying. So in the file `.env` ([how](CONFIGURATION.md)) she adds
this line, and starts CryoPit again:

```text
CRYOPIT_AUTO_BACKUP=false
```

Now nothing on the drive changes when she plugs it in. At the end of a field day she
presses the backup button at the top right of Home, then **Back up now**.

Choosing a place still copies every pit there once. And Home still says how many pits
are not backed up.

## What the button says

| Button | Meaning |
|---|---|
| **Back up** | It is off. Press it to choose a place. |
| **Backing up** | Copying. Leave the drive in. |
| **✓ Backed up** | Every pit is there. You can take the drive out. |
| **2 pits not backed up** | The drive is not connected. Plug it in and they are copied. (With `CRYOPIT_AUTO_BACKUP=false`, press this, then **Back up now**.) |
| **Check backup**, or a dot in front | Something needs you. Press it to see what. |

If the drive comes out too early, or the power goes, nothing is damaged. CryoPit
carries on when the drive is back.

## Get your pits back

1. Install CryoPit on the new computer and start it.
2. Plug in the drive. In a few seconds Home shows the old computer's name and how
   many pits it has. If you used a cloud folder, press **Back up** and choose that
   folder; the pits are listed under it.
3. Press **Add**.

The pits come back as they were, with their photographs and history. A pit that
is already on the computer is replaced only by a newer version of itself.

If a pit or a photograph goes missing on the same computer, Home offers it from
the backup in the same way.

## Good to know

- **To send someone your pits,** you do not need this folder: press **Send a copy** on
  Home ([how](MERGING.md#by-email)).
- **Several computers can share one drive or folder.** Each has a folder of its
  own in **CryoPit backup**, and [can add the others' pits](MERGING.md).
- **A copy on a server as well?** **CryoPit backup** is an ordinary folder. Choose a place
  for it with **Another folder…** and copy it over SSH, by hand or every night. Only what
  is new goes over (on Windows, `scp -r` copies all of it):

  ```bash
  rsync -a ~/Backups/"CryoPit backup" SERVER:pits/
  ```

  To get the pits back, copy the folder from the server to the computer. Then press
  **Add from file** on Home, open the laptop's folder in it, and choose all the ZIPs.
- **A ZIP opens on any computer,** with or without CryoPit. Copy it elsewhere to
  work with it, and leave the folder as it is. **Add from file** on Home takes one, too.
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
