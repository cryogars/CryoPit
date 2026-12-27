# ❄ CryoPit

CryoPit is a snow-pit data logger. Enter your measurements, and it checks your entries, calculates bulk density and snow water equivalent (SWE), draws the snow profile, and saves everything as files that open in Excel. It works in the field without an internet connection. The initial installation requires an internet connection.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/cryopit-dark.gif">
  <img src="docs/images/cryopit-light.gif" alt="A new pit in CryoPit: the densities are typed in, SWE shows at once, the snow profile is drawn, and the pit is archived.">
</picture>

It was built by the [CryoGARS research group](https://www.cryogars.com/) in the Department of Geosciences at
Boise State University.

## Getting Started

You need a Mac, Windows or Linux computer, and an internet connection while you set it up.
After that, CryoPit works without an internet connection.

**1. Download.** Get the ZIP for your computer from the
[latest release](https://github.com/cryogars/CryoPit/releases/latest). Unzip it
somewhere safe on your computer. Keep it out of iCloud, OneDrive and Dropbox. On many Windows computers, Desktop and Documents are in OneDrive.

**2. Install Python if you don't already have it,** from
[python.org/downloads](https://www.python.org/downloads/). Versions 3.11 to 3.14 work.

**3. Install CryoPit.** Open the CryoPit folder, then:

- **Mac:** double-click `install/macOS/Install CryoPit.command`
- **Windows:** double-click `install\Windows\Install CryoPit.bat`
- **Linux:** run `bash install/Linux/install.sh`

This puts a new file in the CryoPit folder: **Start CryoPit**.

**4. Start CryoPit.** Double-click `Start CryoPit`. It opens in your browser. A small
window opens too: leave it open while you work, and close it to stop CryoPit.
(Linux: `./start-cryopit.sh`)

**5. Turn on the backup.** Press **Back up** at the top right and choose a place: a
USB drive, or your iCloud, OneDrive, Dropbox or Google Drive. You do this once.
CryoPit then keeps a copy of every pit there by itself. That is on by default, and you
can [turn it off](docs/BACKUP_RESTORE.md#copy-only-when-you-press-a-button).

Next, read the **[field guide](docs/FIELD_GUIDE.md)**.

## Your data

Everything you record is in a folder called **CryoPit-data** in your home
folder, apart from the program. Installing, updating or deleting the program
does not touch it.

## If your computer will not open the installer

- **Mac says it cannot verify the file:** right-click it and choose **Open**. If
  there is no Open button or if it doesn't solve your problem, go to **System Settings → Privacy & Security**, scroll
  down, and press **Open Anyway**.
- **Mac says it could not be executed:** open Terminal, type `chmod +x ` with a
  space after it, drag the installer into the window, and press Return. Then
  double-click it again.
- **Windows says it protected your PC:** choose **More info**, then **Run
  anyway**.
- **CryoPit says SQLite must be updated** (Mac or Linux): do what the message
  says. Two versions of SQLite, the database CryoPit uses, have a fault that can
  freeze it.

## On a phone or tablet

CryoPit runs on a computer, and a phone on the same Wi-Fi can use it.

1. In the CryoPit folder, copy the file `.env.example` and name the copy `.env`.
   (These names start with a dot, so they may be hidden. On a Mac, press
   Shift-Command-Period to see them.)
2. Open `.env` in a text editor, add the line `CRYOPIT_HOST=0.0.0.0`, and save.
3. Start CryoPit. Its window shows the address to type on the phone. If the computer asks
   whether Python may accept connections, choose **Allow**.
4. On an iPhone or iPad, press **Share**, then **Add to Home Screen**, and open
   CryoPit from its icon from then on. Safari clears what a page has kept after
   seven days without use; CryoPit opened from the icon keeps it. The two do not
   share unfinished pits, so do not switch between them.

Anyone on that Wi-Fi can then see and change every pit, so use a network you
trust. You can also turn editing off ([Settings](docs/CONFIGURATION.md)). The backup is
turned on at the computer, not on the phone.

**No Wi-Fi in the field?** The phone and the computer need no internet, only a network
that both are on. A small travel router on a power bank makes one. Most travel routers are made for 0 to 40 °C, so keep yours warm in the backpack. See an example router: [https://mikrotik.com/product/RBmAPL-2nD](https://mikrotik.com/product/RBmAPL-2nD). A phone's own hotspot
works with some phones and carriers and not with others, so try it at home first. On
another network the computer has another address: archive what is on the phone before you
change, and add the icon again.

**Note**: I have not tested the router above, so use it at your own risk! I only kept it there because its tested ambient temperature is -30°C to 70°C.

## All the guides

| Recording pits | |
|---|---|
| [Field guide](docs/FIELD_GUIDE.md) | Start here. One page. |
| [Checks and messages](docs/VALIDATION.md) | What each ✖ and ⚠ means |
| [Photographs](docs/PHOTOGRAPHS.md) | Adding photos, and where they go |
| [Density and SWE](docs/DENSITY.md) | How they are worked out |
| [Liquid water content](docs/LWC.md) | How it is worked out |
| [The profile figure](docs/PLOTS.md) | How to read it |
| [Files and folders](docs/STRUCTURE.md) | What CryoPit saves, and where |

| Looking after CryoPit | |
|---|---|
| [Backup and restore](docs/BACKUP_RESTORE.md) | A copy of every pit, and getting pits back |
| [Updating](docs/UPGRADE_ROLLBACK.md) | Moving to a new version |
| [Combining laptops](docs/MERGING.md) | Bringing several laptops' pits together |
| [Settings](docs/CONFIGURATION.md) | Changing the data folder, campaign and more |

| For IT staff and developers | |
|---|---|
| [Running a server](docs/DEPLOYMENT.md) | One CryoPit for a whole team |
| [Security](docs/SECURITY.md) | Sign-in, and what CryoPit protects |
| [Developer notes](docs/developer/README.md) | Running from a terminal, tests, how it works |

## Citation

To cite CryoPit, see [`CITATION.cff`](CITATION.cff). Place names under the
coordinates come from [Natural Earth](https://www.naturalearthdata.com), which
is in the public domain.
