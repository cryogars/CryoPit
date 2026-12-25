# Combining field laptops

Did several laptops record pits? You can bring them all into one CryoPit, with
their photographs and history. Make a transfer file on each laptop, carry it to
the main computer, and import it there. The laptops keep their own pits.

Never copy or combine the `cryopit.db` files themselves.

You type these commands in a terminal, in the CryoPit folder
([how to open one](BACKUP_RESTORE.md#restore)). They are written for Mac and
Linux. On Windows, close CryoPit first, type `.\.venv\Scripts\python` in place of
`.venv/bin/python`, and `$HOME\Desktop\` in place of `~/Desktop/`.

## 1. On each laptop

Archive every pit, so its photographs are included. Then:

```bash
.venv/bin/python -m cryopit.transfer export --output ~/Desktop/laptop-A.zip
```

This puts every pit in one file on the Desktop. Copy it to the main computer, on
a USB drive for example.

If it stops, or names a pit whose photographs are not all in CryoPit yet, do what
it says and try again.

## 2. On the main computer

**Back up CryoPit** first. Then see what would happen, without changing anything:

```bash
.venv/bin/python -m cryopit.transfer import ~/Desktop/laptop-A.zip --owner local --dry-run
```

If that looks right, run it again without `--dry-run`:

```bash
.venv/bin/python -m cryopit.transfer import ~/Desktop/laptop-A.zip --owner local
```

It lists each pit with one of these words:

| Word | Meaning |
|---|---|
| `new` | Not here yet. It is added. |
| `fast_forward` | Here, but changed on the laptop since. It is updated. |
| `attachments` | Here, and the laptop has more photographs. They are added. |
| `already` | Here already, perhaps with later changes. Nothing to do. |
| `resume` | An earlier import was interrupted. It is finished. |
| `imported` | Done. |
| `conflict` | Left as it is. See below. |
| `error` | Did not work, and it says why. Fix that and import the file again. |

Importing the same file twice does no harm.

## If it says conflict

CryoPit never overwrites a pit when it is unsure. What you have on the main
computer stays as it is.

| Message | What to do |
|---|---|
| Changed both here and on the laptop | Compare them, and make the changes on the main computer. |
| Pit ID … is already used here | Two different pits have the same Pit ID. Change one, then import again. |
| … is in Recently Deleted here | Restore it, or delete it for good, then import again. |
| The folder … is already in exports here | Move that folder out of `exports`, then import again. |
| This pit is not finished here | Open CryoPit, choose **Recover** under Needs attention on Home, then import again. |

The laptop's version is kept in `exports/.transfer-conflicts/` for you to look at.

## Good to know

- Deleting a pit on a laptop does not delete it on the main computer.
- Keep the laptop's pits until they are on the main computer and backed up.
- To send only some pits, add `--site-id` and the pit's id for each. The id is in
  the file `.cryopit-archive.json` in the pit's folder.
- `--report result.json` saves a record of the import.
- **On a server where people sign in**, `--owner` is the sign-in name of the
  person whose pits these are. On a laptop it is `local`.
