"""Visual-system, responsive, and accessibility regression checks."""
from __future__ import annotations

import ast
import os
import re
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


def test_no_remote_font_dependency():
    assert "fonts.googleapis.com" not in BASE
    assert "fonts.gstatic.com" not in BASE
    assert "ui-sans-serif" in CSS and "ui-monospace" in CSS


def test_mobile_and_browser_metadata_are_present():
    assert 'name="viewport"' in BASE
    assert 'name="theme-color"' in BASE
    assert 'name="color-scheme"' in BASE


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
        assert f"<th>{heading}</th>" in strat, heading
    # Headings are sentence case: nothing in the form is upper-cased, so a rho
    # in a heading cannot turn into a capital that reads as P.
    assert strat.count('<span class="sym">ρ</span>') == 3
    form_css = "".join((ROOT / "cryopit/static/css" / n).read_text(encoding="utf-8")
                       for n in ("00_base.css", "95_interface.css"))
    assert "text-transform:uppercase" not in form_css
    for gone in ("<th>Bot</th>", "<th>Gmin</th>", "<th>Wet</th>", "per layer, "):
        assert gone not in strat, gone
    # the per-layer photo limit is with the other limits, in Attachments
    assert "__LIM_STRAT__ photos per stratigraphy layer" in _section("_attachments.html")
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
        assert "↧ Fill every" in foot and '<option value="10">10</option>' in foot
    assert "Density resolution method" in density
    assert 'id="density-method"' in density
    assert '>Interval precedence</option>' in density
    assert '>Depth-grid averaging</option>' in density
    assert 'Interval averaging' not in density   # removed: two methods remain
    assert "(current)" not in density and "(recommended)" not in density
    assert "density_resolution_method:gv('density-method')||'interval_precedence'" in form_io
    assert "sv('density-method',m.density_resolution_method||'interval_precedence')" in form_io
    # The two setup controls come before the density table: cutter, then method.
    assert density.index("Density cutter (cc)") < density.index("Density resolution method") < density.index('<div class="pw">')


def test_example_placeholders_are_opt_in_and_explicitly_classified():
    config = (ROOT / "cryopit/config.py").read_text(encoding="utf-8")
    web = (ROOT / "cryopit/web.py").read_text(encoding="utf-8")
    core = (ROOT / "cryopit/static/js/00_core.js").read_text(encoding="utf-8")
    tables = (ROOT / "cryopit/static/js/20_tables.js").read_text(encoding="utf-8")
    layers = (ROOT / "cryopit/static/js/80_layer_density.js").read_text(encoding="utf-8")
    identity = (ROOT / "cryopit/templates/sections/01_identity.html").read_text(encoding="utf-8")

    assert 'SHOW_EXAMPLE_PLACEHOLDERS = _bool("CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS", "false")' in config
    assert '__SHOW_EXAMPLE_PLACEHOLDERS__' in core
    assert 'function examplePlaceholder(value)' in core
    assert 'data-example-placeholder="120"' in identity
    assert 'data-example-placeholder="65.157650"' in identity
    assert '_render_example_placeholders' in web
    assert 'if not SHOW_EXAMPLE_PLACEHOLDERS:' in web
    assert 'examplePlaceholder(\'-2.0\')' in tables
    assert 'examplePlaceholder(\'250\')' in layers

    # Instructional and UI-state placeholders are deliberately not classified
    # as sample data and must survive when examples are off.
    assert 'placeholder="Your name"' in identity
    assert 'placeholder="Type location"' in identity
    assert 'placeholder="—"' in identity


def test_static_example_placeholder_renderer_materializes_only_when_enabled():
    source = (ROOT / "cryopit/web.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    wanted = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "_EXAMPLE_PLACEHOLDER_ATTR"
            for t in node.targets
        ):
            wanted.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name == "_render_example_placeholders":
            wanted.append(node)
    assert len(wanted) == 2
    module = ast.Module(body=wanted, type_ignores=[])

    sample = '<input data-example-placeholder="120">'
    off = {"re": re, "SHOW_EXAMPLE_PLACEHOLDERS": False}
    exec(compile(module, "web.py", "exec"), off)
    assert off["_render_example_placeholders"](sample) == sample

    on = {"re": re, "SHOW_EXAMPLE_PLACEHOLDERS": True}
    exec(compile(module, "web.py", "exec"), on)
    rendered = on["_render_example_placeholders"](sample)
    assert 'data-example-placeholder="120"' in rendered
    assert 'placeholder="120"' in rendered


def test_example_placeholder_env_boolean_and_campaign_fallback():
    code = (
        "import cryopit.config as c; "
        "print(str(c.SHOW_EXAMPLE_PLACEHOLDERS).lower()); "
        "print(c.CAMPAIGN)"
    )
    base = os.environ.copy()
    base.pop("CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS", None)
    base.pop("CRYOPIT_CAMPAIGN", None)
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=base,
                          text=True, capture_output=True, check=True)
    lines = proc.stdout.strip().splitlines()
    assert lines[0] == "false"
    assert re.fullmatch(r"WY\d{4}", lines[1])

    enabled = base.copy()
    enabled["CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS"] = "true"
    enabled["CRYOPIT_CAMPAIGN"] = "FIELDTEST"
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=enabled,
                          text=True, capture_output=True, check=True)
    assert proc.stdout.strip().splitlines() == ["true", "FIELDTEST"]


def test_autofill_and_copy_remain_real_values_not_example_placeholders():
    tables = (ROOT / "cryopit/static/js/20_tables.js").read_text(encoding="utf-8")
    # User-triggered depth generation/copy must continue writing actual values.
    assert 'value="${h}"' in tables
    assert 'value="${top}"' in tables
    assert 'value="${bot}"' in tables
    # Only the companion sample-looking measurement prompt is conditional.
    assert 'placeholder="${examplePlaceholder(\'-2.0\')}"' in tables
    assert 'placeholder="${examplePlaceholder(\'1.173\')}"' in tables


def test_example_placeholder_contract_is_documented():
    cfg = (ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    prod = (ROOT / ".env.production.example").read_text(encoding="utf-8")
    assert '`CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS` | `false`' in cfg
    assert "otherwise follows the pit's Date (its water year)" in cfg
    assert 'Temperature "Fill every N cm"' in cfg
    assert 'Density "Fill every N cm"' in cfg
    assert 'LWC Copy intervals from Density' in cfg
    assert '#CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS=false' in env
    assert 'CRYOPIT_SHOW_EXAMPLE_PLACEHOLDERS=false' in prod


def test_responsive_contrast_motion_and_print_modes_exist():
    assert "@media(max-width:720px)" in CSS
    assert "@media(max-width:520px)" in CSS
    assert "@media(prefers-contrast:more)" in CSS
    # One rule in the base sheet stops every transition and animation.
    assert "@media(prefers-reduced-motion:reduce)" in CSS_BASE
    assert "@media print" in CSS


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
    assert ".att-chip::before" in CSS
    assert ".att-chip.failed::before" in CSS
    assert ".att-chip.uploading::before" in CSS
    assert "body.record-banner-open" in CSS
    assert "body.post-banner-open" in CSS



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
    reset = re.search(r'\.tog > input\[type="radio"\],\.tog > input\[type="checkbox"\]\{([^}]*)\}', flat)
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
    assert weather.count("data-toggle-radio") == 0
    assert weather.count("data-weather-multi") == 4
    assert ground.count("data-toggle-radio") == 5
    for note in ("Choose one.", "Select all that apply."):
        assert note not in ground and note not in weather, note
    radio_mark = '.tog > input[type="radio"] + span::before{border-radius:50%}'
    box_mark = '.tog > input[type="checkbox"] + span::before{border-radius:3px}'
    assert radio_mark in CSS_BASE and box_mark in CSS_BASE
    assert """.tog > input[type="checkbox"]:checked + span::before{content:'✓'}""" in CSS_BASE
    assert 'value="N/A"' not in ground                            # Standing water: Yes or No
    assert "function initToggleRadios()" in UI_JS
    for gone in ("data-clearable-radio", "radio-clear"):
        assert gone not in ground and gone not in UI_JS and gone not in CSS_BASE, gone
    assert "textContent='Clear selection'" not in UI_JS and "Clear selection" not in ground

def test_welcome_page_credits_cryogars_in_its_footer():
    """The credit names who designed CryoPit. It is the page's footer: last,
    and pushed to the bottom of the window when the list is shorter."""
    ws = (ROOT / "cryopit/templates/workspace.html").read_text(encoding="utf-8")
    credit = ('<p class="workspace-credit">Designed by the <a href="https://www.cryogars.com/" target="_blank" '
              'rel="noopener noreferrer">CryoGARS</a> group at Boise State University</p>')
    assert credit in ws
    assert re.sub(r"\s+", "", ws.split(credit, 1)[1]) == "</div></section>", "credit is not last"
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
