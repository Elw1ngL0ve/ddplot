"""Layout: the ``gtable`` replacement.

Measure -> solve -> place.  Facet panels come straight from the panel table, so
``facet_null``, ``facet_wrap`` and ``facet_grid`` all reuse this solver.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..text import text_width

__all__ = ["Layout", "compute_layout"]


@dataclass
class Layout:
    width: float
    height: float
    panels: dict[int, tuple[float, float, float, float]] = field(default_factory=dict)
    strips: dict[int, tuple[float, float, float, float]] = field(default_factory=dict)
    legend: tuple[float, float, float, float] | None = None
    title_pos: tuple[float, float] | None = None
    subtitle_pos: tuple[float, float] | None = None
    caption_pos: tuple[float, float] | None = None
    plot_area: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


def _label_width(labels: list[str], size: float) -> float:
    if not labels:
        return 0.0
    return max(text_width(str(label), size) for label in labels)


def compute_layout(built, theme: dict) -> Layout:
    width = float(built.plot.width)
    height = float(built.plot.height)
    pad = 0.14
    labels = built.labels or {}

    title = labels.get("title")
    subtitle = labels.get("subtitle")
    caption = labels.get("caption")
    xlab = labels.get("x")
    ylab = labels.get("y")

    top = pad
    if title:
        top += theme["title_size"] / 72.0 * 1.55
    if subtitle:
        top += theme["subtitle_size"] / 72.0 * 1.55

    bottom = pad
    if caption:
        bottom += theme["caption_size"] / 72.0 * 1.7
    bottom += 0.09
    bottom += theme["axis_text_size"] / 72.0 * 1.7
    if xlab:
        bottom += theme["axis_title_size"] / 72.0 * 1.8

    ytick_w = _label_width(built.y_labels, theme["axis_text_size"]) + 0.10
    left = pad + ytick_w + 0.10
    if ylab:
        left += theme["axis_title_size"] / 72.0 * 1.9

    right = width - pad
    legend_pos = (built.theme or {}).get("legend_position", "right")
    legend_rect = None
    if built.legends:
        if legend_pos == "bottom":
            legend_h = 0.9
            legend_rect = (left, height - bottom - legend_h, right, height - bottom)
            bottom += legend_h + 0.05
        elif legend_pos == "left":
            legend_w = 1.25
            legend_rect = (pad, top + 0.05, pad + legend_w, height - bottom)
            left += legend_w + 0.08
        else:
            legend_w = 1.25
            legend_rect = (width - pad - legend_w, top + 0.05, width - pad, height - bottom)
            right -= legend_w + 0.08

    area = (left, top, right, height - bottom)
    if area[2] <= area[0] or area[3] <= area[1]:
        area = (pad, pad, width - pad, height - pad)

    nrow = max(int(built.nrow), 1)
    ncol = max(int(built.ncol), 1)
    gap = 0.10
    facet = nrow * ncol > 1
    strip_h = 0.21 if facet else 0.0

    cell_w = (area[2] - area[0] - (ncol - 1) * gap) / ncol
    cell_h = (area[3] - area[1] - (nrow - 1) * gap) / nrow

    panels: dict[int, tuple[float, float, float, float]] = {}
    strips: dict[int, tuple[float, float, float, float]] = {}
    for info in built.panels:
        row, col = info.row, info.col
        cx0 = area[0] + col * (cell_w + gap)
        cy0 = area[1] + row * (cell_h + gap)
        px0 = cx0
        py0 = cy0 + strip_h
        px1 = cx0 + cell_w
        py1 = cy0 + cell_h
        panels[info.id] = (px0, py0, px1, py1)
        if strip_h:
            strips[info.id] = (cx0, cy0, px1, cy0 + strip_h - 0.02)

    # coord_fixed: shrink each panel so one data unit has the same physical
    # length on both axes.
    coord = getattr(built.plot, "coord", None)
    if getattr(coord, "kind", "") == "fixed":
        ratio = float(getattr(coord, "ratio", 1.0)) or 1.0

        def _span(scale: object) -> float:
            if getattr(scale, "discrete", False):
                return float(getattr(scale, "n", 1))
            lo = getattr(scale, "lo", 0.0)
            hi = getattr(scale, "hi", 1.0)
            try:
                return abs(float(hi) - float(lo)) or 1.0
            except (TypeError, ValueError):
                return 1.0

        target = (_span(built.x_scale) / _span(built.y_scale)) / ratio
        for pid, (px0, py0, px1, py1) in list(panels.items()):
            w, h = px1 - px0, py1 - py0
            if w / h > target:
                new_w = h * target
                cx = (px0 + px1) / 2
                panels[pid] = (cx - new_w / 2, py0, cx + new_w / 2, py1)
            else:
                new_h = w / target
                cy = (py0 + py1) / 2
                panels[pid] = (px0, cy - new_h / 2, px1, cy + new_h / 2)

    title_pos = (area[0], pad) if title else None
    subtitle_pos = None
    if subtitle:
        offset = pad + (theme["title_size"] / 72.0 * 1.55 if title else 0.0)
        subtitle_pos = (area[0], offset)

    caption_pos = None
    if caption:
        caption_pos = (area[0], height - pad)

    return Layout(
        width=width,
        height=height,
        panels=panels,
        strips=strips,
        legend=legend_rect,
        title_pos=title_pos,
        subtitle_pos=subtitle_pos,
        caption_pos=caption_pos,
        plot_area=area,
    )
