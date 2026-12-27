# Checks and messages

CryoPit checks a pit while you fill it in and marks what looks wrong:

| Mark | Meaning |
|---|---|
| ✖ red | Cannot be right. Archive waits until it is fixed. |
| ⚠ amber | Unusual. Have a look; you can still archive. |

The message is at the top of its section and says which reading it means. The
section is marked in the list on the left too. If you press Archive too early,
a list opens with everything it is waiting for, and each line takes you there.

**Archive needs** a location, site, date, Pit ID, who recorded the pit and who
observed it, and no ✖. Everything else can be added later.

A value exactly on a limit is accepted. Something that is no number where one is
expected, such as `0.5-1`, is ✖.

## Identity

| What | Mark | Note |
|---|---|---|
| Pit ID longer than 24 characters | ✖ | The Pit ID is part of every file's name, and Windows cannot open files with very long names. |
| Pit ID almost the same as another pit's on that date, such as `Pit 1` and `Pit_1` | ✖ | Both would be saved in the same folder. |
| A date that does not exist | ✖ | Type it as `20260210`. |
| A date after today | ⚠ | Archive asks whether it is right. If it is, the clock of this computer or phone may be wrong. |
| A time that is not 24-hour `HHMM` | ✖ | Also in Temperature and SSA. |
| A time before 07:00 | ⚠ | Was 0530 meant to be 1730? |
| Total depth below 0 or above 1200 cm | ✖ | |
| Total depth above 500 cm | ⚠ | Is it in centimeters, not millimeters? |
| No total depth, though densities are entered | ⚠ | SWE then counts from the highest cut or layer. |
| Slope outside 0–90° | ✖ | |
| Elevation outside −430 to 8850 m | ✖ | |
| Latitude beyond 90° or longitude beyond 180° | ✖ | Often the two are swapped. |
| A UTM zone without N or S | ✖ | Type it as `12N`. |
| Coordinates more than 50 km from the Location | ⚠ | When you pick the Location from the list. |
| Coordinates in another state or country than the Location | ⚠ | When you type the Location with its state or country at the end, as in *Togwotee Pass, WY*. |
| Coordinates at sea | ⚠ | |
| Easting and northing swapped | ⚠ | An easting has 6 digits, a northing usually 7. |

When a small change would put the coordinates right, such as a missing minus
sign, a button under them makes it.

## Weather

Choose everything you saw, since weather changes while a pit is open. For
precipitation, **None** cannot go with another choice. When the rate is None, the
type is None too; with any other rate, it cannot be.

## Ground

| Interval board | Mark | Note |
|---|---|---|
| Depth or SWE of 0 or less, or depth above 1200 cm | ✖ | |
| Density outside 1–917 kg/m³ | ✖ | 917 is solid ice. |
| Depth greater than the pit's total depth | ⚠ | It can be right: wind can leave more snow at the board. |
| Only one of depth, SWE and density | ⚠ | Two are needed to work out the third. Archive asks about it too. |

## Temperature

| What | Mark | Note |
|---|---|---|
| Height more than 10 cm above the surface, or more than 10 cm below the ground | ✖ | |
| Height up to 10 cm above the surface | ⚠ | It can be right: the surface is rarely flat. |
| Below −40 °C or above +10 °C | ✖ | Is a minus sign missing, or is it in °F? |
| −40 to −25 °C, or +1 to +10 °C | ⚠ | |
| Readings that stop short of the ground or the surface | ⚠ | |
| Profile end before its start, or start before Pit open | ⚠ | |

A height from −10 to 0 cm is a soil temperature. The file says so.

## Density

| What | Mark | Note |
|---|---|---|
| Top not above the bottom | ✖ | |
| More than 10 cm above the surface, or below the ground | ✖ | |
| Up to 10 cm above the surface | ⚠ | SWE leaves out the part above the total depth. |
| Outside 1–917 kg/m³ | ✖ | |
| Outside 50–700 kg/m³ | ⚠ | It can be right: an ice layer can be above 700. |
| Profiles more than 25% above and below their mean | ⚠ | Such as 200 and 340 kg/m³. |
| Intervals that overlap | ⚠ | [How overlaps are handled](DENSITY.md) |
| Intervals that stop short of the ground or the surface | ⚠ | |

## LWC (liquid water content)

Tops and bottoms follow the rules in Density.

| What | Mark | Note |
|---|---|---|
| Permittivity of 1 or less, or above 12 | ✖ | Air is 1; slush is about 12. |
| Intervals that stop short of the ground or the surface | ⚠ | |
| Readings with no sensor chosen | ⚠ | Choose it in LWC, or mark Digital LWC in Instruments. |

## Stratigraphy

Tops and bottoms follow the rules in Density, and so does a layer's own density.

| What | Mark | Note |
|---|---|---|
| A layer with no grain type, hardness or wetness | ⚠ | It stays blank in the files. CryoPit never guesses. |

## SSA

| What | Mark | Note |
|---|---|---|
| Height more than 10 cm above the surface, or below the ground | ✖ | |
| Height up to 10 cm above the surface | ⚠ | |
| Calibration values with no instrument chosen | ✖ | |

## Instruments and tasks

Each of the two lists is done when one row says Yes, or when you tick **No
instruments used** or **No tasks done**. Some rows fill themselves in and lock:
attached photos, SSA readings and the sensor chosen in LWC show that
something was used.

## Photographs

| What | Mark | Note |
|---|---|---|
| Not a JPEG, PNG, WebP or HEIC, or a PDF for the pit sheet | ✖ | |
| Over 10 MB | ✖ | |
| More than 20 on a layer, 6 of the pit wall, 3 of the sheet, or 150 in all | ✖ | |
| The same photo twice in one place | | Skipped, and CryoPit says so. |

## Blank cells

- **A height with no reading** is fine while you work. It is left out when you
  archive, and CryoPit lists what it leaves out and asks first.
- **A reading with no height** gets a ⚠, because nobody can tell where it
  belongs.
- **A row with some of its readings** is kept. In the files, `-9999` stands for
  a value that was not measured, as SnowEx does it.

## Not checked

Grain size, notes, SSA calibration values, and most of the weather and ground
choices.
