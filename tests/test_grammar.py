"""Grammar-level tests: immutability and the two public APIs."""

from __future__ import annotations

import numpy as np
import pytest

import ddplot as dp


def _data():
    rng = np.random.default_rng(1)
    return {
        "x": rng.normal(size=50),
        "y": rng.normal(size=50),
        "g": rng.choice(["a", "b"], 50),
    }


def test_chart_returns_chart():
    c = dp.chart(_data(), x="x", y="y")
    assert isinstance(c, dp.Chart)


def test_chart_is_immutable():
    c = dp.chart(_data(), x="x", y="y")
    c2 = c.points()
    assert c is not c2
    assert len(c.plot.layers) == 0
    assert len(c2.plot.layers) == 1


def test_chaining_accumulates_layers():
    c = dp.chart(_data(), x="x", y="y").points().line().title("t")
    assert len(c.plot.layers) == 2
    assert c.plot.labels["title"] == "t"


def test_string_matching_column_becomes_mapping():
    c = dp.chart(_data(), x="x", y="y", color="g")
    assert c.plot.mapping.mapping["colour"] == "g"
    assert "colour" not in c.plot.defaults


def test_string_not_matching_column_becomes_constant():
    c = dp.chart(_data(), x="x", y="y", color="red")
    assert "colour" not in c.plot.mapping.mapping
    assert c.plot.defaults["colour"] == "red"


def test_grammar_api():
    p = dp.ggplot(_data(), dp.aes("x", "y")) + dp.geom_point()
    assert isinstance(p, dp.Plot)
    assert len(p.layers) == 1


def test_aes_alias_colour():
    m = dp.aes(color="g")
    assert "colour" in m.mapping


def test_facet_and_flip_chain():
    c = dp.chart(_data(), x="x", y="y").points().facet_wrap("g").flip()
    assert c.plot.facet.kind == "wrap"
    assert c.plot.coord.kind == "flip"


def test_pandas_input():
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(_data())
    c = dp.chart(frame, x="x", y="y").points()
    assert c.plot.data is frame
    assert len(c.plot.layers) == 1
