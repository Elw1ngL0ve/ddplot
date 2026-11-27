"""Positions: adjust overlapping marks.

Bars are positioned inside :mod:`ddplot.core.build` because they need band
widths from the discrete scale.  This module covers the point-like positions.
"""

from __future__ import annotations

from typing import Any

import numpy as np

__all__ = ["POSITIONS", "position_identity", "position_jitter"]


def position_identity(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    return d


def position_jitter(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    width = float(params.get("width", 0.4))
    height = float(params.get("height", 0.0))
    seed = params.get("seed", 0)
    rng = np.random.default_rng(seed)
    out = dict(d)
    if "x" in d:
        x = np.asarray(d["x"])
        try:
            xf = x.astype(float)
            span = (np.nanmax(xf) - np.nanmin(xf)) or 1.0
            out["x"] = xf + rng.uniform(-width / 2, width / 2, len(x)) * span * 0.1
        except (ValueError, TypeError):
            # categorical x: jitter in index space is not meaningful; leave as-is
            pass
    if "y" in d and height:
        y = np.asarray(d["y"], dtype=float)
        span = (np.nanmax(y) - np.nanmin(y)) or 1.0
        out["y"] = y + rng.uniform(-height / 2, height / 2, len(y)) * span * 0.1
    return out


POSITIONS = {
    "identity": position_identity,
    "jitter": position_jitter,
}
