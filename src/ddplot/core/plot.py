"""The immutable plot specification and the ``+`` operator."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from .aes import Aes
from .layer import Layer

__all__ = ["Plot"]


@dataclass(frozen=True)
class Plot:
    """An immutable description of a chart.

    Adding a layer/scale/theme returns a *new* ``Plot``; nothing is mutated.
    """

    data: Any = None
    mapping: Aes = field(default_factory=Aes)
    layers: tuple[Layer, ...] = ()
    scales: tuple[Any, ...] = ()
    facet: Any = None
    coord: Any = None
    theme: Any = None
    labels: dict[str, str] = field(default_factory=dict)
    defaults: dict[str, Any] = field(default_factory=dict)
    width: float = 6.4
    height: float = 4.0

    def __add__(self, other: Any) -> "Plot":
        if other is None:
            return self
        if isinstance(other, Layer):
            return replace(self, layers=self.layers + (other,))
        if isinstance(other, dict):
            return replace(self, labels={**self.labels, **other})
        if isinstance(other, (list, tuple)):
            out: Plot = self
            for item in other:
                out = out + item
            return out
        # Theme / Facet / Coord / Scale are duck-typed to avoid import cycles.
        kind = type(other).__name__
        if kind in {"Theme"}:
            return replace(self, theme=other)
        if kind in {"FacetNull", "FacetWrap", "FacetGrid"}:
            return replace(self, facet=other)
        if kind in {"CoordCartesian", "CoordFlip", "CoordFixed", "CoordPolar"}:
            return replace(self, coord=other)
        if hasattr(other, "train") and hasattr(other, "map"):
            return replace(self, scales=self.scales + (other,))
        raise TypeError(f"cannot add {type(other)!r} to a Plot")

    __radd__ = __add__

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"<DDPlot: {len(self.layers)} layer(s)>"
