"""Themes: named sets of visual defaults plus per-element overrides."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["Theme", "theme", "theme_grey", "theme_minimal", "theme_bw", "theme_void"]


_GREY = {
    "background": "#FFFFFF",
    "panel_background": "#EBEBEB",
    "grid_major": "#FFFFFF",
    "grid_minor": "#FFFFFF",
    "grid_major_width": 1.1,
    "grid_minor_width": 0.5,
    "panel_border": "#000000",
    "panel_border_width": 0.0,
    "axis_line": "#333333",
    "axis_line_width": 0.8,
    "axis_text": "#4D4D4D",
    "axis_text_size": 8.0,
    "axis_title": "#000000",
    "axis_title_size": 9.0,
    "title": "#000000",
    "title_size": 13.0,
    "subtitle": "#4D4D4D",
    "subtitle_size": 9.5,
    "caption": "#7F7F7F",
    "caption_size": 7.5,
    "strip_background": "#D9D9D9",
    "strip_text": "#1A1A1A",
    "strip_text_size": 8.0,
    "legend_title": "#000000",
    "legend_text": "#4D4D4D",
    "legend_text_size": 8.0,
    "legend_title_size": 9.0,
    "legend_key_size": 0.16,
    "legend_position": "right",
    "font": "DejaVu Sans",
    "grid_x": True,
    "grid_y": True,
}

_MINIMAL = {
    **_GREY,
    "panel_background": "#FFFFFF",
    "grid_major": "#E5E5E5",
    "grid_minor": "#F2F2F2",
    "axis_line": "#CCCCCC",
    "panel_border": "#000000",
    "panel_border_width": 0.0,
}

_BW = {
    **_GREY,
    "panel_background": "#FFFFFF",
    "grid_major": "#D9D9D9",
    "grid_minor": "#F0F0F0",
    "panel_border": "#333333",
    "panel_border_width": 1.0,
    "axis_line": "#333333",
}

_VOID = {
    **_GREY,
    "background": "#FFFFFF",
    "panel_background": "#FFFFFF",
    "grid_major": "#FFFFFF",
    "grid_minor": "#FFFFFF",
    "axis_line": "#FFFFFF",
    "axis_text": "#FFFFFF",
    "axis_title": "#FFFFFF",
    "panel_border": "#FFFFFF",
    "panel_border_width": 0.0,
    "grid_x": False,
    "grid_y": False,
}

_BASE = {"grey": _GREY, "minimal": _MINIMAL, "bw": _BW, "void": _VOID}


@dataclass(frozen=True)
class Theme:
    name: str = "grey"
    overrides: dict[str, Any] = field(default_factory=dict)

    def resolve(self) -> dict[str, Any]:
        resolved = dict(_BASE.get(self.name, _GREY))
        resolved.update(self.overrides)
        return resolved


def theme(**overrides: Any) -> Theme:
    """Override individual theme elements, e.g. ``theme(panel_background="white")``."""
    return Theme("grey", overrides)


def theme_grey() -> Theme:
    return Theme("grey")


def theme_minimal() -> Theme:
    return Theme("minimal")


def theme_bw() -> Theme:
    return Theme("bw")


def theme_void() -> Theme:
    return Theme("void")
