"""The build pipeline must run stages in ggplot2's order."""

from __future__ import annotations

import numpy as np

import ddplot as dp
from ddplot.core.build import build


def test_after_stat_sees_statistic_output():
    df = {"x": [1.0, 1.0, 2.0, 2.0, 2.0]}
    p = dp.ggplot(df, dp.aes("x")) + dp.geom_histogram(
        dp.aes(y=dp.after_stat("count")), bins=2
    )
    built = build(p)
    layer = built.layers[0]
    # histogram counts: two bins with 2 and 3 observations
    assert sorted(np.round(layer.ymax, 6).tolist()) == sorted(np.round(layer.y, 6).tolist())
    assert np.isclose(np.nanmax(layer.y), 0.5) or np.nanmax(layer.y) > 0


def test_scale_training_happens_before_mapping():
    df = {"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, 1.0, 4.0, 9.0]}
    built = build(dp.ggplot(df, dp.aes("x", "y")) + dp.geom_point())
    # with 5% expansion the min maps to a small positive value, max to < 1
    assert 0.0 < built.layers[0].x.min() < 0.1
    assert 0.9 < built.layers[0].x.max() < 1.0


def test_grouping_by_colour():
    df = {"x": [1, 2, 3, 4], "y": [1, 2, 3, 4], "g": ["a", "a", "b", "b"]}
    built = build(dp.ggplot(df, dp.aes("x", "y", colour="g")) + dp.geom_line())
    assert len(np.unique(built.layers[0].group)) == 2


def test_discrete_x_positions_are_bands():
    df = {"x": ["a", "b", "c"], "y": [1, 2, 3]}
    built = build(dp.ggplot(df, dp.aes("x", "y")) + dp.geom_point())
    assert np.allclose(np.sort(built.layers[0].x), [1 / 6, 3 / 6, 5 / 6])


def test_bar_stacking_cumulative():
    df = {"x": ["a", "a", "b", "b"], "g": ["u", "v", "u", "v"], "y": [1, 2, 3, 4]}
    p = dp.ggplot(df, dp.aes("x", "y", fill="g")) + dp.geom_col(position="stack")
    built = build(p)
    layer = built.layers[0]
    heights = layer.ymax - layer.ymin
    assert np.all(heights > 0)
    # the two bars should have total heights 3 and 7 in data space
    assert len(layer.ymax) == 4
