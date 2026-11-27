"""The built representation consumed by the renderer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

__all__ = ["ResolvedLayer", "PanelInfo", "LegendItem", "LegendGroup", "BuiltPlot"]


@dataclass
class ResolvedLayer:
    geom: str
    index: int
    panel_ids: np.ndarray

    x: np.ndarray | None = None
    y: np.ndarray | None = None
    xmin: np.ndarray | None = None
    xmax: np.ndarray | None = None
    ymin: np.ndarray | None = None
    ymax: np.ndarray | None = None

    colour: np.ndarray | None = None
    fill: np.ndarray | None = None
    alpha: np.ndarray | None = None
    size: np.ndarray | None = None
    linewidth: np.ndarray | None = None
    shape: Any = "circle"
    text: np.ndarray | None = None

    group: np.ndarray | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class PanelInfo:
    id: int
    row: int
    col: int
    strip: list[str] = field(default_factory=list)


@dataclass
class LegendItem:
    label: str
    colour: tuple[float, float, float] | None = None
    shape: str = "circle"
    fill: tuple[float, float, float] | None = None
    size: float | None = None


@dataclass
class LegendGroup:
    title: str
    items: list[LegendItem]


@dataclass
class BuiltPlot:
    plot: Any
    panels: list[PanelInfo]
    nrow: int
    ncol: int
    layers: list[ResolvedLayer]
    x_scale: Any
    y_scale: Any
    colour_scale: Any = None
    fill_scale: Any = None
    size_scale: Any = None
    alpha_scale: Any = None
    x_breaks: np.ndarray = field(default_factory=lambda: np.array([]))
    y_breaks: np.ndarray = field(default_factory=lambda: np.array([]))
    x_labels: list[str] = field(default_factory=list)
    y_labels: list[str] = field(default_factory=list)
    legends: list[LegendGroup] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    theme: dict[str, Any] = field(default_factory=dict)
    flipped: bool = False
    warnings: list[str] = field(default_factory=list)
