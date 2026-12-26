# Files and folders

Everything CryoPit saves is in one folder, **CryoPit-data**, in your home
folder unless you chose another place:

```text
CryoPit-data/
├── cryopit.db      every pit, in one database
└── exports/        one folder per pit
```

## A pit's folder

It is named by campaign, Pit ID and date:

```text
WY2026_GM120260210_20260210/
├── csv/            seven data files
├── figures/        the profile, as PNG and PDF
└── uploads/        photographs and the scanned sheet
```

| Data file | Holds |
|---|---|
| `siteDetails` | Place, people, weather, ground, instruments, notes |
| `temperature` | Temperatures by height |
| `density` | Your density cuts, as measured |
| `density_gap_filled` | Density at every depth, bulk density and SWE ([how](DENSITY.md)) |
| `LWC` | Permittivity and liquid water content ([how](LWC.md)) |
| `stratigraphy` | The layers |
| `SSA` | Specific surface area and its calibration |

The files follow SnowEx's layout and open in Excel, Numbers and LibreOffice.
Lines that start with `#` describe the pit, and the last of them names the
columns, as in SnowEx's own files. The table comes after them. `-9999` means
there is no value.

## The backup folder

This is what [Back up](BACKUP_RESTORE.md) keeps on the drive or in the cloud folder
you chose:

```text
CryoPit backup/
├── Read me.txt
├── Ana's laptop/       one folder per computer
│   ├── pits.json       a list of what is in it
│   └── WY2026_….zip    one ZIP per pit
└── Ben's laptop/
```

## A pit's ZIP

**Download**, **Send a copy** and the backup all make the same ZIP: everything in the
pit's folder, and one file more.

```text
WY2026_RIDGE20260210_20260210.zip
├── cryopit.json        the pit as CryoPit knows it, with its history
├── csv/
├── figures/
└── uploads/            the photographs
```

With `cryopit.json` in it, CryoPit can add the pit on another computer
([how](MERGING.md#by-email)). For your analysis you do not need it.

**Send a copy** puts these ZIPs together in one file, such as
`Ben's laptop 3 pits 2026-02-12.zip`.

## Good to know

- **Open and copy these files freely, but change a pit in CryoPit.** The next
  archive writes `csv` and `figures` again, over anything you edited there.
- **Do not rename, move or delete a pit's folder.** If you correct the campaign,
  date or Pit ID in CryoPit, it renames the folder for you, photographs
  included. To delete a pit, use **Delete Pit** at the end of its form.
- **A folder is gone?** Put it back. If you cannot, open the pit and press **Archive
  Changes**: CryoPit makes the folder again. Its photographs come back from [your
  backup](BACKUP_RESTORE.md): press **Restore** on Home.
- **Keep files of your own somewhere else.** A file that you put in a pit's folder
  is not part of the pit, and not in its backup.
- **Download** gives you the same files as a ZIP. It does not archive the pit. Before you
  archive, the ZIP is called a draft, and CryoPit cannot add it anywhere.
- **Needs attention** on Home lists a pit whose archive was interrupted, by a
  power cut for example. Press **Recover** to finish it.
- **Keep the CryoPit-data folder out of iCloud, OneDrive, Dropbox and Google
  Drive.** Syncing can damage the database. Choose one of them for your backup
  instead.
