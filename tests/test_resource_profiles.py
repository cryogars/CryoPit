"""Bounded, single-build profile rendering resource tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.pop("CRYOPIT_FIGURE_DPI", None)
sys.path.insert(0, str(ROOT))

import cryopit.plot as plot

PIT = {
    "meta": {"pit_id": "R4", "total_depth": 95, "date": "2026-01-01",
             "density_resolution_method": "interval_precedence"},
    "stratigraphy": [
        {"top": 95, "bottom": 40, "gtype": "RG", "hardness": "1F", "wetness": "D"},
        {"top": 40, "bottom": 0, "gtype": "DH", "hardness": "4F", "wetness": "D"},
    ],
    "density": [
        {"top": 95, "bottom": 40, "a": 220, "b": 226},
        {"top": 40, "bottom": 0, "a": 330, "b": 336},
    ],
    "temperature": [{"height": 95, "temp": -8}, {"height": 0, "temp": -0.2}],
}


def test_profiles_render_one_at_a_time():
    # Matplotlib is not thread-safe, so a process builds one figure at a time.
    real = plot.Figure
    active = peak = 0
    count = threading.Lock()
    errors = []

    class SlowFigure(real):
        def __init__(self, *args, **kwargs):
            nonlocal active, peak
            with count:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with count:
                active -= 1
            super().__init__(*args, **kwargs)

    def draw():
        try:
            plot.render_profile(PIT)
        except Exception as exc:
            errors.append(exc)

    plot.Figure = SlowFigure
    try:
        threads = [threading.Thread(target=draw) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        plot.Figure = real
    assert not errors, errors
    assert peak == 1, f"{peak} figures were built at once"


def test_simultaneous_renders_in_a_fresh_process_all_succeed():
    # The failure needs Matplotlib's caches cold, so each run is a new
    # process. Before the lock, about two in three such runs lost a render
    # to a ParseException in the mathtext parser.
    code = r"""
import json, sys, threading
sys.path.insert(0, sys.argv[1])
import cryopit.plot as plot
pit = json.loads(sys.argv[2])
barrier = threading.Barrier(6)
errors = []
def draw():
    barrier.wait()
    try:
        plot.render_profile(pit, fmt="both")
    except Exception as exc:
        errors.append(repr(exc))
threads = [threading.Thread(target=draw) for _ in range(6)]
for t in threads: t.start()
for t in threads: t.join()
print(json.dumps(errors))
"""
    for _run in range(2):
        result = subprocess.run([sys.executable, "-c", code, str(ROOT), json.dumps(PIT)],
                                cwd=ROOT, text=True, capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout.strip().splitlines()[-1]) == [], result.stdout


def test_a_failed_render_releases_the_lock():
    real = plot.Figure

    class BrokenFigure(real):
        def __init__(self, *args, **kwargs):
            raise RuntimeError("synthetic render failure")

    plot.Figure = BrokenFigure
    try:
        try:
            plot.render_profile(PIT)
        except RuntimeError:
            pass
        else:
            raise AssertionError("the synthetic failure did not surface")
    finally:
        plot.Figure = real
    assert plot._RENDER_LOCK.acquire(blocking=False), "a failed render kept the lock"
    plot._RENDER_LOCK.release()


def test_combined_render_matches_individual_outputs_exactly():
    for dpi in (150, 300):
        expected_png = plot.render_profile(PIT, dpi=dpi, fmt="png")
        expected_pdf = plot.render_profile(PIT, fmt="pdf")
        png, pdf = plot.render_profile(PIT, dpi=dpi, fmt="both")
        assert png == expected_png
        assert pdf == expected_pdf


def test_combined_render_constructs_one_matplotlib_figure():
    real = plot.Figure
    count = 0

    class SpyFigure(real):
        def __init__(self, *args, **kwargs):
            nonlocal count
            count += 1
            super().__init__(*args, **kwargs)

    plot.Figure = SpyFigure
    try:
        png, pdf = plot.render_profile(PIT, dpi=150, fmt="both")
        assert png.startswith(b"\x89PNG")
        assert pdf and pdf.startswith(b"%PDF-")
        assert count == 1, f"combined archive render constructed {count} figures"
    finally:
        plot.Figure = real


def test_figure_dpi_guardrail_accepts_300_and_rejects_301():
    base = os.environ.copy()
    base["PYTHONPATH"] = str(ROOT)
    base["CRYOPIT_FIGURE_DPI"] = "300"
    ok = subprocess.run(
        [sys.executable, "-c", "import cryopit.config as c; print(c.FIGURE_DPI)"],
        cwd=ROOT, env=base, text=True, capture_output=True,
    )
    assert ok.returncode == 0 and ok.stdout.strip() == "300"

    base["CRYOPIT_FIGURE_DPI"] = "301"
    bad = subprocess.run(
        [sys.executable, "-c", "import cryopit.config"],
        cwd=ROOT, env=base, text=True, capture_output=True,
    )
    assert bad.returncode != 0
    assert "must not exceed 300" in (bad.stderr + bad.stdout)


def test_archive_renders_both_formats_from_one_build():
    source = (ROOT / "cryopit" / "web.py").read_text()
    assert 'render_profile(payload, dpi=FIGURE_DPI, fmt="both")' in source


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
        raise SystemExit(f"{failures} resource profile tests failed")
    print(f"{len(TESTS)} resource profile tests passed")
