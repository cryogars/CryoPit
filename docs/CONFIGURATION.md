# Settings

You do not need to change anything: CryoPit works as it is.

To change a setting, copy the file `.env.example` in the CryoPit folder, name the
copy `.env`, and open it in a text editor. Each line is one setting. Remove the
`#` in front of the one you want, change its value, save, and start CryoPit
again. (Names that start with a dot may be hidden. On a Mac, Shift-Command-Period
shows them.)

## On a laptop

| To | Set | For example |
|---|---|---|
| Keep the data somewhere else | `CRYOPIT_DATA_DIR` | `/Users/me/SnowData` |
| Give every pit the same campaign | `CRYOPIT_CAMPAIGN` | `SnowEx2026` |
| Use CryoPit from a phone on the same Wi-Fi | `CRYOPIT_HOST` | `0.0.0.0` |
| Use another port, if 8502 is taken | `CRYOPIT_PORT` | `8503` |
| Save sharper PNG figures | `CRYOPIT_FIGURE_DPI` | `300` |
| Copy to the backup only when you press **Back up now** | `CRYOPIT_AUTO_BACKUP` | `false` |
| Take **Back up** off Home | `CRYOPIT_ENABLE_BACKUP` | `false` |
| Choose the Python to install with | `CRYOPIT_PYTHON` | `/usr/local/bin/python3.12` |

- **The data folder** must be on the computer's own disk, never in iCloud,
  OneDrive, Dropbox, Google Drive or a network folder: syncing can damage the
  database. Changing the setting does not move your pits. Close CryoPit and move
  what is in CryoPit-data there yourself.
- **Campaign.** When it is not set, each pit gets the water year of its date:
  1 October to 30 September, named for the year it ends.
- **From a phone,** everyone on that Wi-Fi can see and change every pit. Use a
  network you trust.
- **The backup** needs no setting. Press **Back up** on Home and choose a place, or
  **Off** to stop it ([how](BACKUP_RESTORE.md)). `CRYOPIT_AUTO_BACKUP=false` is for a
  USB drive that you use for [other things too](BACKUP_RESTORE.md#copy-only-when-you-press-a-button).
  `CRYOPIT_ENABLE_BACKUP=false` is for a computer that should not have the button at all.

The rest of this page is every setting in full, for people who run a server.

## Where settings come from

CryoPit reads the `.env` next to `README.md` and no other. A variable set in the
environment wins over the same line in `.env`. Start CryoPit and the
`cryopit.ops` and `cryopit.transfer` commands all use the same settings.

A setting left blank is not set. With a value it cannot read, such as `ture` for `true`,
CryoPit does not start and says which one. A name it does not know does nothing, and
CryoPit says so when it starts.

## Installing

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_PYTHON` | unset: the installer finds Python 3.12, then 3.13, 3.14, 3.11 | Read only by the installer: the Python it builds CryoPit's environment (`.venv`) from, such as one from pyenv or Conda. A full path (`~/` allowed on macOS/Linux) or, on macOS/Linux, a command such as `python3.13`. Used as given: if it cannot run or is not 3.11 to 3.14, the install stops rather than searching instead. Changing it and installing again rebuilds `.venv`. On Windows, write it as `CRYOPIT_PYTHON=C:\full\path\python.exe`, with no spaces around `=`. |

## Serving

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_HOST` | `127.0.0.1` | Bind address. `0.0.0.0` accepts network connections, and startup then shows the address phones and other computers on the network can open — read [DEPLOYMENT.md](DEPLOYMENT.md) first. |
| `CRYOPIT_ALLOWED_HOSTS` | *(none)* | Names CryoPit answers to besides `localhost` and IP addresses, comma-separated, such as a shared server's `cryopit.example.edu`. A request made under any other name gets `400`: a web page could otherwise give a name of its own this computer's address and use CryoPit through the browser (DNS rebinding). `/healthz` and `/readyz` answer under any name. |
| `CRYOPIT_PORT` | `8502` | A port conflict exits with a clear message. |
| `CRYOPIT_THREADS` | `8` | Waitress worker threads (ignored under Flask's dev fallback or an external WSGI host). Keep 8 as the shared-server starting point; tune only after representative load testing. |
| `CRYOPIT_MAX_BODY_MB` | `16` | Maximum request body in MB; must be larger than the attachment limit to allow multipart overhead. |
| `CRYOPIT_ATTACHMENT_MAX_MB` | `10` | Maximum bytes accepted for one attachment before conversion. |
| `CRYOPIT_HEIC_CONCURRENCY` | `1` | Maximum simultaneous HEIC→JPEG conversions per CryoPit process. Keep separate from `CRYOPIT_THREADS`; raise only after measuring representative iPhone files on the deployment host. |
| `CRYOPIT_FIGURE_DPI` | `150` | Archived profile PNG resolution; allowed range 72–300. The on-screen preview stays at 150 DPI. Use the vector PDF for arbitrary publication scaling rather than an extreme raster DPI. |
| `CRYOPIT_LOG_LEVEL` | `INFO` | `CRITICAL`, `ERROR`, `WARNING`, `INFO`, or `DEBUG`. |
| `CRYOPIT_ENABLE_HSTS` | `false` | Add a one-year HSTS header. Enable only when the public service is HTTPS-only. |

How many threads a shared server needs:
[DEPLOYMENT.md](DEPLOYMENT.md#http-concurrency-on-a-shared-server).

## Storage

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_DATA_DIR` | `~/CryoPit-data` | The one folder for all of CryoPit's data, created on first use: `cryopit.db` (the SQLite database), `exports/` (pit folders plus archive/attachment staging, files being made to send, trash, recovery journals and `.locks/storage.lock`) and `backups/` (the ZIPs of `cryopit.ops backup`). The place chosen with **Back up** on Home is noted in `backup.json`. `~` means your home folder; give a full path otherwise. Real local disk only — never an iCloud/Drive/Dropbox/OneDrive-synced folder or a network filesystem (see the SQLite journal-mode guidance below). |
| `CRYOPIT_ENABLE_BACKUP` | `true` | **Back up** on Home: the copies it keeps, and the offer to add other computers' pits. `false` turns both off and hides the button. A server with SSO, or with `CRYOPIT_ENABLE_EDIT` off, never has it: there, `cryopit.ops backup` makes the backups. |
| `CRYOPIT_AUTO_BACKUP` | `true` | Copy what changed by itself whenever the chosen place is there. `false`: only when a place is chosen, and when **Back up now** on the Backup page is pressed. A drive that is plugged in is then only read, to say what is not backed up and what other computers have. |
| `CRYOPIT_SQLITE_JOURNAL` | `WAL` | SQLite journal mode — see the table below. |

### SQLite journal modes

SQLite always keeps enough on disk to survive a crash mid-write; the journal
mode chooses *how*. Use `WAL`, or `DELETE` on network-backed storage:

| Mode | How it works | When to use |
|---|---|---|
| `WAL` *(default)* | Changes append to a `-wal` sidecar, merged in periodically. Readers and the writer never block each other. | Local disk (laptop, Docker volume, lab server). The right choice almost always. |
| `DELETE` | Pages about to change are copied to a `-journal` undo file, deleted after commit. Whole-file locking; simple and conservative. | **Network-backed storage**, where WAL's shared-memory coordination is unreliable. |
| `TRUNCATE` | DELETE, but the journal is truncated instead of unlinked (marginally faster on some filesystems). | Rarely worth choosing over DELETE. |
| `PERSIST` | DELETE, but the journal header is zeroed and the file left in place. | Same niche as TRUNCATE. |
| `MEMORY` | Journal kept in RAM only. **A crash mid-write can corrupt the database.** | Never for real data. |
| `OFF` | No journal at all. **Any interruption can corrupt the database.** | Never for real data. |

Case doesn't matter. Any other value stops CryoPit at startup with a message
naming the valid modes. The `busy_timeout` (10 s) is set regardless of mode.

Run one CryoPit per data folder ([why](DEPLOYMENT.md#one-cryopit-per-data-folder)).
Keep free disk space for the largest file people send, and twice its largest pit. It is
made in `exports/.download-staging` and stays there for an hour.

## Access & identity

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_ENABLE_EDIT` | `true` | The pit list on Home, reopening archived pits to edit them, and deleting them (Recently Deleted). When off, a pit can be changed only until its page is left. Turn OFF on a shared instance without SSO — otherwise all visitors share one owner identity and can open or update the same pits. |
| `CRYOPIT_TRUST_PROXY_AUTH` | `false` | Honor the SSO username header. Enable ONLY when an authenticating reverse proxy is the sole path to the app and strips client-supplied copies of the header ([DEPLOYMENT.md](DEPLOYMENT.md)). |
| `CRYOPIT_AUTH_HEADER` | `X-Remote-User` | Header the proxy injects. Ignored unless the trust flag is on. |
| `CRYOPIT_DEV_USER` | `local` | Identity used when proxy auth is off — everyone shares it. |
| `CRYOPIT_SECRET_KEY` | random per process locally | Stable HMAC secret. Required in trusted-proxy mode and must be at least 32 characters. Optional locally: a restart changes the random secret, and open tabs renew their token automatically. |
| `CRYOPIT_IDENTITY_MAX_LENGTH` | `255` | Maximum normalized SSO subject length. |
| `CRYOPIT_CSRF_TTL_SECONDS` | `43200` | Owner-bound CSRF token lifetime; current and previous time buckets are accepted. |
| `CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE` | `120` | Per-process state-changing request limit per owner. |
| `CRYOPIT_RATE_LIMIT_UPLOADS_PER_MINUTE` | `200` | Per-process limit per owner for photographs, and for the steps of sending and adding pits. Sized to allow a complete 150-photo pit outbox to flush in one archive operation. |
| `CRYOPIT_RATE_LIMIT_PREVIEWS_PER_MINUTE` | `60` | Per-process profile preview limit per owner. The preview redraws itself after each pause in typing while it is on screen, so it has a limit of its own. When the limit is reached, the form keeps the figure it has and redraws when the server allows. |

## Campaign

| Variable | Default | Notes |
|---|---|---|
| `CRYOPIT_CAMPAIGN` | the water year of each pit's date | Fixed campaign code (e.g. `SnowEx2026`) for every pit. When unset, each pit's campaign is the water year of **its own date** (1 Oct – 30 Sep, named for the year it ends), so sheets entered months later land in the right year. A campaign typed in the form always wins. At most 24 characters: every file and folder name starts with it, and Windows cannot open files with very long names. CryoPit does not start with a longer one. |

## Health and maintenance

`/healthz` is a minimal liveness check. `/readyz` validates SQLite access and export-directory permissions, and answers `503` while a backup, transfer or restore keeps changes waiting: a few seconds for a backup.

## Pits as files, by command

**Send a copy** and **Add from file** on Home need no setting. `CRYOPIT_ENABLE_EDIT=false`
turns them off with the rest. The command `python -m cryopit.transfer` does the same
from a terminal. It uses the same data folder and `CRYOPIT_DEV_USER` as CryoPit. To
point one command at another data folder, such as a laptop's on a mounted drive, put
`--data-dir` before the subcommand; `--owner local` names the laptop's owner:

```bash
python -m cryopit.transfer --data-dir /Volumes/USB/CryoPit-data \
  export --owner local --output ~/Desktop/laptop-A.zip
```

How to export and import: [DEPLOYMENT.md](DEPLOYMENT.md#pits-from-field-laptops).
