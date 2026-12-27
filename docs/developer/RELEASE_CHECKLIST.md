# CryoPit release checklist

## Build

- [ ] Build from a clean source tree.
- [ ] Confirm Python 3.11 to 3.14 and install `requirements.lock` in a fresh virtual environment.
- [ ] Run `npm ci --prefix tests` for the browser test harness.
- [ ] Run `tests/run_all.sh` with no skipped suites.
- [ ] CI's **Install and run** jobs pass on Windows, macOS and a clean Ubuntu.
- [ ] Confirm the DOM suite reports at least 300 executed assertions, not merely exit code 0.
- [ ] Build the downloads with `python3 tools/build_release.py`; it checks each one.

## SSO boundary

- [ ] CryoPit is reachable only through the authenticated proxy.
- [ ] The proxy strips and replaces the configured identity header.
- [ ] The claim is immutable, unique, nonblank, and documented.
- [ ] Missing identity fails closed.
- [ ] A stable secret of at least 32 characters is installed securely.
- [ ] Alice/Bob route-isolation tests pass.

## Web and storage

- [ ] Public URL is HTTPS; HSTS is enabled only after HTTPS is confirmed.
- [ ] Proxy and CryoPit body-size limits agree: a photograph of several MB arrives.
- [ ] Database is on local disk, not synchronized or network storage.
- [ ] Export tree permissions allow only the service account and operators.
- [ ] `/healthz` and `/readyz` are monitored.
- [ ] Logs retain request IDs and rotate under institutional policy.
- [ ] Capacity alerts cover database, exports, staging, trash, and backups.
- [ ] Logs contain no degraded cross-process-lock or fsync warning.
- [ ] Deployment uses one process unless POSIX `flock` has been verified on the actual export filesystem.

## Interface and accessibility

- [ ] Home page and form render without external font or asset requests.
- [ ] Light and dark themes have no undeclared CSS variables or browser-default button backgrounds.
- [ ] The draft and the pits on Home stay readable at rest, on hover and with keyboard focus, in both themes.
- [ ] Desktop, tablet, and mobile layouts have no horizontal page overflow.
- [ ] Keyboard focus is visible and every form/table control has an accessible name.
- [ ] The bar of a saved pit covers neither the command bar nor the form.
- [ ] High-contrast, reduced-motion, browser zoom, and print behavior are reviewed.
- [ ] Attachment states remain understandable without colour alone.

## By email

- [ ] In Safari, Chrome and on a phone: **Send a copy**, and the file arrives in Mail with
      **Share…** or as a download.
- [ ] The file from the email is added with **Add from file**: as it is, and unpacked by
      Safari, by choosing the ZIPs in the folder.
- [ ] Dropping the file on the list of pits adds it too.
- [ ] A pit changed on both computers asks which one counts, and the photographs of both are
      there afterwards.

## Field transfer

- [ ] Every field source resolves archive and attachment recovery before export.
- [ ] Transfer ZIP is written outside the data folder's `exports/` and moved through a controlled channel.
- [ ] `inspect` and `import --dry-run` succeed before a real import.
- [ ] The operator confirms the stable destination SSO owner supplied to `--owner`.
- [ ] New, already-imported, fast-forward, attachment-only, resume, both, and conflict classifications are reviewed.
- [ ] A verified central backup exists immediately before the import.
- [ ] While a real import runs, `/readyz` returns `503` and changes wait.
- [ ] Repeated import of the same bundle is idempotent.
- [ ] Divergent central/field revisions are never overwritten without a choice.
- [ ] Imported attachments and pending expected-photo records are sampled against the bundle.
- [ ] Original transfer ZIP, SHA-256, dry-run plan, and result report are retained for audit.
- [ ] A post-import central backup verifies.
- [ ] A laptop's folder from the USB drive is taken in with one command, photographs included.
- [ ] The nightly line runs from cron itself, and a night without a backup raises an alarm.

## Backup folder

- [ ] With a real USB drive on a Mac, Windows and Linux: choose it, archive a pit, see **Backed up**, take it out.
- [ ] A Mac asks once whether Terminal may use the drive. Don't Allow is explained on the Backup page.
- [ ] Taken out while it copies, the drive opens elsewhere, and copying goes on when it is back.
- [ ] With **Back up automatically** off, plugging the drive in changes nothing on it, and **Back up now** copies.
- [ ] A second computer sees the drive and adds the pits, photographs included.
- [ ] A cloud folder: the copies upload, and another computer is offered them.
- [ ] A shared drive in Google Drive, chosen on two computers at the same time: each is offered the other's pits.
- [ ] A server with sign-in shows no Back up button, nor does a laptop with `CRYOPIT_ENABLE_BACKUP=false`.

## Operations

- [ ] A backup is made and verifies; one stopped half way leaves CryoPit taking pits.
- [ ] Restore drill succeeds on a separate path or host.
- [ ] Update and rollback steps have named operators.
- [ ] Recovery-required pits and attachments have a response owner.
- [ ] Completed environment file is stored outside version control.
