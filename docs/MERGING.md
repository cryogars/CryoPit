# Combining laptops

Did several laptops record pits? One USB drive brings them all together. It goes
from laptop to laptop. No cable goes between them, and there are no files to send.

## An example

Ana, Ben and Cleo come back from the field. Each has CryoPit on their own laptop:
Ana with 2 pits, Ben with 3, Cleo with 1. They want all 6 on Ana's, the main
computer.

1. **On Ben's laptop:** plug in the drive, press **Back up** at the top right of
   Home and choose the drive. When it says **✓ Backed up**, take the drive out.
2. **On Cleo's laptop:** the same.
3. **On Ana's laptop:** plug in the drive. In a few seconds Home shows

   ```text
   Ben's laptop     3 new pits     Add
   Cleo's laptop    1 new pit      Add
   ```

   Press **Add** on both. Ana now has all 6 pits, with their photographs and
   history. Ben and Cleo keep their own.

**Add** writes each pit into the database on Ana's laptop and puts its files in
`exports` there, as if it had been typed in on that laptop. So this is also the way to a
central computer in the lab that has everyone's pits. If the central computer is a
server where people sign in, see [DEPLOYMENT.md](DEPLOYMENT.md#pits-from-field-laptops).

**All 6 on every laptop?** On Ana's, press **Back up** and choose the drive as well.
Then plug it into Ben's and Cleo's once more and press **Add**.

**The next day** Ben and Cleo only plug the drive in. What is new or changed is
copied by itself, and Ana's laptop offers just that.

What is on the drive: [a folder for each laptop, a ZIP for each
pit](BACKUP_RESTORE.md#how-it-works).

## With a cloud folder

There is nothing to carry. Press **Back up** on every laptop and choose the same
folder, one that all of you can open. In Google Drive that is a shared drive:
**Another folder…** finds it. Everyone's own **My Drive** is separate, so it does
not bring laptops together. With internet, each laptop is then offered the others'
pits.

## When a pit is left out

CryoPit never replaces a pit when it is unsure. What you have stays as it is, and
the Backup page says which pits were left out and why.

| It says | What to do |
|---|---|
| Changed both here and on the laptop | Compare the two, and make the changes on the main computer. |
| Pit ID … is already used here | Two different pits have the same Pit ID. Change one of them. |
| The folder … is already in exports here | Move that folder out of `exports`. |
| This pit is not finished here | Press **Recover** under Needs attention on Home. |
| It was made with a newer CryoPit | Update CryoPit on the main computer. |

The laptop's version is safe in its folder in **CryoPit backup**: a ZIP that you
can open and compare. Once the cause is gone, the pit is offered again.

## Good to know

- Do it as often as you like. Adding a pit twice does no harm.
- Deleting a pit on a laptop does not delete it on the main computer.
- A pit you deleted for good is not offered again.
- Keep the laptops' pits until the main computer has them and is backed up itself.
- Never copy or combine the `cryopit.db` files themselves.
