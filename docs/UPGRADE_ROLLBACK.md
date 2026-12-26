# Updating CryoPit

Your pits are in the CryoPit-data folder, apart from the program. Updating
replaces the program and leaves your pits alone.

## On a laptop

1. See that Home says **Backed up** ([how](BACKUP_RESTORE.md)), then close CryoPit.
2. Download the new version and unzip it next to the old one.
3. If you made a settings file called `.env` in the old folder, copy it to the
   new one.
4. Run the installer in the new folder, then its **Start CryoPit**.

Your pits are there. Once you are happy with the new version, delete the old
program folder.

## Going back

Close the new version and start the old one. If a new version changes the
database, its release notes say what to do before you update.

## On a server

1. Read the release notes.
2. Back up, and keep the old version's folder or image and its settings file.
3. Install the new version in a new folder, with `requirements.lock` in a new
   `.venv`. Run `bash tests/run_all.sh` there; it does not touch real data.
4. Start it on a copy of the data. Check `/readyz`, Home, archiving and **Send a
   copy**.
5. Stop the old version, then start the new one on the real data. Never run both
   on the same data at once.
