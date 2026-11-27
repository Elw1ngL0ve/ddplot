"""Backend protocol and registry."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = ["Backend", "get_backend", "register_backend", "available_backends"]


@runtime_checkable
class Backend(Protocol):
    name: str

    def render(self, scene: Any) -> Any:  # pragma: no cover - protocol
        ...


_REGISTRY: dict[str, Any] = {}


def register_backend(name: str, factory: Any) -> None:
    _REGISTRY[name] = factory


def get_backend(name: str) -> Any:
    if name not in _REGISTRY:
        raise ValueError(
            f"unknown backend {name!r}; available: {', '.join(sorted(_REGISTRY))}"
        )
    return _REGISTRY[name]


def available_backends() -> list[str]:
    return sorted(_REGISTRY)
