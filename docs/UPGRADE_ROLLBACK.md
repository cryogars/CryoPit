# Upgrading

CryoPit keeps its data apart from the program: in `CryoPit-data` in your
home folder, unless `CRYOPIT_DATA_DIR` says otherwise. Upgrading replaces
the program and leaves the data where it is.

## A laptop

1. Run **Back up CryoPit**, then close CryoPit.
2. Unzip the new version next to the old one.
3. If the old CryoPit folder has a `.env`, copy it into the new one.
4. Run the new folder's installer (README, step 1), then its **Start
   CryoPit**.

Once the new version works, delete the old folder.

## A server

1. Read the release notes.
2. Back up (`python -m cryopit.ops backup`), and keep the current version's
   folder or image and its environment file.
3. Install the new version in a new folder, with `requirements.lock` in a new
   `.venv`, and run `bash tests/run_all.sh` there; it uses throwaway data.
4. Start it once on a copy of the data, and check `/readyz`, Home,
   archiving, a download, and Needs attention.
5. Stop the old version, or take it out of the proxy pool, and start the new
   one on the real data.

Never run two versions on the same data at once.

## Going back

Stop the new version and start the old one from its folder. A new version
only adds to the database what it lacks, so the old one usually opens it as
it is. If the release notes say the new version changed the database,
restore the backup made before upgrading first
([BACKUP_RESTORE.md](BACKUP_RESTORE.md)); pits archived since that backup
are not in it.
