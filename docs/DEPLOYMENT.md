# Running a server

This page is for IT staff who run one CryoPit for a whole team: on a local
network, in Docker, or behind institutional sign-in. On your own laptop, the
[README](../README.md) is all you need. Use Python 3.11 to 3.14 and install
`requirements.lock`.

## On a local network

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.lock
CRYOPIT_HOST=0.0.0.0 CRYOPIT_ENABLE_EDIT=false CRYOPIT_DATA_DIR=/var/lib/cryopit python -m cryopit
```

CryoPit prints the address the others open, such as
`http://192.168.1.23:8502`. Behind a VPN that may be the VPN's address: use
the computer's Wi-Fi or Ethernet address instead. CryoPit answers only to
`localhost`, IP addresses and the names in `CRYOPIT_ALLOWED_HOSTS`, so a name
the team uses, such as `pits.lab.local`, goes there.

Without sign-in, everyone on the network is the same user. Set
`CRYOPIT_ENABLE_EDIT=false` (it is on by default): then no one can list,
reopen, change, delete or send an archived pit. Its files are in `exports` on the
server.

To run it as a service, a minimal systemd unit
(`/etc/systemd/system/cryopit.service`):

```ini
[Unit]
Description=CryoPit snow pit logger
After=network.target

[Service]
User=cryopit
WorkingDirectory=/opt/cryopit
Environment=CRYOPIT_HOST=0.0.0.0
Environment=CRYOPIT_DATA_DIR=/var/lib/cryopit
Environment=CRYOPIT_ENABLE_EDIT=false
ExecStart=/opt/cryopit/.venv/bin/python -m cryopit
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now cryopit
```

## Docker

```bash
docker build -t cryopit .
docker run -d --name cryopit --restart unless-stopped -p 8502:8502 -v "$HOME/cryopit-data:/data" cryopit
```

It starts again whenever the computer does, and `docker logs cryopit` shows what it
says. In Windows PowerShell, mount `-v "$env:USERPROFILE\cryopit-data:/data"`. The
data folder is an ordinary folder you can browse and back up. On a shared
server, the database can live in a Docker volume instead, and the pit folders
somewhere operators can inspect:

```bash
docker run -d --name cryopit --restart unless-stopped -p 8502:8502 \
  -v cryopit-db:/data -v /srv/snow/exports:/data/exports cryopit
```

- `/data` must be local disk: not a synced folder (Dropbox, OneDrive, Google
  Drive) and not a network share ([CONFIGURATION.md](CONFIGURATION.md)).
- On Linux, the container's user (typically UID 1000) must be able to write
  the folder: `sudo chown -R 1000 ~/cryopit-data`.
- Settings go in `-e` flags or `--env-file cryopit.env`.
- To update, `docker build -t cryopit .`, then `docker stop cryopit && docker
  rm cryopit`, and run the same `docker run`: the data stays in the folder.

## Behind institutional sign-in

Ben opens `https://cryopit.example.edu`. The university's own sign-in page comes
first, as it does for email. Then comes CryoPit, with Ben's pits and nobody else's:

```text
Ben's browser  →  sign-in proxy  →  CryoPit
                  asks the           is told only an ID,
                  university         shows the pits
                  who this is        of that ID
```

CryoPit never handles passwords. An authenticating reverse proxy signs people
in and passes on who they are in a header. Set `CRYOPIT_TRUST_PROXY_AUTH=true`
only once:

1. the proxy is the **only** way to reach CryoPit (bind CryoPit to 127.0.0.1
   or a private interface), and
2. the proxy **removes any copy of the header the browser sent** before
   adding its own; otherwise anyone can pass as anyone.

nginx, behind an SSO module such as oauth2-proxy, Authelia or Shibboleth:

```nginx
server {
    listen 443 ssl;
    server_name cryopit.example.edu;
    client_max_body_size 32m;       # or nginx refuses photographs over 1 MB
    # ... ssl certs, auth_request / SSO wiring ...

    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Remote-User "";          # strip client copies
        proxy_set_header X-Remote-User $authenticated_user;
        proxy_pass http://127.0.0.1:8502;
    }
}
```

Caddy:

```caddy
cryopit.example.edu {
    route {                                         # in this order
        request_header -X-Remote-User               # strip client copies
        forward_auth sso:4180 {
            uri /verify
            copy_headers X-Authenticated-Subject>X-Remote-User
        }
        reverse_proxy 127.0.0.1:8502
    }
}
```

`/verify` is where your sign-in service answers whether someone is signed in, and
`X-Authenticated-Subject` the header in which it says who. Yours may have other names.

Set `CRYOPIT_ALLOWED_HOSTS` to the public name (`cryopit.example.edu`).

Start from `.env.production.example` and replace every `CHANGE_ME`: CryoPit
will not start while one is left, and names it. Give `CRYOPIT_SECRET_KEY` a
stable random value of at least 32 characters. The header should carry an
identity that never changes, such as an institutional subject ID, rather than
a name or an email. Each person then sees and edits only their own pits, and
a request with no identity is refused.

A fuller nginx example is in [nginx-auth-request.conf](nginx-auth-request.conf),
and what CryoPit guarantees is in [SECURITY.md](SECURITY.md).

### One CryoPit per data folder

Run one CryoPit for each data folder. The whole team can use that one at the same
time. A second one on the same folder, on another port for example, does not start: it
says that CryoPit is already running, and with which pits. For the same reason, give
another WSGI server one worker process and several threads.

When CryoPit starts, it clears away what was left half done the last time: a
photograph that was just arriving, a file it was just making to send. In a CryoPit that
is still running, those are not left over: someone is waiting for them.

The backup and transfer commands may run beside it: on local disk on Linux or macOS,
`flock` keeps them out of each other's way. If CryoPit logs "Cross-process storage
locking is unavailable", as on Windows, stop CryoPit before a transfer. If it warns
that `fsync` is unavailable, its work is still journaled and recoverable, but a power
cut is riskier: keep the data on the server's own disk, and send backups to network
storage.

### HTTP concurrency on a shared server

Start with `CRYOPIT_THREADS=8`. The heavy work has its own limits, whatever
the threads: HEIC conversion (`CRYOPIT_HEIC_CONCURRENCY`, default 1) and
profile figures (one at a time, since Matplotlib is not thread-safe). So
lowering the threads is not the way to save memory. With 8 threads, two heavy
requests can run at once and six threads remain for everything else; with 4,
two remain. A request waiting for a heavy slot still holds its thread, so no
number of threads keeps CryoPit quick under an unlimited burst. CryoPit prints
these settings when it starts. Measure on the server itself (below) before
changing them.

## Backups

A server has no **Back up** button on Home: that is for a person's own computer.
Instead, one command runs every night. It copies the database and every pit folder
into one ZIP and checks it. Add this line with `crontab -e`, as the account that runs
CryoPit:

```cron
0 2 * * *  cd /opt/cryopit && .venv/bin/python -m cryopit.ops --data-dir /var/lib/cryopit backup --output /mnt/backups --keep 14
```

With Docker, start the container with `-v /mnt/backups:/backups` too (its user must be
able to write there, as in the data folder), and add this line on the machine that runs it:

```cron
0 2 * * *  docker exec cryopit python -m cryopit.ops backup --output /backups --keep 14
```

- **Every night, not every two weeks.** Until the next backup, a pit typed into the
  server is nowhere else.
- **`--keep 14`** leaves the newest 14 and deletes the older ones. After a day without
  changes no new ZIP is made. Each holds everything, photographs included, so plan for
  14 times the size of the data folder.
- **`/mnt/backups`** should be on another disk or machine, such as a network drive.
- CryoPit stays open. Changes wait for a few seconds, however many pits and photographs
  there are, and `/readyz` answers `503` meanwhile.
- When it cannot make one, the command says `BACKUP FAILED` and why, and ends with an
  error. Let your monitoring watch for that.
- Never copy the live database file instead.

Check a ZIP, or bring it back:

```bash
python -m cryopit.ops verify /mnt/backups/cryopit-2027-02-14-020001.zip
python -m cryopit.ops --data-dir /var/lib/cryopit restore /mnt/backups/cryopit-2027-02-14-020001.zip
```

With Docker:

```bash
docker stop cryopit
docker run --rm --volumes-from cryopit cryopit python -m cryopit.ops restore /backups/cryopit-2027-02-14-020001.zip
docker start cryopit
```

- Stop CryoPit before a restore. `--force` replaces the data that is there, keeps
  the old, and says where. Afterwards check
  `/readyz`, **Needs attention** on Home and a few pits with photographs, make a
  fresh backup, and only then delete the old.
- With `sudo` or without: what a command writes belongs to the account that has the
  data folder, so CryoPit can use it.
- Practice a restore on another machine before you need one.

## Pits from field laptops

People who sign in can add their own: **Add from file** on Home takes a copy that was
[sent by email](MERGING.md#by-email) or made on their laptop with **Send a copy**. The
pits then belong to whoever added them.

To take in whole laptops at once, there is a command. The USB drive that the laptops
[back up to](BACKUP_RESTORE.md) has all that is needed: in **CryoPit backup** there is a
folder for each laptop. Copy it to the server:

```bash
scp -r "/Volumes/KINGSTON/CryoPit backup" SERVER:/tmp/field
```

On the server, back up. Then take in one laptop at a time. With `--dry-run` nothing
changes, and you see what would happen; if it looks right, run it again without:

```bash
python -m cryopit.transfer --data-dir /var/lib/cryopit import "/tmp/field/Ben's laptop" --owner SIGN-IN-NAME --dry-run
python -m cryopit.transfer --data-dir /var/lib/cryopit import "/tmp/field/Ben's laptop" --owner SIGN-IN-NAME
```

`--data-dir` is the server's data folder: every pit goes into the database there, and its
files into `exports`. With Docker, bring the folder in with `docker cp FOLDER
cryopit:/tmp/field` and put `docker exec cryopit` before the command, without `--data-dir`.

**`--owner` decides who sees the pits:** it is the identity your proxy passes on for that
person, and [nobody else sees them](SECURITY.md#behind-single-sign-on) in CryoPit. For one
person to look after all pits, give theirs for every laptop. A pit keeps its first owner
and is refused under another name, so with an owner for each laptop, take the laptops
in before they add each other's pits.

Each pit gets one of these words:

| Word | Meaning |
|---|---|
| `new` | Not here yet. It is added. |
| `fast_forward` | Here, but changed on the laptop since. It is updated. |
| `attachments` | Here, and the laptop has more photographs. They are added. |
| `already` | Here already, perhaps with later changes. Nothing to do. |
| `resume` | An earlier import was interrupted. It is finished. |
| `imported` | Done. |
| `both` | Changed here and on the laptop. It stays as it is until you say which one counts: run the command again for that pit's ZIP with `--keep here` or `--keep there`. Photographs of both are kept. |
| `conflict` | Left as it is, and it says why ([what to do](MERGING.md#when-a-pit-is-left-out)). |
| `error` | Did not work, and it says why. Fix that and run the command again. |

- Taking in the same folder again does no harm: only what is new or changed is added.
- CryoPit can stay open. Changes wait while a pit is taken in, are refused after 15
  seconds, and `/readyz` answers `503`. Behind a load balancer, drain the node first.
- `--report result.json` saves a record. Keep it with the laptop's folder.
- Without a USB drive, press **Send a copy** on the laptop, then **Select all** and
  **Download**. The command takes that file in place of the folder.
- The same without the page: `.venv/bin/python -m cryopit.transfer export --output
  ~/Desktop/laptop-A.zip`, in the laptop's CryoPit folder. `--site-id`, once for each
  pit, sends only some. The id is in `.cryopit-archive.json` in the pit's folder.

## Everyone's pits in one list

On the server each person sees only their own pits. To see everyone's, bring them to a
computer that runs CryoPit without sign-in, such as one in the lab. On the server, put
them all in one file:

```bash
python -m cryopit.transfer --data-dir /var/lib/cryopit export --everyone --output ~/everyone.zip
```

With Docker:

```bash
docker exec cryopit python -m cryopit.transfer export --everyone --output /tmp/everyone.zip
docker cp cryopit:/tmp/everyone.zip .
```

Copy that file to the lab computer and press **Add from file** there. Do it again
whenever you like: only what is new or changed is added. Whoever can open that computer
sees every pit.

Do not copy the server's data folder and open that instead. Each pit in it belongs to a
sign-in name, so CryoPit without sign-in shows none of them.

## Sizing the server

Start with 3.5 GiB of RAM for one CryoPit process at the default settings;
mixed-load testing peaked near 1.7 GiB. Before the field season, confirm it
on the server itself, with real HEIC support:

```bash
python tests/benchmark_server_resources.py --qualification \
  --soak-minutes 180 --output server-resource-soak.json
python tests/evaluate_server_sizing.py server-resource-soak.json \
  --ram-gib 3.5 --output server-sizing.json
```

The first runs profile figures, photo conversion, a large copy to send and an
upload alongside routine work, for three hours; its report should read
`heic_mode: real HEIC`. The second answers:

- `PASS`: 3.5 GiB is enough. CryoPit stayed at or below 70 % of it, at least
  15 % (or 512 MiB) stayed free, swap grew less than 64 MiB, routine requests
  took under 1 s at the 95th percentile, scratch files were cleaned up, and
  memory did not creep up through the run.
- `PROVISIONAL`: encouraging, but not measured under every condition (real
  HEIC, a server of the target size, the full three hours).
- `FAIL`: revisit RAM or threads before production.

A laptop's or CI's figures do not size a server.

## Health checks

`GET /healthz` answers while CryoPit runs. `GET /readyz` also checks the
database and the export folder, and returns `503` during maintenance (a
backup, a transfer) or a storage fault. Neither shows any pit data. An
unexpected error shows the person a number: the start of its request ID in the log.

Before going live, complete [RELEASE_CHECKLIST.md](developer/RELEASE_CHECKLIST.md), run
`bash tests/run_all.sh`, and practise a restore.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Port 8502 is already in use" | Another CryoPit, or another program, has it. Stop it, or set `CRYOPIT_PORT=8503`. |
| `database is locked`, or a damaged database | The data is on a synced or network folder. Move it to local disk. |
| Docker on Linux: permission denied writing `/data` | `sudo chown -R 1000 <folder>`. |
| Works on the server but not from other computers | CryoPit listens on 127.0.0.1. Set `CRYOPIT_HOST=0.0.0.0`, after reading this page. |
| Everyone's pits appear under one user | No sign-in in front, or `CRYOPIT_TRUST_PROXY_AUTH` is off: everyone is the same user. |
| An upload is refused, with error 413 or 500 | Check `CRYOPIT_ATTACHMENT_MAX_MB` and `CRYOPIT_MAX_BODY_MB`, and that the proxy takes as much: nginx stops at 1 MB unless `client_max_body_size` says otherwise, for the sign-in check too. A pit takes 3 sheet images (or one PDF), 6 pit-wall photos, 20 per stratigraphy layer, and 150 in all; JPEG, PNG, WebP, HEIC and PDF are checked by content. |
| "Cross-process storage locking is unavailable" | Normal on Windows. Run one CryoPit for this data folder, and stop it before a transfer. |
