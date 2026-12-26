# Photographs

| | |
|---|---|
| **You can add** | JPEG, PNG, WebP and HEIC photos; a PDF for the pit sheet |
| **Largest file** | 10 MB |
| **Per pit** | 3 photos or 1 PDF of the sheet, 6 of the pit wall, 20 per layer, 150 in all |

**Photos are kept at full size.** CryoPit does not shrink or change them.

**iPhone photos work.** iPhones save photos as HEIC, which many programs cannot
open, so CryoPit turns them into JPEGs. Every pixel is kept, and so are the time
and place the phone recorded.

## Where to add them

Press the camera on a layer in Stratigraphy for that layer, or use Attachments
for the pit wall and the paper sheet. The same photo can go on two layers. Added twice in one
place, it is skipped, and CryoPit tells you.

**You can still correct a layer's depth.** Its photos stay with it. If you delete the
layer, they stay in Attachments under the depth it had.

## Looking at them

Attachments shows all the pit's photos, with the layer ones grouped by layer. The
arrow beside a layer's camera shows that layer's own. Press a photo to see it
full size, and press again to look closer. × removes it. A dashed edge means it is not saved with the pit yet.

## When they are saved

Until you press **Archive**, photos wait in this browser, and nowhere else.
Archive sends them and saves them with the pit. If sending fails, for example
because the connection dropped, they stay in the browser and Archive tries
again. Closing the browser does not lose them, except in a private window, where
photos last only while the page is open. Attachments then says so. Safari clears
them after seven days without use, so do not leave them waiting.

If Attachments says **in another browser**, the photo is waiting in another browser or
device. Archive from there, choose the photo again here, or cancel
it.

## Where they end up

In the pit's folder, under `uploads`. Each file name starts with the campaign,
Pit ID and date, so a stray photo can always be matched to its pit:

```text
uploads/
├── sheet/
├── pitwall/
└── stratigraphy/
    ├── 100-062cm/       one folder per layer, named by its depth
    └── 062-045cm/
```

**Back them up.** CryoPit can make the data files and the figure again. It
cannot make a photograph again. [Back up](BACKUP_RESTORE.md) on Home copies them
with their pit.
