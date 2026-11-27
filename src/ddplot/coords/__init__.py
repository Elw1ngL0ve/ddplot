"""Coordinate systems."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Coord", "CoordCartesian", "CoordFlip", "CoordFixed", "CoordPolar",
           "coord_cartesian", "coord_flip", "coord_fixed", "coord_polar"]


@dataclass(frozen=True)
class Coord:
    kind: str = "cartesian"
    xlim: tuple[float, float] | None = None
    ylim: tuple[float, float] | None = None

    @property
    def flipped(self) -> bool:
        return self.kind == "flip"


@dataclass(frozen=True)
class CoordCartesian(Coord):
    kind: str = "cartesian"


@dataclass(frozen=True)
class CoordFlip(Coord):
    kind: str = "flip"


@dataclass(frozen=True)
class CoordFixed(Coord):
    kind: str = "fixed"
    ratio: float = 1.0


@dataclass(frozen=True)
class CoordPolar(Coord):
    kind: str = "polar"
    theta: str = "x"       # which aesthetic becomes the angle
    start: float = 0.0     # radians
    direction: int = 1     # 1 = clockwise, -1 = anticlockwise


def coord_cartesian(
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
) -> CoordCartesian:
    return CoordCartesian(xlim=xlim, ylim=ylim)


def coord_flip() -> CoordFlip:
    return CoordFlip()


def coord_fixed(ratio: float = 1.0) -> CoordFixed:
    return CoordFixed(ratio=float(ratio))


def coord_polar(theta: str = "x", start: float = 0.0, direction: int = 1) -> CoordPolar:
    return CoordPolar(theta=theta, start=float(start), direction=int(direction))
