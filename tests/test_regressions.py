"""Regression tests for audit fixes: clear errors instead of crashes."""

from __future__ import annotations

import pytest

import ddplot as dp

DF = {"x": [1.0, 2.0, 4.0, 8.0], "y": [2.0, 3.0, 4.0, 5.0],
      "lo": [1.0, 2.0, 3.0, 4.0], "hi": [3.0, 4.0, 5.0, 6.0]}


def test_unknown_x_column_is_a_clear_error():
    with pytest.raises(ValueError, match="not a column"):
        dp.chart(DF, x="nope", y="y")


def test_mismatched_column_lengths_are_a_clear_error():
    with pytest.raises(ValueError, match="different lengths"):
        dp.chart({"x": [1, 2, 3], "y": [1, 2]}, x="x", y="y").points().to_svg()


def test_scalar_column_is_a_clear_error():
    with pytest.raises(ValueError, match="single value"):
        dp.chart({"x": 1, "y": [1, 2]}, x="x", y="y").points().to_svg()


def test_ribbon_needs_ymin_ymax():
    with pytest.raises(ValueError, match="geom_ribbon needs ymin, ymax"):
        dp.chart(DF, x="x", y="y").ribbon()


def test_ribbon_with_ymin_ymax_renders():
    svg = dp.chart(DF, x="x", y="y").ribbon(ymin="lo", ymax="hi").to_svg()
    assert svg.startswith("<svg") or "<svg" in svg


def test_text_needs_label():
    with pytest.raises(ValueError, match="geom_text needs label"):
        dp.chart(DF, x="x", y="y").text()


@pytest.mark.parametrize("verb", ["xlog2", "ylog2", "xln", "yln", "xlog10", "ylog10"])
def test_log_scale_verbs_render(verb):
    chart = getattr(dp.chart(DF, x="x", y="y").points(), verb)()
    assert "<svg" in chart.to_svg()


def test_log2_ln_scale_constructors_exported():
    for name in ("scale_x_log2", "scale_y_log2", "scale_x_ln", "scale_y_ln"):
        assert name in dp.__all__
        assert callable(getattr(dp, name))
