"""Visual-system, responsive, and accessibility regression checks."""
from __future__ import annotations

import ast
import html
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "cryopit/templates/base.html").read_text(encoding="utf-8")
WORKSPACE = (ROOT / "cryopit/templates/workspace.html").read_text(encoding="utf-8")
CSS = (ROOT / "cryopit/static/css/95_interface.css").read_text(encoding="utf-8")
CSS_BASE = (ROOT / "cryopit/static/css/00_base.css").read_text(encoding="utf-8")
CSS_HOME = (ROOT / "cryopit/static/css/96_home.css").read_text(encoding="utf-8")
JS = (ROOT / "cryopit/static/js/95_accessibility.js").read_text(encoding="utf-8")
UI_JS = (ROOT / "cryopit/static/js/40_ui.js").read_text(encoding="utf-8")
SECTIONS = list((ROOT / "cryopit/templates/sections").glob("*.html"))


def test_no_two_scripts_define_the_same_function():
    """The scripts are served as one, so a second function of the same name
    replaces the first without a word."""
    names = [n for f in sorted((ROOT / "cryopit/static/js").glob("*.js"))
             for n in re.findall(r"^(?:async )?function\*? *([\w$]+)", f.read_text(encoding="utf-8"), re.M)]
    assert len(names) > 300, len(names)
    assert not (twice := sorted({n for n in names if names.count(n) > 1})), twice


def test_sections_are_called_by_name():
    """People read "Density", as the list on the left says, not a section sign."""
    sign = re.compile(r"§|\\u00a7|&sect;")
    code = ROOT / "cryopit"
    for f in code.glob("templates/**/*.html"):
        text = re.sub(r"<!--.*?-->|\{#.*?#\}", "", f.read_text(encoding="utf-8"), flags=re.S)
        assert not sign.search(text), f.name
    for f in code.glob("static/js/*.js"):
        text = re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)
        text = re.sub(r"(^|\s)//.*", "", text)
        assert not (m := sign.search(text)), (f.name, text[max(0, m.start() - 60):m.end() + 20])
    for f in code.glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                assert "§" not in n.value, (f.name, n.value)
    for f in [ROOT / "README.md", *(ROOT / "docs").rglob("*.md")]:
        assert not sign.search(f.read_text(encoding="utf-8")), f.name


def test_what_the_guides_say_to_press_exists():
    texts = [f.read_text(encoding="utf-8") for f in (ROOT / "cryopit").rglob("*")
             if f.suffix in (".html", ".js", ".template")]
    program = re.sub(r"<[^>]+>", "", html.unescape("\n".join(texts)))      # Archive<span> Changes</span>
    system = {"Open", "Open Anyway", "More info", "Run anyway", "Allow", "Share", "Add to Home Screen",
              "Start CryoPit"}      # of the Mac, Windows, the iPhone; and a file
    pressed = set()
    for f in [ROOT / "README.md", *(ROOT / "docs").rglob("*.md")]:
        text = " ".join(f.read_text(encoding="utf-8").split())
        for name in re.findall(r"(?:[Pp]ress|[Cc]hoose|, then) \*\*([^*]+)\*\*", text):
            pressed.add(name)
            assert name in system or name in program, f"{f.name}: there is no {name} to press"
    assert {"Archive", "Archive Changes", "Send a copy", "Add from file", "Back up"} <= pressed


def test_the_nginx_examples_let_photographs_through():
    # nginx refuses more than 1 MB unless it is told otherwise, and holds the sign-in check
    # to that too: a limit inside "location /" lets no large photograph through.
    limit = re.search(r"^CRYOPIT_MAX_BODY_MB=(\d+)", (ROOT / ".env.production.example").read_text(encoding="utf-8"), re.M)
    for name in ("docs/DEPLOYMENT.md", "docs/nginx-auth-request.conf"):
        [server] = re.findall(r"^server \{\n(.*?)^\}", (ROOT / name).read_text(encoding="utf-8"), re.M | re.S)
        whole_server = re.split(r"^\s*location ", server, maxsplit=1, flags=re.M)[0]
        assert f"client_max_body_size {limit[1]}m;" in whole_server, name


def test_no_remote_font_dependency():
    assert "fonts.googleapis.com" not in BASE
    assert "fonts.gstatic.com" not in BASE
    assert "ui-sans-serif" in CSS and "ui-monospace" in CSS


def test_mobile_and_browser_metadata_are_present():
    assert 'name="viewport"' in BASE
    assert 'name="theme-color"' in BASE
    assert 'name="color-scheme"' in BASE


def test_a_number_has_no_stepper_arrows():
    # Safari shows them all the time; one press made a total depth of 112 into 113
    assert re.search(r"^input\[type=number\]\{appearance:textfield;", CSS, re.M)
    assert re.search(r"^input\[type=number\]::-webkit-inner-spin-button,\n"
                     r"input\[type=number\]::-webkit-outer-spin-button\{-webkit-appearance:none;", CSS, re.M)


def test_the_app_icons():
    static = ROOT / "cryopit/static"
    assert '<link rel="apple-touch-icon" href="/static/icon-180.png">' in BASE
    assert '<link rel="manifest" href="/static/app.webmanifest"' in BASE
    app = json.loads((static / "app.webmanifest").read_text(encoding="utf-8"))
    assert app["name"] == "CryoPit" and app["start_url"] == app["scope"] == "/"
    for name in ["icon-180.png", *(i["src"] for i in app["icons"])]:
        png = (static / name).read_bytes()
        width, height, _, colour = struct.unpack(">IIBB", png[16:26])
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and f"{width}x{height}" == "x".join([name[5:8]] * 2), name
        assert colour != 6, f"{name}: an iPhone paints a see-through icon black"
    # the drawing area once ended inside the logo's outer dots, which were cut flat
    logo = (static / "logo.svg").read_text(encoding="utf-8")
    left, top, width, height = map(float, re.search(r'viewBox="([^"]+)"', logo)[1].split())
    dots = re.findall(r'<circle cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"', logo)
    assert len(dots) == 9
    for x, y, r in (map(float, dot) for dot in dots):
        assert left <= x - r and x + r <= left + width and top <= y - r and y + r <= top + height, (x, y)


def test_home_has_clear_actions_and_no_badges():
    # Minimal Home page: no "Field workspace" kicker, no feature badges.
    for gone in ("workspace-assurance", "Owner-scoped", "Offline-capable",
                 "Recoverable archive", "Field workspace"):
        assert gone not in WORKSPACE, gone
    # One way Home: the CryoPit crumb. No Home button, no group label.
    assert '<nav class="tb-brand" aria-label="Breadcrumb">' in BASE
    assert 'id="workspace-btn"' not in BASE and ">Home<" not in BASE and "RESEARCH_GROUP" not in BASE
    assert 'id="workspace-new"' in WORKSPACE
    # One way to find a pit to edit (the search on Home), and one name for a new pit.
    assert WORKSPACE.count('type="search"') == 1 and 'id="workspace-find"' not in WORKSPACE
    assert "Find pit to edit" not in WORKSPACE and "Start New Pit" not in WORKSPACE + BASE


def test_section_headings_are_number_and_title():
    assert len(SECTIONS) == 11
    for path in SECTIONS:
        text = path.read_text(encoding="utf-8")
        assert '<span class="sec-heading">' in text, path.name
        # the number and title name a section; subtitles only restated them
        assert 'sec-subtitle' not in text, path.name


def _section(name):
    return next(p for p in SECTIONS if p.name.endswith(name)).read_text(encoding="utf-8")


def test_labels_say_what_they_hold():
    """Headings carry units; no note restates what a label already says."""
    strat = _section("_stratigraphy.html")
    for heading in ("Top (cm)", "Bottom (cm)", "Grain min (mm)", "Grain max (mm)",
                    "Grain avg (mm)", "Grain type", "Hardness", "Wetness"):
        assert re.search(rf"<th[^>]*>{re.escape(heading)}</th>", strat), heading
    # Headings are sentence case: nothing in the form is upper-cased, so a rho
    # in a heading cannot turn into a capital that reads as P.
    assert strat.count('<span class="sym">ρ</span>') == 3
    form_css = "".join((ROOT / "cryopit/static/css" / n).read_text(encoding="utf-8")
                       for n in ("00_base.css", "95_interface.css"))
    assert "text-transform:uppercase" not in form_css
    for gone in ("<th>Bot</th>", "<th>Gmin</th>", "<th>Wet</th>", "per layer, "):
        assert gone not in strat, gone
    assert "Extra = Profile C" not in _section("_density.html")
    lwc = _section("_lwc.html")
    assert "Permittivity profiles A and B" not in lwc and "pulls the same top/bottom" not in lwc
    # The rail's labels are words, not symbols: when they were upper-cased,
    # "ρ bulk" read as "P BULK".
    rail = (ROOT / "cryopit/templates/rail.html").read_text(encoding="utf-8")
    assert "<span>Density</span>" in rail and "ρ" not in rail
    rail_js = (ROOT / "cryopit/static/js/75_rail.js").read_text(encoding="utf-8")
    assert "layer ρ" not in rail_js and "est · gap-filled" not in rail_js
    # The sidebar starts with its sections: no "HIDE" word, no title row, no
    # collapse row. The top bar's ☰ is the one control for the list.
    assert "index-title" not in BASE and "content:'HIDE'" not in CSS_BASE
    assert "idx-collapse" not in BASE + CSS + CSS_BASE
    assert 'onclick="toggleSections()"' in BASE and 'aria-label="Collapse the section list"' in BASE


def test_density_setup_controls_share_one_compact_row():
    identity = (ROOT / "cryopit/templates/sections/01_identity.html").read_text(encoding="utf-8")
    density = (ROOT / "cryopit/templates/sections/05_density.html").read_text(encoding="utf-8")
    temperature = (ROOT / "cryopit/templates/sections/04_temperature.html").read_text(encoding="utf-8")
    form_io = (ROOT / "cryopit/static/js/50_form_io.js").read_text(encoding="utf-8")

    assert "Density cutter (cc)" not in identity
    for cutter_id in ("dc100", "dc250", "dc1000"):
        assert f'id="{cutter_id}"' not in identity
        assert f'id="{cutter_id}"' in density

    assert '<div class="row" style="margin-bottom:16px">' in density
    # filling from total depth lives under the table, beside "+ add"
    for html, kind, fn in ((temperature, "t", "autofillTemp"), (density, "d", "autofillDensity")):
        assert "Auto-fill depths" not in html and "generate from total depth" not in html
        foot = html.split('<div class="table-actions">', 1)[1]
        assert foot.index(f"addRow('{kind}')") < foot.index(f'onclick="{fn}()"') < foot.index(f'id="{kind}-interval"')
        assert "Fill every" in foot and '<option value="10">10</option>' in foot
    assert "Density resolution method" in density
    assert 'id="density-method"' in density
    assert '>Interval precedence</option>' in density
    assert '>Depth-grid averaging</option>' in density
    assert 'Interval averaging' not in density   # removed: two methods remain
    assert "(current)" not in density and "(recommended)" not in density
    assert "density_resolution_method:gv('density-method')," in form_io
    assert "sv('density-method',m.density_resolution_method);" in form_io
    # The two setup controls come before the density table: cutter, then method.
    assert density.index("Density cutter (cc)") < density.index("Density resolution method") < density.index('<div class="pw">')


def test_empty_fields_start_empty():
    """No sample values, no "—" in fields you type in, no setting to bring
    examples back: a sample-looking value in an empty field reads as data."""
    sources = {rel: (ROOT / rel).read_text(encoding="utf-8") for rel in (
        "cryopit/config.py", "cryopit/web.py", "cryopit/static/js/00_core.js",
        "cryopit/static/js/20_tables.js", "cryopit/static/js/80_layer_density.js",
        "docs/CONFIGURATION.md", ".env.example", ".env.production.example")}
    sources.update({p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8")
                    for p in (ROOT / "cryopit/templates/sections").glob("*.html")})
    for rel, text in sources.items():
        for gone in ("SHOW_EXAMPLE_PLACEHOLDERS", "examplePlaceholder", "data-example-placeholder"):
            assert gone not in text, f"{gone} is still in {rel}"

    identity = sources["cryopit/templates/sections/01_identity.html"]
    tables = sources["cryopit/static/js/20_tables.js"]
    assert '<input type="number" id="elev">' in identity
    assert 'oninput="onPitEdit()"></div>' in identity        # Pit ID starts empty
    assert '<input id="lwc-sn"' in sources["cryopit/templates/sections/06_lwc.html"]
    assert 'placeholder="—"' not in sources["cryopit/templates/sections/08_ssa.html"]
    assert '<td><input type="number" step="0.001"></td>' in tables   # Permittivity B
    # The density average is a readout: "—" there means nothing to calculate yet.
    assert tables.count('<td class="avg"><input readonly placeholder="—" tabindex="-1"></td>') == 2
    # Prompts that say what goes in a field stay; nothing else stands in an empty one.
    said = {hint for text in sources.values() for hint in re.findall(r' placeholder="([^"]*)"', text)}
    assert said == {"Your name", "Name, state or country", "if different from recorder", "__CAMPAIGN__",
                    "Pit · location · date", "—"}, said


def test_campaign_follows_the_date_unless_configured():
    code = "import cryopit.config as c; print(c.CAMPAIGN)"
    base = os.environ.copy()
    base.pop("CRYOPIT_CAMPAIGN", None)
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=base,
                          text=True, capture_output=True, check=True)
    assert re.fullmatch(r"WY\d{4}", proc.stdout.strip())

    configured = base.copy()
    configured["CRYOPIT_CAMPAIGN"] = "FIELDTEST"
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=configured,
                          text=True, capture_output=True, check=True)
    assert proc.stdout.strip() == "FIELDTEST"


def test_autofill_and_copy_write_real_values():
    tables = (ROOT / "cryopit/static/js/20_tables.js").read_text(encoding="utf-8")
    # User-triggered depth generation/copy writes actual values.
    assert 'value="${h}"' in tables
    assert 'value="${top}"' in tables
    assert 'value="${bot}"' in tables


def test_responsive_contrast_motion_and_print_modes_exist():
    assert "@media(max-width:720px)" in CSS
    assert "@media(max-width:520px)" in CSS
    assert "@media(prefers-contrast:more)" in CSS
    # One rule in the base sheet stops every transition and animation.
    assert "@media(prefers-reduced-motion:reduce)" in CSS_BASE
    assert "@media print" in (ROOT / "cryopit/static/css/99_print.css").read_text(encoding="utf-8")


def test_a_message_or_mark_has_a_shape_as_well_as_a_color():
    icons = (ROOT / "cryopit/static/css/98_icons.css").read_text(encoding="utf-8")
    rules = [rule.split("{", 1) for rule in icons.split("}") if "--i:url(" in rule]
    for mark in (".toast.ok::before", ".toast.err::before", ".cd.bad", ".cd.warn", ".cl-hd.ok::before"):
        assert any(mark in selector.split(",") or mark in selector.strip().split(",") for selector, _ in rules), \
            f"{mark} has a color and no drawing"


def test_a_long_name_leaves_a_messages_close_button_in_view():
    # On a phone, the name of a pit's folder pushed it off the screen.
    assert re.search(r"^\.toast\{[^}]*overflow-wrap:anywhere", CSS_BASE, re.M)


def test_messages_speak_in_one_voice():
    said = [m.group(2) for path in sorted((ROOT / "cryopit/static/js").glob("*.js"))
            for m in re.finditer(r"""\b(?:setst|toast|attachMsg|say)\(\s*(['"`])((?:(?!\1).)+)\1""", path.read_text(encoding="utf-8"))]
    assert len(said) > 30, "the messages were not found"
    for text in said:
        assert text[0].isupper() or text.startswith("${"), f"a message starts with a capital: {text}"
        assert not re.search(r"●|—|\berror: |\b(?!UTM|PDF|SSA|LWC)[A-Z]{3,}\b", text), text


def test_form_select_chevrons_survive_late_visual_overrides():
    # 00_base.css deliberately removes the native select appearance and supplies
    # a consistent SVG chevron. Later visual-system CSS must change only the
    # background colour; the `background` shorthand would reset that image and
    # make selects such as Location look like plain text fields.
    base_flat = re.sub(r"/\*[\s\S]*?\*/", "", CSS_BASE)
    select_rule = re.search(r"\.ri select\{([^}]*)\}", base_flat)
    assert select_rule, "form select chevron rule"
    select_body = select_rule.group(1)
    assert "appearance:none" in select_body
    assert "background-image:url(" in select_body
    assert "background-position:right 12px center" in select_body

    late_flat = re.sub(r"/\*[\s\S]*?\*/", "", CSS)
    visual_rule = re.search(
        r"\.ri input,\.ri select,\.ri textarea,\.pitid\{([^}]*)\}",
        late_flat,
    )
    assert visual_rule, "late form-control visual rule"
    visual_body = visual_rule.group(1)
    assert "background-color:var(--surface-raised)" in visual_body
    assert not re.search(r"(?:^|;)\s*background\s*:", visual_body)


def test_table_dropdowns_show_the_focus():
    # Safari draws its own dropdowns and gives them no focus ring, so Tab seemed
    # to stop at Grain type. Drawn here, they take the ring the inputs have.
    flat = re.sub(r"/\*[\s\S]*?\*/", "", CSS_BASE)
    rule = re.search(r"\.pt td select,\.fill-every select\{(appearance:none[^}]*)\}", flat)
    assert rule and "background-image:url(" in rule.group(1)
    focus = re.search(r"\.pt td input:focus,\.pt td select:focus\{([^}]*)\}", flat).group(1)
    assert "box-shadow:inset" in focus
    assert not re.search(r"(?:^|;)\s*background\s*:", focus), "the shorthand would drop the arrow"


def test_buttons_and_attachment_states_are_explicitly_styled():
    home = re.sub(r"/\*[\s\S]*?\*/", "", CSS_HOME)
    # Every Home button names its own background, never the browser default.
    for selector in (".lib-new", ".workspace-continue", ".lib-photos-action"):
        rule = re.search(r"(?m)^" + re.escape(selector) + r"\{([^}]*)\}", home)
        assert rule and "background:" in rule.group(1), selector
    assert re.search(r"\.lib-row,\.workspace-recovery-item,\.workspace-recovery-note\{[^}]*background:transparent", home)
    # The two accent buttons: --accent-ink on --acc, and hover only brightens.
    for selector in (".lib-new", ".workspace-continue"):
        rule = re.search(r"(?m)^" + re.escape(selector) + r"\{([^}]*)\}", home).group(1)
        assert "background:var(--acc)" in rule and "color:var(--accent-ink)" in rule, selector
        hover = re.search(re.escape(selector) + r":hover\{([^}]*)\}", home).group(1)
        assert "background" not in hover, selector
    assert "--accent-ink:#ffffff" in CSS_BASE
    assert "--accent-ink:#08161f" in CSS_BASE
    for state in ("pending", "uploading", "server-pending", "failed", "missing"):
        assert f".photo.{state} .photo-open" in CSS, state
    assert "body.record-banner-open" in CSS



def test_current_work_button_has_stable_hook_and_draft_fallback():
    assert 'id="workspace-current-continue"' in WORKSPACE
    assert '>Continue</button>' in WORKSPACE
    workspace_js = (ROOT / "cryopit/static/js/65_workspace.js").read_text(encoding="utf-8")
    assert "setAttribute('aria-label',_loaded_site_id?'Continue record':'Continue draft')" in workspace_js


def test_toggle_card_native_input_fills_the_whole_pill():
    flat = re.sub(r"/\*[\s\S]*?\*/", "", CSS_BASE)
    rule = re.search(r"\.tog input\{([^}]*)\}", flat)
    assert rule, "toggle input rule"
    body = rule.group(1)
    assert "position:absolute" in body
    assert "inset:0" in body
    assert "width:100%" in body and "height:100%" in body
    assert "opacity:0" in body
    assert "pointer-events:none" not in body
    assert "width:1px" not in body and "height:1px" not in body
    reset = re.search(r'\.tog > input\[type="checkbox"\]\{([^}]*)\}', flat)
    assert reset, "toggle input field-card reset"
    assert "min-height:0" in reset.group(1)
    assert "padding:0" in reset.group(1)
    assert "background:transparent" in reset.group(1)
    assert ".tog > span" in flat and "pointer-events:none" in flat


def test_notes_live_in_their_sections():
    """Each notes box sits in the section it is about, and the pit has one
    notes box (§9 held a second "Pit" box beside Identity's)."""
    assert 'id="comments"' in _section("_identity.html") and ">Pit notes<" in _section("_identity.html")
    assert 'id="cmt-weather"' in _section("_weather.html")
    assert 'id="cmt-hardness"' in _section("_stratigraphy.html")
    instruments = _section("_instruments.html")
    assert 'id="cmt-misc"' in instruments and ">Other notes<" in instruments
    for gone in ("cmt-weather", "cmt-hardness", "cmt-pit", "Additional comments"):
        assert gone not in instruments, gone
    for path in ("cryopit/static/js/50_form_io.js", "cryopit/repository.py", "cryopit/db.py",
                 "cryopit/schema.sql", "cryopit/export.py"):
        assert "comment_pit" not in (ROOT / path).read_text(encoding="utf-8"), path


def test_profile_draws_itself():
    """§10 has no render button: the figure is drawn when it comes on screen
    and redrawn after typing pauses (70_profile.js)."""
    profile = _section("_profile.html")
    assert "render profile" not in profile and 'onclick="drawProfile()"' not in profile
    js = (ROOT / "cryopit/static/js/70_profile.js").read_text(encoding="utf-8")
    assert "IntersectionObserver" in js and "function scheduleProfile()" in js
    assert "scheduleProfile()" in UI_JS                        # tick() calls it on every edit
    assert "initProfileAutoDraw()" in (ROOT / "cryopit/static/js/90_init.js").read_text(encoding="utf-8")


def test_completion_is_the_percent_and_the_sidebar():
    """One place says how complete a pit is (the top bar's %, which opens the
    required items) and one says which sections are done (the sidebar pips).
    No checklist section, no ✓ on every finished header."""
    assert not any(p.name.endswith("_checklist.html") for p in SECTIONS)
    assert 'id="tb-progress"' in BASE and 'onclick="toggleTodo()"' in BASE
    assert 'id="todo-panel"' in BASE and 'id="cl-items"' in BASE
    assert "_SEC_GLYPH={warn:" in UI_JS and "'✓'" not in UI_JS
    assert ".sec-status.is-done" not in CSS + CSS_BASE


def test_every_pill_group_unselects_by_tapping_again():
    """One rule for every pill: tap to select, tap again to unselect. The pill's
    mark says the kind: a circle for pick-one, a square for pick-several, so no
    group needs a note saying so. No separate clear button."""
    weather = (ROOT / "cryopit/templates/sections/02_weather.html").read_text(encoding="utf-8")
    ground = (ROOT / "cryopit/templates/sections/03_ground.html").read_text(encoding="utf-8")
    assert weather.count("data-pick-one") == 0
    assert weather.count("data-weather-multi") == 4
    assert ground.count("data-pick-one") == 5
    for note in ("Choose one.", "Select all that apply."):
        assert note not in ground and note not in weather, note
    assert "[data-pick-one] .tog > input + span::before{border-radius:50%}" in CSS_BASE
    assert ".tog > input:checked + span::before{content:'✓'" in CSS_BASE
    assert 'value="N/A"' not in ground                            # Standing water: Yes or No
    assert 'type="radio"' not in ground + weather                  # Tab stops at one radio of a group
    for gone in ("data-clearable-radio", "radio-clear", "data-toggle-radio"):
        assert gone not in ground and gone not in UI_JS and gone not in CSS_BASE, gone
    assert "textContent='Clear selection'" not in UI_JS and "Clear selection" not in ground

def test_welcome_page_credits_cryogars_in_its_footer():
    """The credit names who designed CryoPit. It is the page's footer: last,
    and pushed to the bottom of the window when the list is shorter."""
    ws = (ROOT / "cryopit/templates/workspace.html").read_text(encoding="utf-8")
    credit = ('<p class="workspace-credit">Designed by the <a href="https://www.cryogars.com/" target="_blank" '
              'rel="noopener noreferrer">CryoGARS</a> group at Boise State University</p>')
    assert credit in ws
    # after the page itself come only what floats above it: the bar of Send a
    # copy, and the choice between two versions
    assert re.sub(r"\s+", "", ws.split(credit, 1)[1]).startswith("</div></section>"), "credit is not last"
    flat = re.sub(r"/\*[\s\S]*?\*/", "", CSS_HOME)
    inner = re.search(r"\.workspace-inner\{([^}]*)\}", flat).group(1)
    assert all(d in inner for d in ("min-height:100%", "display:flex", "flex-direction:column"))
    assert re.search(r"\.workspace-credit\{margin:auto auto 0", flat)


def test_section_status_anchor_supports_heading_wrapper():
    assert "title.closest('.sec-heading')" in UI_JS


def test_field_accessibility_enhancer_is_presentation_only():
    assert "aria-labelledby" in JS
    assert "aria-label" in JS
    # no per-field "filled in" dot: completion is the sidebar's pips and the %
    assert "has-value" not in JS and "has-value" not in CSS
    for forbidden in ("/api/", "doArchive", "collect(", "uploadAttachment", "fetch("):
        assert forbidden not in JS


def test_safari_keeps_the_form_on_the_way_back_and_tab_reaches_buttons():
    pages = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "cryopit/templates").rglob("*.html"))
    assert 'autocomplete="off"' not in pages, "Safari empties such a field when someone comes Back to the page"
    assert "reachByTab();" in JS and "new MutationObserver(reachByTab).observe(page.body" in JS
    assert "row-warn td:first-child::before" not in CSS_BASE, "no symbol beside a row's number"


TESTS = [v for k, v in list(globals().items()) if k.startswith("test_")]
if __name__ == "__main__":
    failures = 0
    for test in TESTS:
        try:
            test()
            print("PASS", test.__name__)
        except Exception as exc:
            failures += 1
            print("FAIL", test.__name__, repr(exc))
    if failures:
        raise SystemExit(f"{failures} interface contract tests failed")
    print(f"{len(TESTS)} interface contract tests passed")
