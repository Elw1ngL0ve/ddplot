"""Backend-independent scene description.

All coordinates are in **inches**, with the origin at the top-left corner
(y grows downwards) — the convention both SVG and raster canvases use.  Scene
nodes hold numpy arrays so a million points stay one node, not a million.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

__all__ = [
    "Rect", "Rects", "Markers", "Polylines", "Polygons", "Texts", "Image",
    "Scene", "Clip",
]

RGB = tuple[float, float, float]


@dataclass
class Clip:
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float
    fill: RGB | None = None
    alpha: float = 1.0
    stroke: RGB | None = None
    linewidth: float = 0.0
    clip: Clip | None = None


@dataclass
class Rects:
    """A batch of axis-aligned rectangles (bars, tiles)."""

    x0: np.ndarray
    y0: np.ndarray
    x1: np.ndarray
    y1: np.ndarray
    fill: np.ndarray
    alpha: np.ndarray
    stroke: RGB | None = None
    linewidth: float = 0.0
    clip: Clip | None = None


@dataclass
class Markers:
    x: np.ndarray
    y: np.ndarray
    diam: np.ndarray
    colour: np.ndarray
    alpha: np.ndarray
    shape: Any = "circle"
    clip: Clip | None = None


@dataclass
class Polylines:
    lines: list[np.ndarray]
    colour: RGB
    width: float
    alpha: float = 1.0
    clip: Clip | None = None


@dataclass
class Polygons:
    polys: list[np.ndarray]
    fill: RGB
    alpha: float = 1.0
    stroke: RGB | None = None
    linewidth: float = 0.0
    clip: Clip | None = None


@dataclass
class Texts:
    x: np.ndarray
    y: np.ndarray
    text: list[str]
    size: float
    colour: RGB
    alpha: float = 1.0
    hjust: float = 0.0
    vjust: float = 0.5
    angle: float = 0.0
    bold: bool = False
    clip: Clip | None = None


@dataclass
class Image:
    """A raster image placed in scene (inch) coordinates."""

    x0: float
    y0: float
    x1: float
    y1: float
    rgba: np.ndarray | None = None
    alpha: float = 1.0
    interpolate: bool = True
    clip: Clip | None = None


@dataclass
class Scene:
    width: float
    height: float
    background: RGB
    elements: list[Any] = field(default_factory=list)
    alt: str | None = None

    def add(self, element: Any) -> None:
        self.elements.append(element)
