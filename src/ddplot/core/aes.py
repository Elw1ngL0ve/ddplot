"""Aesthetic mappings and deferred expressions.

This mirrors ``ggplot2::aes()``: an :class:`Aes` object maps an aesthetic name
(``x``, ``y``, ``colour`` ...) to either a column name, a constant, or a
deferred expression such as ``after_stat("count")``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "aes",
    "Aes",
    "Expr",
    "after_stat",
    "after_scale",
    "AfterStat",
    "AfterScale",
    "normalize_aes",
]


class Expr:
    """Base class for deferred aesthetic expressions."""


@dataclass(frozen=True)
class AfterStat(Expr):
    """Aesthetic computed *after* the statistic has run (``after_stat``)."""

    name: str

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"after_stat({self.name!r})"


@dataclass(frozen=True)
class AfterScale(Expr):
    """Aesthetic computed *after* the scale has been applied (``after_scale``)."""

    name: str

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"after_scale({self.name!r})"


def after_stat(name: str) -> AfterStat:
    """Reference a column produced by the layer's statistic."""
    return AfterStat(name)


def after_scale(name: str) -> AfterScale:
    """Reference an aesthetic after scaling (e.g. the mapped colour)."""
    return AfterScale(name)


_ALIASES = {"color": "colour", "c": "colour"}


def normalize_aes(name: str) -> str:
    """Normalise an aesthetic name (``color`` -> ``colour``, ...)."""
    return _ALIASES.get(name, name)


@dataclass(frozen=True)
class Aes:
    """An immutable set of aesthetic mappings."""

    mapping: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        norm: dict[str, Any] = {}
        for key, value in self.mapping.items():
            norm[_ALIASES.get(key, key)] = value
        object.__setattr__(self, "mapping", norm)

    def merged(self, other: "Aes | None") -> "Aes":
        if other is None:
            return self
        merged = dict(self.mapping)
        merged.update(other.mapping)
        return Aes(merged)

    def __or__(self, other: "Aes") -> "Aes":
        return self.merged(other)

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        inner = ", ".join(f"{k}={v!r}" for k, v in self.mapping.items())
        return f"aes({inner})"


def aes(*args: Any, **kwargs: Any) -> Aes:
    """Create an aesthetic mapping.

    Positional form mirrors ggplot2::

        aes("total_bill", "tip")

    Keyword form is preferred::

        aes(x="total_bill", y="tip", colour="day")
    """
    if len(args) > 2:
        raise TypeError("aes() takes at most 2 positional arguments (x, y)")
    mapping: dict[str, Any] = {}
    if len(args) >= 1:
        mapping["x"] = args[0]
    if len(args) >= 2:
        mapping["y"] = args[1]
    mapping.update(kwargs)
    return Aes(mapping)
