"""Performance smoke tests.

These are deliberately generous so they do not flake on slow CI, but they catch
accidental O(n) Python loops (which would take minutes at 1e5 points).
"""

from __future__ import annotations

import time

import numpy as np

import ddplot as dp
from ddplot._api import benchplot


def test_100k_points_renders_quickly():
    rng = np.random.default_rng(0)
    df = {"x": rng.normal(size=100_000), "y": rng.normal(size=100_000)}
    chart = dp.chart(df, x="x", y="y").points()
    start = time.perf_counter()
    chart.to_png(dpi=72)
    elapsed = time.perf_counter() - start
    assert elapsed < 15.0, f"100k points took {elapsed:.2f}s"


def test_benchplot_reports_four_phases():
    rng = np.random.default_rng(0)
    df = {"x": rng.normal(size=2000), "y": rng.normal(size=2000)}
    result = benchplot(dp.chart(df, x="x", y="y").points(), n=1)
    for key in ("build", "render_tree", "draw", "total"):
        assert key in result
        assert result[key] >= 0.0
    assert result["total"] >= result["build"]


def test_memory_does_not_explode():
    rng = np.random.default_rng(0)
    n = 200_000
    df = {"x": rng.normal(size=n), "y": rng.normal(size=n)}
    chart = dp.chart(df, x="x", y="y").points().size(4, 3)
    png = chart.to_png(dpi=72)
    # a 4x3 inch 72dpi PNG is 288x216; the file itself must stay small
    assert len(png) < 5_000_000
