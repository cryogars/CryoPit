# The interface

What to keep true when changing the page. CryoPit is used outdoors, in glare and
with gloves: clear labels, units on every number, large targets, few words.

## Style

- **Few words.** Labels and units say what a field is. No sentences that explain
  the form, no subtitles, no sample values in empty fields. A message appears
  when something needs attention, and says what and where.
- **Only what is needed.** A count comes with the first row, **Sort** when rows are out of
  order, the temperature chart with the first height: its faint axes wait for the readings
  (on a phone it comes with the first reading). No "0 layers".
- System font, no downloads: the page must look the same with no internet.
- Light and dark themes, both checked for contrast. The page follows the device; the
  button overrides it, and pressing it back lets the page follow again.
- Color is never the only sign. Marks have a shape or a word too.
- The app icons are drawn from `static/logo.svg`: run `python tools/build_icons.py` when it changes.
- One set of icons, in `98_icons.css`: `<i class="ic ic-camera"></i>`. Not typed characters:
  a phone turns 📷 or ⚠ into a color emoji.

## Layout

- **Top bar:** CryoPit › pit, New pit, the percentage, Archive, theme.
  **CryoPit** is the one way Home. **Archive** also says how the pit stands: blue when
  a press archives it, gray while it is blank or something it needs is missing (a press then
  lists what), "Archived" once it is (`refreshArchiveState()`). Both words hold one place, so nothing in the bar moves.
  On Home that place says how all the pits stand: "Back up", "Backing up", "Backed up", or how many are not (`renderBackup()`).
  Before it stand **Send a copy** and **Add from file**, on a phone as icons.
- **Left:** the sections, each with a dot: green complete, amber ⚠, red ✖. Profile has
  none: it is there to look at.
- **Right:** the live profile. Under 1240 px it is hidden, and what the densities come to
  stands under their table (`.live`, filled by `drawMini()`).
- **Under 960 px** the sections become a drawer behind the button at the
  left of the top bar. On a phone, New pit, Print and the theme are at its foot. Nothing
  scrolls sideways.
- **Fields** wrap by their `--min`. On a phone a field has a line to itself, or half of one
  when it is short (`class="ri half"`). The lines between fields are gaps in the card.
- **Tables** follow the room their card has, by container queries (`00_base.css`), so the same
  rules serve a phone, an iPad and a laptop with both side panels open. Headings wrap, then
  cells draw closer, then each layer or SSA reading becomes a card of its own (`.by-row`), ruled
  like the other cards and in the table's order, only the × in the corner: a cell's label is its
  heading, Top and Bottom stand out, the whole Photos box is the camera. Columns of numbers take
  what they need, and Comments (`th.rest`) the rest. A typed number is never cut.
- **The checklist** in Instruments is the same list on every screen: the name, its serial
  number once it is used, and Y/N at the right edge. No headings.
- **Identity** keeps the paper sheet's order, with all the coordinates in one card.

## Home

One search over one list, grouped by campaign, newest first. A row has the site,
location, observers, date, depth and SWE. Only problems get a label. **Not archived
yet** (Continue or Discard), **Needs attention**, **Photos to upload**, another computer's
pits to **Add** and **Recently Deleted** show only when they hold something. `/` or ⌘K searches,
↑ ↓ move, Enter opens, Esc clears.

**Backup** and **Recently Deleted** are pages within Home (`openHomePage()`), with ‹ Pits to go
back. On the Backup page the places are buttons, not radio buttons, where an arrow key alone
would start a copy. **Back up automatically** shows once a place is chosen, on the computer
CryoPit runs on. While it is off, **Back up now** stands where Home has **New pit**, gray when
there is nowhere to copy to. What went wrong stands with the place it is about, and with a pit when it
is about one. The page asks the server again while it is open, and changes only the words that
changed, so the focus stays (`_bkRows()`).

## Messages

- One voice: a plain sentence with a capital letter. What did not happen first, then why:
  "Not archived: that Pit ID already exists." No codes, no dots or arrows, no capitals for stress.
- Every message has a ×, and ✓ or ! in color when something worked or did not. On its own it goes after 6 seconds, or 12 for an error or
  an Undo. The clock stops while the pointer is on it.
- A section is called by its name in the list on the left: "chosen in LWC". No
  section signs.
- Opening a pit says nothing: the top bar already names it.
- CryoPit asks before anything that loses work, and once after a pit's first
  archive: Done, New pit or Keep editing. It asks for nothing else, in its own box,
  never the browser's, and Enter there never loses anything.

## Fields

- A number changes only when typed: scrolling and arrow keys never step it, and it has no
  stepper arrows.
- A number field takes digits, a point and a minus, whatever the keyboard (`20_tables.js`).
- `0,5` is read as 0.5. In Elevation and UTM a comma marks thousands.
- Two coordinates pasted into Latitude or Longitude, as a map gives them, fill both
  (`readCoords()`). Three numbers, or one that cannot be a latitude, fill nothing.
- Campaign holds the water year unless something else is typed. It can be emptied: the year is
  then its gray placeholder, and comes back when the field is left.
- Dates are typed `YYYYMMDD` and times `HHMM`; both are kept as ISO in the files.
- In tables, Enter and ↓ go down, ↑ goes up, and neither adds a row.
- A phone's keyboard goes away with its own key (`enterkeyhint` says next or done), with a tap
  beside the fields, and when the field scrolls out of sight (`initKeyboardAway()`). By itself
  Safari leaves it open.
- What is being typed in stays where it is on the screen when a message or the chart comes
  in above it (`holdStill()`).
- Pasted cells fill down and across from the cursor and add rows as needed. A
  heading row, blanks and `-9999` are skipped.
- A photo is shown as a picture. A word goes under it only when something is up.
- Tapping a selected pill clears it. A circle means pick one, a square pick
  several. Both are checkboxes: Tab goes past all but one of a group of radio buttons.
- Offers (**Same as last pit**, a Location, a coordinate fix) are buttons. They fill
  only what is empty or what they name, and never act by themselves.
- A row that needs something has an amber bar at its left edge and no symbol; the
  message above the table names it.
- The form's fields never carry `autocomplete="off"`: Safari empties those, without
  telling the page, when someone comes Back to it.
- Safari's Tab passes over buttons, links and checkboxes. `reachByTab()`
  (`95_accessibility.js`) gives each a `tabindex`, also those added later, so Tab stops
  at the same places in every browser.
- A choice that cannot be right is dimmed, not refused later: no type of
  precipitation when its rate is None.

## Paper

Printing builds its own sheet from what the form holds (`88_print.js`, `99_print.css`) and
takes it away afterwards. A new field is printed without further work. Only what was
recorded is printed: no empty fields, no unchosen options, no buttons. The first page is the
pit and its figure, the next its measurements. Black on white in either theme. ⌘P waits for
the figure; the browser's own Print menu cannot, and prints the figure only if it is drawn.
Home prints its list.

## Drafts

Every edit is saved in the browser within half a second, at once when the page is
left, and restored at the next visit. Archive and New pit clear it. If the browser
cannot save, the page says so. The browser keeps one draft, so a second tab with work
of its own says that too. What a browser puts back into the boxes by itself, after
Back or with yesterday's tabs, is never used: it can be another pit's.

## Accessibility

- Every control has a name; table cells are named by column and row.
- Focus is always visible: one ring, inside a card's edge so that its round corners never
  cut it. It is round where the card is and square at every other corner (`followTheCard()`).
  Pills keep their real checkbox. Dropdowns are drawn by the page: Safari's own show no focus.
- `prefers-contrast`, `prefers-reduced-motion`, zoom and print all work.
- Scripts that improve the look must not read, change or send field values.
