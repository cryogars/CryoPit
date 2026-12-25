# Backup and restore

## Back up

Double-click **Back up CryoPit** in the CryoPit folder. It puts everything, the
pits, files and photographs, in one ZIP in `CryoPit-data/backups`, and checks
that the ZIP is good. If nothing has changed since the last backup, it says so
and does not make another.

**Then copy the newest ZIP to another device.** A backup on the same laptop is
lost with the laptop.

Every ZIP is complete, so you need only the newest. CryoPit never deletes old
ones. Delete them yourself once a newer one is safe somewhere else.

## Restore

This brings back everything in a backup. What you have now is kept beside it, so
nothing is lost.

1. **Close CryoPit's window.** A restore will not run while CryoPit is open.
2. **Open a terminal in the CryoPit folder.**
   - Mac: open the Terminal app, type `cd ` with a space after it, drag the
     CryoPit folder into the window, and press Return.
   - Windows: open the CryoPit folder, click the address bar, type `powershell`,
     and press Enter.
3. **Type the command for your computer**, with the name of your backup in place
   of `cryopit-DATE.zip`, and press Return.

   Mac or Linux:

   ```bash
   .venv/bin/python -m cryopit.ops restore ~/CryoPit-data/backups/cryopit-DATE.zip --force
   ```

   Windows:

   ```powershell
   .\.venv\Scripts\python -m cryopit.ops restore "$HOME\CryoPit-data\backups\cryopit-DATE.zip" --force
   ```

4. **Start CryoPit** and open a few pits to check them.

If it says `NOT DONE`, nothing has changed. Do what it says and try again.

What you had before is still in CryoPit-data, with `.pre-restore-` and the time
in its name. Delete it once you are sure.

`--force` means "yes, replace what is there". On a new computer with no pits yet,
leave it out.

## On a server

Run these as the account that runs CryoPit:

```bash
python -m cryopit.ops backup --output /backups/cryopit-$(date +%F).zip
python -m cryopit.ops verify /backups/cryopit-2026-08-05.zip
python -m cryopit.ops restore /backups/cryopit-2026-08-05.zip
```

- A backup holds the database and the pit folders together. Never copy the
  database file by itself while CryoPit runs.
- A backup keeps changes waiting for a few seconds. `/readyz` answers `503`
  meanwhile.
- Do not put backups inside `exports/`.
- `verify` checks every file in the ZIP against its checksum. Run it again on the
  copy you moved elsewhere.
- Stop CryoPit before a restore. Afterwards check `/readyz`, **Needs attention**
  on Home, and a few pits with photographs, then make a fresh backup. Keep the
  `.pre-restore-` copies until then.
- Practice a restore on another machine before you need one.
