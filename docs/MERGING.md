# Combining laptops

Did several laptops record pits? Bring them all together on one computer:

- [By email](#by-email): send a copy, as you would send a photo.
- [With a USB drive](#with-a-usb-drive), which goes from laptop to laptop. It works
  anywhere.
- [With a cloud folder](#with-a-cloud-folder) that you share. Then there is nothing to
  send.
- [On a server](#on-a-server) where everyone signs in, if your team has one.

Mix them as you like. A pit that arrives twice is there once.

## By email

Ben has 3 pits. Ana collects everyone's.

1. **On Ben's laptop:** open CryoPit. It shows Home, the list of Ben's pits. Press
   **Send a copy** at the top right. The new pits are ticked already. Press
   **Download**, and attach the file to an email.
2. **On Ana's laptop:** save the file from the email, in any folder. Open CryoPit, press
   **Add from file** at the top right, and choose the file. Or drag the file with the
   mouse from its folder onto the list of pits, and let go. It says

   ```text
   3 pits added from Ben's laptop.
   ```

Ana now has all 3, with their photographs and history. Ben's laptop keeps them too.

**The next day** only what is new or changed is ticked: Ben's CryoPit notes what has
gone. To send a pit once more, to someone else for example, tick it yourself.

- **Share…**, in Safari on the laptop itself, hands the file straight to Mail, Messages
  or AirDrop.
- **Too large?** Most email takes about 20 MB. CryoPit tells you when a copy is larger.
  Send it as a link, from Google Drive for example, or turn **Photos** off. A pit whose
  photos stayed behind is ticked again the next time.
- **Unpacked by itself?** Safari does that with what it downloads: there is a folder in
  place of the file. Drag the folder onto the list of pits. Or press **Add from file**,
  open that folder, and choose all the ZIPs in it.
- **No CryoPit?** The file opens on any computer. Each pit in it is a ZIP with its CSV
  files, figures and photographs.

## With a USB drive

Ana, Ben and Cleo come back from the field. Ana's laptop has 2 pits, Ben's 3 and
Cleo's 1. They want all 6 on Ana's, the main computer.

1. **On Ben's laptop:** plug in the drive, press **Back up** at the top right of
   Home and choose the drive. When it says **✓ Backed up**, take the drive out.
2. **On Cleo's laptop:** the same.
3. **On Ana's laptop:** plug in the drive. In a few seconds Home shows

   ```text
   Ben's laptop     3 new pits     Add
   Cleo's laptop    1 new pit      Add
   ```

   Press **Add** on both. Ana now has all 6 pits. Ben and Cleo keep their own.

**The next day** Ben and Cleo only plug the drive in. What is new or changed is
copied by itself, and Ana's laptop offers just that.

**All 6 on every laptop?** On Ana's, press **Back up** and choose the drive as well.
Then plug it into Ben's and Cleo's once more and press **Add**.

What is on the drive: [a folder for each laptop, a ZIP for each
pit](BACKUP_RESTORE.md#how-it-works).

## With a cloud folder

For an evening with internet. Press **Back up** on every laptop, once, and choose the
same folder, one that all of you can open. In Google Drive that is a shared drive:
**Another folder…** finds it. Everyone's own **My Drive** is separate, so it does
not bring laptops together. With internet, each laptop is then offered the others'
pits.

## On a server

Some teams run one CryoPit on a server. You open its address in the browser and sign in,
as for your email. That needs internet, so in the field you go on using the CryoPit on
your laptop. Nobody types a pit twice:

1. **In the field:** Ben records 3 pits on the laptop.
2. **Back online, on the laptop:** Ben presses **Send a copy**, then **Download**.
3. **On the server's page:** Ben signs in, presses **Add from file** and chooses that
   file.

The 3 pits are now on the server too, with their photographs. On the server, each person
sees only their own pits.

## When a pit was changed on two laptops

Ben corrects a temperature in a pit that Ana has too. Meanwhile Ana corrects its snow
depth. When the copy arrives, CryoPit shows what differs and asks:

> **Which one counts?**

Press **Keep this one** under the right one. The photographs of both are kept. If the
other one has a value you need as well, note it down first and type it in afterwards.

**Not now** leaves everything as it is. Add the file again when you know.

When it comes from a drive or a cloud folder, press **Back up** on Home, then
**Choose…** beside the pit.

## When a pit is left out

CryoPit never replaces a pit when it is unsure. It says which one it left out and why,
and mostly what to do. The rest:

| It says | What to do |
|---|---|
| Pit ID … is already used here | Two different pits have the same Pit ID. Change one of them. |
| Its folder would have the same name as that of pit … here | The two Pit IDs differ only in a space, a sign or capitals, like **Pit 1** and **Pit_1**. Change one of them. |
| The folder … is in exports here, and no pit has it | Move that folder out of `CryoPit-data/exports`. |
| With the photographs in the copy this pit would have more than … | Delete photographs you do not need, here or there. |
| It was made with a newer CryoPit | Update CryoPit on the main computer. |

Then add it again.

## Good to know

- **It is as if you had typed the pits in here.** They are in this computer's database,
  and their files in `exports`. So this is also the way to a central computer in the lab.
  Is that a server where people sign in? See
  [DEPLOYMENT.md](DEPLOYMENT.md#pits-from-field-laptops).
- Deleting a pit, or a photograph, on a laptop does not delete it on the main computer.
- What you deleted does not come back by itself: not a photograph, and not a pit that you
  deleted for good. Was it a mistake? Ask someone for the pit's file, and add it.
- Keep the laptops' pits until the main computer has them and is backed up itself.
- Never copy or combine the `cryopit.db` files themselves.
