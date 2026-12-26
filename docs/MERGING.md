# Combining laptops

Did several laptops record pits? Bring them all together on one computer:

- [With a USB drive](#with-a-usb-drive), which goes from laptop to laptop. It works
  anywhere.
- [With a cloud folder](#with-a-cloud-folder) that you share. It needs internet, and
  then there is nothing to carry and nothing to send.
- [By email](#by-email), for a few pits now and then.

## With a USB drive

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

For an evening with internet. Press **Back up** on every laptop, once, and choose the
same folder, one that all of you can open. In Google Drive that is a shared drive:
**Another folder…** finds it. Everyone's own **My Drive** is separate, so it does
not bring laptops together. With internet, each laptop is then offered the others'
pits.

## By email

1. **On Ben's laptop:** open **CryoPit backup** and in it **Ben's laptop**. Each pit is
   one ZIP. Attach those you want to send.
2. **On Ana's laptop:** save them in **CryoPit backup** there. In a few seconds Home
   offers them. Press **Add**.

- **CryoPit backup** is in the place each laptop [backs up to](BACKUP_RESTORE.md#turn-it-on).
  No place yet? Press **Back up**, then **Another folder…**, and choose the Desktop.
- **Not the ZIP from Download.** That has the CSV files and figures, for your analysis.
  CryoPit cannot add a pit from it.
- The ZIPs may be in a folder there, and Safari or Windows may have unpacked them.
- A website such as Google Drive's works the same way: Ben uploads the ZIPs, Ana
  downloads them.
- A pit that changed later is sent again, and Ana is offered the change.
- An email takes about 25 MB. For many photographs, use a cloud folder.

## When a pit is left out

CryoPit never replaces a pit when it is unsure. What you have stays as it is, and
the Backup page says which pits were left out and why.

| It says | What to do |
|---|---|
| Changed both here and on the laptop | Compare the two. Put what is missing into the pit on the main computer, photographs too. Then delete the pit on the laptop. |
| Pit ID … is already used here | Two different pits have the same Pit ID. Change one of them. |
| Its folder would have the same name as that of pit … here | The two Pit IDs differ only in a space, a sign or capitals, like **Pit 1** and **Pit_1**. Change one of them. |
| The folder … is in exports here, and no pit has it | Move that folder out of `exports`. |
| Its folder is not in exports here any more | Open the pit, press **Archive Changes**, then **Add**. |
| With the laptop's photographs this pit would have more than … | Delete photographs you do not need, here or there. |
| This pit is not finished here | Press **Recover** under Needs attention on Home. |
| It was made with a newer CryoPit | Update CryoPit on the main computer. |

The laptop's version is safe in its folder in **CryoPit backup**: a ZIP that you
can open and compare. Once the cause is gone, the pit is offered again.

## Good to know

- Do it as often as you like. Adding a pit twice does no harm.
- Deleting a pit, or a photograph, on a laptop does not delete it on the main computer.
- What you deleted yourself does not come back: not a pit that you deleted for good,
  and not a photograph.
- Keep the laptops' pits until the main computer has them and is backed up itself.
- Never copy or combine the `cryopit.db` files themselves.
