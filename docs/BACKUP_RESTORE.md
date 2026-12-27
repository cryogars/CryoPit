# Backup and restore

A backup is a second copy of your pits in another place, for the day a laptop is
lost, broken or replaced.

## How it works

1. **Choose a place, once.** Press **Back up** at the top right of Home, the list of your
   pits, and choose a USB drive or a cloud folder. CryoPit copies every pit there.
2. **Archive pits as usual.** Each one is copied within seconds, and again when you
   change it.
3. **Is the drive out?** Home says how many pits are waiting: **1 pit not backed up**.
   Plug it in, and CryoPit catches up. When it says **✓ Backed up**, you can take it out.
4. **Plug the drive into another laptop.** Home there shows which pits are new. Press
   **Add**, and both laptops have them. A new laptop gets your pits back the same way.
5. **Was a pit changed on both laptops?** CryoPit shows what differs and asks which one
   counts.

This is what is on the drive:

```text
KINGSTON                    the USB drive
└── CryoPit backup          the folder CryoPit makes
    ├── Ana's laptop        a folder for each laptop
    │   ├── WY2027_SKYWAY20261221_20261221.zip          a ZIP for each pit
    │   └── WY2027_COUNTYLINE20261221_20261221.zip
    └── Ben's laptop
        └── WY2027_PINEFLAT20261221_20261221.zip
```

**Each ZIP is one whole pit:** all that the database holds about it, with its history, and
its CSV files, figures and photographs. The database file itself is not copied, and you do
not need it. **Add** writes the pits into the database of the computer you press it on.
This is also how [several laptops bring their pits together](MERGING.md).

CryoPit finds a **CryoPit backup** folder by itself on any drive you plug in. It looks
nowhere else on the computer, only in the place you chose.

## Copy only when you press a button

Ana's USB drive has her music on it, too. When she plugs it in for that, she does not want
CryoPit to start copying. So she turns **Back up automatically** off:

1. **Choose a place, once,** as above. CryoPit copies every pit there.
2. **Turn the switch off.** It is under the list of places. Now there is a button at the
   top right: **Back up now**.
3. **Archive pits as usual.** The button at the top right of Home counts those that are
   not copied yet: **3 pits not backed up**.
4. **Plug the drive in for anything you like.** CryoPit changes nothing on it.
5. **Back up when you want to.** Press that button, then **Back up now**. When it says
   **✓ Backed up**, you can take the drive out.

Turn the switch on again, and CryoPit copies what was waiting. Other laptops' pits are
offered on Home either way.

## Which place to choose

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

**To change the place,** choose another one in the same list. CryoPit copies every pit
there, and from then on keeps only that place up to date. The copies in the old place
stay where they are.

**To turn the backup off,** choose **Off** in the same list. The copies stay, too.

## What the button says

| Button | Meaning |
|---|---|
| **Back up** | It is off. Press it to choose a place. |
| **Backing up** | Copying. Leave the drive in. |
| **✓ Backed up** | Every pit is there. You can take the drive out. |
| **2 pits not backed up** | The drive is not connected. Plug it in and they are copied. (With **Back up automatically** off, press this, then **Back up now**.) |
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

**Bring it back.** Close CryoPit first. What you have now is kept, and the command
says where:

```bash
.venv/bin/python -m cryopit.ops restore ~/CryoPit-data/backups/cryopit-DATE.zip --force
```

`--force` means "yes, replace what is there". Leave it out on a computer with no
pits yet. If it says `NOT DONE`, nothing has changed: do what it says and try
again.
