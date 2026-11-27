"""Scale behaviour."""

from __future__ import annotations

import numpy as np

from ddplot.scales import ContinuousScale, DiscreteScale, nice_ticks


def test_continuous_roundtrip():
    s = ContinuousScale("x", expand=0.0)
    s.train(np.array([0.0, 10.0]))
    s.finish()
    assert np.isclose(s.map(np.array([0.0]))[0], 0.0)
    assert np.isclose(s.map(np.array([10.0]))[0], 1.0)
    assert np.isclose(s.map(np.array([5.0]))[0], 0.5)


def test_continuous_expand():
    s = ContinuousScale("x", expand=0.1)
    s.train(np.array([0.0, 10.0]))
    s.finish()
    assert s.lo < 0.0
    assert s.hi > 10.0


def test_discrete_sorted_bands():
    s = DiscreteScale("x")
    s.train(np.array(["c", "a", "b"]))
    s.finish()
    assert s.categories == ["a", "b", "c"]
    assert np.allclose(s.map(np.array(["a", "b", "c"])), [1 / 6, 0.5, 5 / 6])


def test_discrete_unknown_category():
    s = DiscreteScale("x")
    s.train(np.array(["a"]))
    s.finish()
    assert s.codes(np.array(["zzz"]))[0] == -1


def test_nice_ticks():
    ticks = nice_ticks(0.0, 100.0, 5)
    assert ticks[0] >= 0.0
    assert ticks[-1] <= 100.0
    assert len(ticks) >= 2
    diffs = np.diff(ticks)
    assert np.allclose(diffs, diffs[0])
