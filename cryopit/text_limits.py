"""How long the form's text fields may be, defined once for the server's
validation (repository.py), the page (web.py writes them into the JS, where
they become each field's maxlength) and the CRYOPIT_CAMPAIGN check (config.py).

Without them a 30,000-character location took 11 s to draw into the figure
while every other archive waited for the storage lock, and a Pit ID of a few
hundred characters left its pit pending: "File name too long".
"""
# The campaign and the Pit ID name every file and folder of a pit
# ({campaign}_{Pit ID}_{date}_{parameter}_v01_0.csv), so together they stay
# well inside the 255-byte limit on a file name.
NAME_MAX = 64
# Any other one-line field: names, places, serial numbers, the figure title.
TEXT_MAX = 200
# The four comment boxes.
NOTE_MAX = 5000

TEXT_LIMITS = {"name": NAME_MAX, "text": TEXT_MAX, "note": NOTE_MAX}
