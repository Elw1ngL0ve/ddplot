"""Colour palettes and continuous colormaps (no external dependencies)."""

from __future__ import annotations

from typing import Iterable

import numpy as np

__all__ = ["palette", "colormap", "PALETTES", "COLORMAPS"]


PALETTES: dict[str, list[str]] = {
    # Tableau-10, the palette ggplot2 users recognise
    "default": [
        "#4E79A7", "#F28E2B", "#E15759", "#76B7B2", "#59A14F",
        "#EDC948", "#B07AA1", "#FF9DA7", "#9C755F", "#BAB0AC",
    ],
    "set1": [
        "#E41A1C", "#377EB8", "#4DAF4A", "#984EA3", "#FF7F00",
        "#FFFF33", "#A65628", "#F781BF", "#999999",
    ],
    "set2": [
        "#66C2A5", "#FC8D62", "#8DA0CB", "#E78AC3", "#A6D854",
        "#FFD92F", "#E5C494", "#B3B3B3",
    ],
    "dark2": [
        "#1B9E77", "#D95F02", "#7570B3", "#E7298A", "#66A61E",
        "#E6AB02", "#A6761D", "#666666",
    ],
    "pastel": [
        "#AEC7E8", "#FFBB78", "#98DF8A", "#FF9896", "#C5B0D5",
        "#C49C94", "#F7B6D2", "#C7C7C7", "#DBDB8D", "#9EDAE5",
    ],
    "viridis_d": [
        "#440154", "#482878", "#3E4989", "#31688E", "#26828E",
        "#1F9E89", "#35B779", "#6DCD59", "#B4DE2C", "#FDE725",
    ],
}

_CMAP_STOPS: dict[str, list[tuple[float, tuple[float, float, float]]]] = {
    "viridis": [
        (0.000, (0.267004, 0.004874, 0.329415)),
        (0.125, (0.282623, 0.140926, 0.457517)),
        (0.250, (0.253935, 0.265254, 0.529983)),
        (0.375, (0.206756, 0.371758, 0.553117)),
        (0.500, (0.163625, 0.471133, 0.558148)),
        (0.625, (0.127568, 0.566949, 0.550556)),
        (0.750, (0.134692, 0.658636, 0.517649)),
        (0.875, (0.266941, 0.748751, 0.440573)),
        (1.000, (0.993248, 0.906157, 0.143936)),
    ],
    "plasma": [
        (0.000, (0.050383, 0.029803, 0.527975)),
        (0.250, (0.494877, 0.011990, 0.657865)),
        (0.500, (0.798216, 0.280197, 0.469538)),
        (0.750, (0.973416, 0.585761, 0.251540)),
        (1.000, (0.940015, 0.975158, 0.131326)),
    ],
    "magma": [
        (0.000, (0.001462, 0.000466, 0.013866)),
        (0.250, (0.316654, 0.071690, 0.485380)),
        (0.500, (0.716387, 0.214982, 0.475290)),
        (0.750, (0.986700, 0.535582, 0.382210)),
        (1.000, (0.987622, 0.991256, 0.749288)),
    ],
    "inferno": [
        (0.000, (0.001462, 0.000466, 0.013866)),
        (0.250, (0.340115, 0.062359, 0.429180)),
        (0.500, (0.735683, 0.215906, 0.330245)),
        (0.750, (0.978680, 0.557276, 0.034433)),
        (1.000, (0.988362, 0.998364, 0.644924)),
    ],
    "cividis": [
        (0.000, (0.000000, 0.135112, 0.304751)),
        (0.250, (0.214920, 0.354019, 0.452860)),
        (0.500, (0.504296, 0.505014, 0.496802)),
        (0.750, (0.792819, 0.675313, 0.437378)),
        (1.000, (0.995514, 0.908670, 0.115525)),
    ],
    "blues": [
        (0.0, (0.969, 0.984, 1.000)),
        (0.5, (0.420, 0.682, 0.839)),
        (1.0, (0.031, 0.188, 0.420)),
    ],
    "reds": [
        (0.0, (1.000, 0.961, 0.941)),
        (0.5, (0.980, 0.573, 0.451)),
        (1.0, (0.404, 0.000, 0.051)),
    ],
    "greens": [
        (0.0, (0.969, 0.988, 0.961)),
        (0.5, (0.502, 0.780, 0.506)),
        (1.0, (0.000, 0.267, 0.106)),
    ],
    "greys": [
        (0.0, (1.0, 1.0, 1.0)),
        (1.0, (0.10, 0.10, 0.10)),
    ],
    "rainbow": [
        (0.0, (0.471, 0.000, 0.800)),
        (0.25, (0.000, 0.600, 0.900)),
        (0.5, (0.000, 0.800, 0.300)),
        (0.75, (0.950, 0.800, 0.000)),
        (1.0, (0.900, 0.100, 0.100)),
    ],
}

COLORMAPS = tuple(_CMAP_STOPS)


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    r = int(value[0:2], 16) / 255.0
    g = int(value[2:4], 16) / 255.0
    b = int(value[4:6], 16) / 255.0
    return (r, g, b)


def rgb_to_hex(rgb: Iterable[float]) -> str:
    r, g, b = (int(round(max(0.0, min(1.0, c)) * 255)) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def palette(name: str = "default", n: int | None = None) -> list[tuple[float, float, float]]:
    """Return ``n`` RGB colours from a qualitative palette (cycled if needed)."""
    colours = PALETTES.get(name, PALETTES["default"])
    if n is None:
        n = len(colours)
    out: list[tuple[float, float, float]] = []
    for i in range(n):
        out.append(hex_to_rgb(colours[i % len(colours)]))
    return out


def colormap(name: str = "viridis", n: int = 256) -> np.ndarray:
    """Sample a continuous colormap into an ``(n, 3)`` float array."""
    stops = _CMAP_STOPS.get(name, _CMAP_STOPS["viridis"])
    xs = np.array([s[0] for s in stops])
    rgb = np.array([s[1] for s in stops])
    grid = np.linspace(0.0, 1.0, n)
    out = np.empty((n, 3), dtype=np.float64)
    for channel in range(3):
        out[:, channel] = np.interp(grid, xs, rgb[:, channel])
    return out


def sample_colormap(name: str, values: np.ndarray) -> np.ndarray:
    """Map values in ``[0, 1]`` to RGB using a colormap."""
    lut = colormap(name)
    idx = np.clip((np.asarray(values, dtype=float) * (len(lut) - 1)).astype(int), 0, len(lut) - 1)
    return lut[idx]
