# Files and folders

Everything CryoPit saves is in one folder, **CryoPit-data**, in your home
folder unless you chose another place:

```text
CryoPit-data/
├── cryopit.db      every pit, in one database
├── exports/        one folder per pit
└── backups/        what Back up CryoPit makes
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

## Good to know

- **Open and copy these files freely, but change a pit in CryoPit.** The next
  archive writes `csv` and `figures` again, over anything you edited there.
- **Do not rename, move or delete a pit's folder.** If you correct the campaign,
  date or Pit ID in CryoPit, it renames the folder for you, photographs
  included. To delete a pit, use **Delete Pit** at the end of its form.
- **Download** gives you the same files as a ZIP. It does not archive the pit.
- **Needs attention** on Home lists a pit whose archive was interrupted, by a
  power cut for example. Press **Recover** to finish it.
- **Keep the CryoPit-data folder out of iCloud, OneDrive, Dropbox and Google
  Drive.** Syncing can damage the database. Copy backups there instead.
