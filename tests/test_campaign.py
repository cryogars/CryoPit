"""A pit's campaign follows its own date, unless CRYOPIT_CAMPAIGN is set.

Before, a blank campaign became today's water year as of the server's last
restart: February 2026 sheets typed up in December 2026 were archived as
WY2027, and a server started in September kept saying WY2026 into November.
Now, without CRYOPIT_CAMPAIGN, a pit with no campaign of its own gets the
water year of its date (Oct 1 - Sep 30, named for the year it ends), in the
export folder, the CSV header and the database alike. With CRYOPIT_CAMPAIGN
set, every such pit gets that fixed name. A campaign the pit carries always
wins.

The configured case needs CRYOPIT_CAMPAIGN at import time, so this file runs
itself a second time in a child process with it set.

Run:  python3 tests/test_campaign.py
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CONFIGURED = os.environ.get("CRYOPIT_CAMPAIGN", "")
TMP = Path(tempfile.mkdtemp(prefix="cryopit-campaign-"))
os.environ.update({
    "CRYOPIT_DATA_DIR": str(TMP),
    "CRYOPIT_ENABLE_EDIT": "true", "CRYOPIT_TRUST_PROXY_AUTH": "false",
    "CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE": "10000", "CRYOPIT_RATE_LIMIT_EXPORTS_PER_MINUTE": "10000",
})

from cryopit import make_app  # noqa: E402
import cryopit.web as web  # noqa: E402
from cryopit.config import campaign_for, current_water_year  # noqa: E402

web._render_figures = lambda payload: (b"png", b"pdf")
client = make_app().test_client()
TOKEN = re.search(r"const CSRF_TOKEN = '([^']+)'", client.get("/").get_data(as_text=True)).group(1)
TODAY_WY = f"WY{current_water_year()}"

passed = failed = 0


def check(cond, label):
    global passed, failed
    print(("PASS " if cond else "FAIL ") + label)
    passed += bool(cond)
    failed += not cond


def pit(pid, date, campaign=None):
    meta = {"pit_id": pid, "location": "Grand Mesa, CO", "site": "GM1", "date": date,
            "total_depth": 100, "recorded_by": "Ann", "surveyors": "Ben",
            "density_resolution_method": "interval_precedence"}
    if campaign is not None:
        meta["campaign"] = campaign
    return {"meta": meta, "weather": {}, "ground": {},
            "temperature": [{"height": 100, "temp": -5}, {"height": 0, "temp": -1}],
            "stratigraphy": [{"top": 100, "bottom": 0, "gtype": "RG", "hardness": "1F", "wetness": "D"}],
            "attachment_manifest": []}


def archive(p):
    r = client.post("/api/archive", json=p, headers={"X-CryoPit-CSRF": TOKEN})
    body = r.get_json()
    assert r.status_code == 200 and body.get("ok"), body
    return body


def recorded(pid):
    """(export folder name, CSV '# Campaign' value, campaign in the pit list)"""
    folder = next((TMP / "exports").glob(f"*_{pid}_*"))
    csv = next(folder.rglob("*_siteDetails_*.csv")).read_text(encoding="utf-8")
    header = re.search(r"^# Campaign,([^\r\n]*)", csv, re.M)
    pits = client.get("/api/pits?q=" + pid).get_json()["pits"]
    return folder.name, header.group(1) if header else None, pits[0]["campaign"]


if not CONFIGURED:
    # the rule itself, at both edges of the water year
    for d, wy in (("2026-09-30", "WY2026"), ("2026-10-01", "WY2027"), ("2026-01-01", "WY2026"),
                  ("2025-12-31", "WY2026"), ("2026-10-01T09:30", "WY2027")):
        check(campaign_for({"date": d}) == wy, f"a pit dated {d} belongs to {wy}")
    check(campaign_for({"date": "not a date"}) == TODAY_WY, "an unreadable date falls back to today's water year")
    check(campaign_for({}) == TODAY_WY, "no date falls back to today's water year")
    check(campaign_for({"date": "2026-02-10", "campaign": "  SnowEx  "}) == "SnowEx",
          "a pit's own campaign always wins")
    check(campaign_for({"date": "2026-02-10", "campaign": "   "}) == "WY2026", "a blank campaign counts as none")

    # end to end: sheets typed up later land in the pit's own year
    archive(pit("LATE", "2026-02-10"))
    folder, header, listed = recorded("LATE")
    check(folder.startswith("WY2026_LATE_"), f"a Feb 2026 pit with no campaign is archived as WY2026 ({folder})")
    check(header == "WY2026", f"its CSV header says WY2026 ({header})")
    check(listed == "WY2026", f"the pit list shows it under WY2026 ({listed})")
    archive(pit("OCTOBER", "2026-10-05"))
    check(recorded("OCTOBER")[0].startswith("WY2027_"), "an October pit belongs to the next water year")
    archive(pit("NAMED", "2026-02-10", "SnowEx2026"))
    check(recorded("NAMED") [0].startswith("SnowEx2026_"), "a campaign the crew typed is kept")

    # the configured case, in a fresh interpreter
    child = subprocess.run([sys.executable, __file__], env={**os.environ, "CRYOPIT_CAMPAIGN": "GrandMesa26"},
                           capture_output=True, text=True, timeout=300)
    print(child.stdout, end="")
    check(child.returncode == 0, "with CRYOPIT_CAMPAIGN set: all checks pass" + (
        "" if child.returncode == 0 else "\n" + child.stderr[-2000:]))
else:
    check(campaign_for({"date": "2026-02-10"}) == CONFIGURED, "[configured] a pit with no campaign gets CRYOPIT_CAMPAIGN")
    check(campaign_for({"date": "2026-10-05"}) == CONFIGURED, "[configured] whatever its date")
    check(campaign_for({"campaign": "Other"}) == "Other", "[configured] a pit's own campaign still wins")
    archive(pit("CONF", "2026-10-05"))
    folder, header, listed = recorded("CONF")
    check(folder.startswith(CONFIGURED + "_") and header == CONFIGURED and listed == CONFIGURED,
          f"[configured] folder, CSV and pit list all use {CONFIGURED} ({folder}, {header}, {listed})")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
