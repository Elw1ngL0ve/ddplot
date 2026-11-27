"""A single grammar layer (a geom + optional stat/position)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .aes import Aes

__all__ = ["Layer"]


@dataclass(frozen=True)
class Layer:
    """One drawing layer.

    ``geom`` names the geometry (``point``, ``line`` ...).  ``params`` holds
    fixed style values (``colour="red"``) and geometry options (``bins=30``).
    """

    geom: str
    mapping: Aes | None = None
    data: Any = None
    stat: str | None = None
    position: str = "identity"
    params: dict[str, Any] = field(default_factory=dict)

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"<Layer geom={self.geom}>"
