"""Geometry constructors — the grammar half of the API."""

from __future__ import annotations

from typing import Any

from ..core.aes import Aes, normalize_aes
from ..core.layer import Layer

__all__ = [
    "geom_point", "geom_line", "geom_path", "geom_step", "geom_area", "geom_ribbon",
    "geom_bar", "geom_col", "geom_histogram", "geom_density", "geom_smooth",
    "geom_text", "geom_label", "geom_tile", "geom_rect", "geom_segment",
    "geom_rule", "geom_hline", "geom_vline", "geom_boxplot", "geom_violin",
    "geom_errorbar", "geom_pointrange", "geom_hex", "geom_image", "geom_rug",
]


def _layer(geom: str, mapping: Aes | None, data: Any, stat: str | None,
           position: str, params: dict[str, Any]) -> Layer:
    params = {normalize_aes(k): v for k, v in params.items()}
    return Layer(geom, mapping, data, stat, position, params)


def geom_point(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("point", mapping, data, None, "identity", params)


def geom_line(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("line", mapping, data, None, "identity", params)


def geom_path(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("path", mapping, data, None, "identity", params)


def geom_step(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("step", mapping, data, None, "identity", params)


def geom_area(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("area", mapping, data, None, "identity", params)


def _require(mapping: Aes | None, params: dict[str, Any], geom: str,
             *names: str) -> None:
    mapped = set(mapping.mapping) if mapping is not None else set()
    given = {normalize_aes(k) for k in params}
    missing = [n for n in names if n not in mapped and n not in given]
    if missing:
        example = ", ".join(f'{n}="column"' for n in names)
        raise ValueError(
            f"geom_{geom} needs {', '.join(names)}; "
            f"pass them as columns, e.g. geom_{geom}({example}) "
            f"or via aes({example})"
        )


def geom_ribbon(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    _require(mapping, params, "ribbon", "ymin", "ymax")
    return _layer("ribbon", mapping, data, None, "identity", params)


def geom_bar(mapping: Aes | None = None, data: Any = None, stat: str = "count", **params: Any) -> Layer:
    return _layer("bar", mapping, data, stat, params.pop("position", "stack"), params)


def geom_col(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("col", mapping, data, "identity", params.pop("position", "stack"), params)


def geom_histogram(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("bar", mapping, data, "bin", params.pop("position", "stack"), params)


def geom_density(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("density", mapping, data, "density", "identity", params)


def geom_smooth(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("smooth", mapping, data, "smooth", "identity", params)


def geom_text(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    _require(mapping, params, "text", "label")
    return _layer("text", mapping, data, None, "identity", params)


def geom_label(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    _require(mapping, params, "label", "label")
    return _layer("label", mapping, data, None, "identity", params)


def geom_tile(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("tile", mapping, data, None, "identity", params)


def geom_rect(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("rect", mapping, data, None, "identity", params)


def geom_segment(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("segment", mapping, data, None, "identity", params)


def geom_rule(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("rule", mapping, data, None, "identity", params)


def geom_hline(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    params.setdefault("intercept", params.pop("yintercept", 0.0))
    params["orientation"] = "h"
    return _layer("rule", mapping, data, None, "identity", params)


def geom_vline(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    params.setdefault("intercept", params.pop("xintercept", 0.0))
    params["orientation"] = "v"
    return _layer("rule", mapping, data, None, "identity", params)


def geom_boxplot(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("box", mapping, data, "box", "identity", params)


def geom_violin(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("violin", mapping, data, "violin", "identity", params)


def geom_errorbar(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("errorbar", mapping, data, None, "identity", params)


def geom_pointrange(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("pointrange", mapping, data, None, "identity", params)


def geom_hex(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    return _layer("hex", mapping, data, None, "identity", params)


def geom_rug(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    """Tick marks along the panel edges showing each observation.

    ``sides`` picks the edges (any of ``"tblr"``, default ``"bl"``) and
    ``length`` is the tick length as a fraction of the panel (default 0.03).
    """
    return _layer("rug", mapping, data, None, "identity", params)


def geom_image(mapping: Aes | None = None, data: Any = None, **params: Any) -> Layer:
    """Place raster images in data coordinates.

    ``image=`` takes an ``(H, W, 3)``/``(H, W, 4)`` uint8 array (or a column of
    them).  Position it with ``xmin/xmax/ymin/ymax``, with ``x``/``y`` plus a
    ``width``/``height`` in data units (or ``width_frac``/``height_frac`` of the
    panel range), or omit coordinates entirely to cover the whole panel —
    useful for background images and annotations.
    """
    return _layer("image", mapping, data, None, "identity", params)
