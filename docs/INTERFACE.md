# CryoPit interface contract

This document describes CryoPit's presentation and interaction contract. Interface
changes must preserve the scientific fields, calculations, validation rules, archive
semantics, attachment consistency, ownership model, and API contracts unless those
behaviors are deliberately changed and tested elsewhere.

## Field-use priorities

CryoPit is designed for a laptop or tablet used outdoors, often in glare and
with gloves. The interface therefore favors legible labels, explicit units,
large touch targets, restrained density, visible record state, and actions that
remain distinguishable in both light and dark themes.

The command bar starts with a breadcrumb, **CryoPit › pit ID** ("New pit"
until Site and Date give one), then Download, Archive or Archive Changes,
theme, and server status. **CryoPit** (logo and name) is the one way Home.
**New pit** starts one from Home and from inside a pit: in the bar, or on a
phone in the section drawer. It is not shown while the form is still a blank
new pit. It asks only when something would be lost: work not yet archived, an
archived pit's changes included, gets **Archive, then new pit**, **Discard**
or **Cancel**; if the archive is blocked, the pit stays open and says why. An
archived pit with nothing changed is left without a question.
The pit crumb and the pit actions appear only in the pit form, not on
Home, as does the ☰ section-list button on narrow screens; the browser tab
names the open pit too. On a phone the name shortens to the logo and a long
pit ID to "…".

Home is the list of pits: a **Pits** title with **New pit**, one search field,
then every archived pit, grouped by the campaign it was archived under: the
campaign with the newest pit first, and newest observation first within each.
Changing a pit's Campaign and archiving moves it to that group. A row leads
with the site name, then location and observers, with the date on the right,
and beneath it the total depth and the SWE the pit's density CSV reports. At
its left stand the pit's layers, surface at the top, in the ICSSG colours: a
depth with no layer recorded is blank, and a pit with none has an outline. The
pit that is open is marked *open*.
Only problems get a label (photos to upload, files missing). When a search
matched something the list does not show (the Pit ID, the recorder), the row
says so; matches are highlighted, in a campaign's heading too.
`/` or ⌘K moves to the search, ↑ and ↓ through the list, Enter opens the first
match, and Esc clears the search. More pits load as the list scrolls. Coming
back from a pit keeps the search and the place in the list. Inside a pit, the
sidebar lists only that pit's sections; finding another pit happens on Home.
**Continue** (work in the form that is not archived), **Needs attention** (an interrupted
archive, missing attachment files) and **Photo queue** (photos queued in this
browser, or browser storage unable to keep them) appear above the list only
when they have something, and step aside while a search is showing results.
**Recently Deleted** follows the list, also only when it holds a pit: its own
page, where each deleted pit shows the days it has left, with **Restore** and
**Delete** (for good, after asking). An archived pit's form ends with **Delete
Pit**, which asks first and moves the pit there: out of the list and the
archive at once, restorable whole, revisions and photos included, for 30
days, then removed. Before the first pit, Home shows the first steps in place
of the search and the list. A pit whose archive needs recovery cannot be deleted
until it is recovered. Deleting is editing: with `CRYOPIT_ENABLE_EDIT` off
there is no Delete Pit and no Recently Deleted.
Home's footer, at the bottom of the window, credits CryoPit's designers
(the CryoGARS group at Boise State University, linked to cryogars.com). Behind institutional sign-in (`CRYOPIT_TRUST_PROXY_AUTH=true`)
it also notes that only the signed-in identity's pits appear; on a laptop,
where there is no sign-in and every pit appears, that note is left out.
Continue names the open pit as the list does (site, then location and date);
its button reads **Continue**, announced as Continue draft for unarchived work
and Continue record for a reopened pit.

**Drafts.** Every edit in any section is saved to the browser half a second
after typing stops, so a refresh, crash, or closed tab never loses work. On the
next load the draft is restored if it differs from a blank form in any field
(the configured campaign and other defaults do not count) and the form shows
*"● draft restored — not saved"*. A draft is browser-local until **Archive**;
it is cleared by Archive or **New pit**. If the browser refuses to save a
draft (storage full, or blocked by its privacy settings), an error message says
so once, so nobody relies on a refresh being safe; another message says when
saving works again.
Primary accent controls use a theme-specific foreground token so their labels
remain readable at rest, on hover, and under keyboard focus.

## Offline visual operation

The form uses the platform's system font in sentence case; figures use its
fixed-width digits, so a column of readings lines up. It makes no remote
font request, so loss of network connectivity does not alter form metrics or
remove the intended hierarchy. Scientific and coordinate libraries already ship
with the application.

## Number fields

A number changes only when someone types it. Scrolling over a field, or ↑ and
↓ in it, never steps its value. A decimal comma is taken as a point (`0,5` is
0.5), except in Elevation and the UTM fields, where a comma after the first
digits marks thousands (`3,050`). A table row removed with × that held
anything can be put back with **Undo**.

## Form hierarchy

Each scientific section retains its stable number, title, fields, IDs, and
collection behavior. A section heading is its number and title; there are no
subtitles. Field cards and table headings expose labels and units before values.

Completion is said in two places: the sidebar's pip per section (green when
complete, amber or red when it has warnings or blockers), and the top bar's
percentage, a button that opens what is left. That panel lists first what
Archive needs (§1's required fields still blank, then every ✖), each line
going to its field, and then the rest of a full pit, which Archive does not
wait for. A refused Archive or Download opens it. A section header carries a glyph only when something needs
attention (⚠ or ✖), and keeps it while the section is collapsed. Headers hold
no buttons: a table's Sort, the §7 "ρ per layer" switch and §6 "Copy intervals
from density" sit in the table's footer beside its Add button. The sidebar
marks the section at the top of the form as it scrolls.

A field's label sits inside its card, above the value, and the whole card
shows focus. §4 draws the readings as they are typed, in a chart beside the
table (above it on a phone): 0 °C dashed, the snow surface and the ground
marked, a reading outside its usual range amber and one that blocks Archive
red. Clicking a point moves to its row. §10's title box shows the title the
figure will get when it is left blank.

§1's date is typed `YYYYMMDD`, as the file names have it, whatever the
computer's region, and read back under the field: *Tue 10 Feb 2026*. A
pasted `2026-02-10` is taken too. The form and the files keep `YYYY-MM-DD`.

Under §1's coordinates, the place they are in, in words: *Colorado, United
States · 39.0300° N, 108.0600° W*, or the border when the pit is within a
few km of one. A minus sign left off, latitude and longitude swapped, or a
GPS's latitude band read as the hemisphere (Grand Mesa is `12S` on a GPS,
and S here means south) puts the pit somewhere it cannot be: the place turns
amber, §1's box says what looks wrong (see [VALIDATION.md](VALIDATION.md)),
and the change that would put it right is a button away (*In zone 12N, it is
under 1 km from Grand Mesa, CO.* **Use 12N**). The zone field also takes a
GPS's band (`11T`) as the hemisphere it lies in, and says so under the field.
When the coordinates agree with the Location, the line says how far they are
from it. The Location's list holds the four sites CryoPit knows and, under
*Used before*, the Locations of archived pits, each with the median of its
pits' coordinates; all are checked alike, at 50 km. With no Location chosen,
one within 50 km is offered (**Set as Location**). A Location typed under
Other is checked by the state, province or country it ends in (*Togwotee
Pass, WY*). The outlines, US states, Canadian provinces and every country, are
[Natural Earth](https://www.naturalearthdata.com)'s (public domain),
simplified to a few km and fetched once from the server, so this works with
no internet in the field. `python tools/build_places.py` rebuilds them.

A reopened pit is named in the top bar: its Pit ID, "archived" or "changes
not archived", and **Archive Changes**. Opening another pit from Home asks
only when this one holds work not yet archived, as **New pit** does. A banner below the bar appears only when an archive
needs recovery.

Archive Changes names the revision the form opened (`base_revision_id`). If
the pit was archived from another window or device since, with other content,
nothing is archived until the user says to replace that version; Cancel keeps
the edits in the form. A retry of the form's own save, or the same edit made
twice, goes through.

The presentation enhancement layer may add accessible names, CSS classes, and
measured layout variables. It must not collect, validate, calculate, archive, upload,
delete, or mutate field values.

## Responsive behavior

The desktop layout retains the section index, form, and live-profile rail. The
top bar's ☰ (or ⌘/Ctrl + \\) is the one control for the index at every width:
on wide screens it shrinks the index to its section numbers, and below 900 px,
where the index is a drawer, it opens and closes the drawer. At
intermediate widths the rail and workspace cards reorganize to protect form
space. Narrow layouts collapse secondary command text while preserving named
controls and minimum touch targets. On a phone the top bar keeps the pit's
name, the completion percentage and Archive; Download and the light/dark
switch move to the foot of the ☰ drawer. Below 1100 px the archive state is a
coloured dot, its words in the tooltip. The page must not rely on horizontal
scrolling for primary form use.

## Accessibility

- Native labels remain authoritative; the enhancer labels controls only when a
  usable accessible name is absent.
- Table inputs receive a column-and-row name.
- In the Temperature, Density, LWC/Permittivity, Stratigraphy and SSA tables, Enter and ↓ move to the same editable input in the next existing row, and ↑ to the one before. They never create a row or submits the form; Tab and Shift+Tab retain native horizontal navigation.
- Every pill group follows one rule: tap to select, tap the selected pill again to unselect. A pill's mark says which kind of group it is, as on a paper form: a circle for pick-one (a native radio; selected, it gets a dot) and a square for pick-several (a native checkbox; selected, it gets a tick). Pick-one groups are enhanced to unselect, since a native radio cannot be unselected; pick-several groups do it natively. With the keyboard, arrow keys move a pick-one choice and Space on the selected pill unselects it.
- Keyboard focus is visible and is not represented by colour alone.
- Attachment states combine text, shape, and colour.
- `prefers-contrast: more` strengthens boundaries and focus treatment.
- `prefers-reduced-motion: reduce` disables nonessential movement.
- Print rules remove application chrome and preserve the scientific record.
- Browser zoom and long institutional names must not create horizontal page
  overflow.

## Lifecycle banners

The recovery banner is fixed beneath the command bar. Its
actual rendered height is measured into `--lifecycle-banner-h`, and the form
shell is offset by that amount. This prevents overlap when text wraps at narrow
widths or under browser zoom.

## Update notice

When CryoPit's code changes on disk while it runs, it keeps serving the page
built with the code it runs, and one line at the bottom centre says "CryoPit
was updated. Restart it to use the new version." It sits above the page and
beneath the phone's section drawer, the pickers, panels and toasts; while it
shows, Home and the form gain room at their end so their last row scrolls
clear of it.

## Testing

Source-level and lightweight runtime tests cover offline assets, workspace
hierarchy, section headings, accessible names, populated-state behavior, lifecycle
banners, responsive rules, theme completeness, contrast, reduced motion, and print.
The DOM assertion floor remains mandatory, and representative layouts are also
exercised in a real Chromium runtime.

### Toggle-card focus geometry

Weather, ground-observation, vegetation, and density-cutter options retain native radio/checkbox controls. The invisible native control fills the complete pill card rather than using a one-pixel focus target. This preserves keyboard and screen-reader behavior and prevents browsers from scrolling a field card merely to reveal the focused control.

Weather uses native checkboxes because conditions can change during one pit.
Every checked precipitation-rate, precipitation-type, sky, and wind value is
recorded. `None` is exclusive within precipitation rate and type. Like every
pill, a selected one is unselected by tapping it again.
