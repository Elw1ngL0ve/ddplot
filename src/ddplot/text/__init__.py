"""Font loading, glyph outlines and text measurement.

Fonts are bundled with DDPlot (DejaVu Sans, redistributable) so rendering never
depends on what the host OS has installed.  Glyph outlines are extracted with
``fontTools`` and handed to our own rasteriser — no matplotlib, no FreeType
binding.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

__all__ = [
    "Font",
    "get_font",
    "text_width",
    "text_metrics",
    "glyph_contours",
    "glyph_advance",
    "place_text",
    "font_path",
]

_FONT_DIR = Path(__file__).resolve().parent.parent / "data" / "fonts"


def font_path(bold: bool = False) -> Path:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return _FONT_DIR / name


class _ContourPen(BasePen):
    """Flatten glyph outlines into polylines (font units, y up)."""

    def __init__(self, glyphset, steps: int = 10) -> None:
        super().__init__(glyphset)
        self.contours: list[list[tuple[float, float]]] = []
        self.cur: list[tuple[float, float]] | None = None
        self.steps = steps

    def _moveTo(self, pt) -> None:
        self._flush()
        self.cur = [pt]

    def _lineTo(self, pt) -> None:
        if self.cur is None:
            self.cur = [pt]
        else:
            self.cur.append(pt)

    def _curveToOne(self, p1, p2, p3) -> None:
        if self.cur is None:
            self.cur = [p1]
        p0 = self.cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            mt = 1.0 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
            self.cur.append((x, y))

    def _qCurveToOne(self, p1, p2) -> None:
        if self.cur is None:
            self.cur = [p1]
        p0 = self.cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            self.cur.append((x, y))

    def _closePath(self) -> None:
        self._flush()

    def _endPath(self) -> None:
        self._flush()

    def _flush(self) -> None:
        if self.cur and len(self.cur) >= 3:
            self.contours.append(self.cur)
        self.cur = None


class Font:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.tt = TTFont(self.path, lazy=True)
        self.upm = int(self.tt["head"].unitsPerEm)
        self.cmap = self.tt.getBestCmap() or {}
        self.hmtx = self.tt["hmtx"]
        self.glyphset = self.tt.getGlyphSet()
        hhea = self.tt["hhea"]
        self.ascent = float(hhea.ascent)
        self.descent = float(-hhea.descent)
        self._contours: dict[str, list[np.ndarray]] = {}

    def glyph_name(self, ch: str) -> str | None:
        return self.cmap.get(ord(ch))

    def advance(self, ch: str) -> float:
        name = self.glyph_name(ch)
        if name is None:
            return self.upm * 0.5
        return float(self.hmtx[name][0])

    def contours(self, ch: str) -> list[np.ndarray]:
        if ch in self._contours:
            return self._contours[ch]
        name = self.glyph_name(ch)
        if name is None:
            self._contours[ch] = []
            return []
        pen = _ContourPen(self.glyphset, steps=8)
        try:
            self.glyphset[name].draw(pen)
        except Exception:  # pragma: no cover - malformed glyph
            self._contours[ch] = []
            return []
        pen._flush()
        arrays = [np.asarray(c, dtype=float) for c in pen.contours if len(c) >= 3]
        self._contours[ch] = arrays
        return arrays


@lru_cache(maxsize=4)
def get_font(bold: bool = False) -> Font:
    return Font(font_path(bold))


def text_width(text: str, size_pt: float, bold: bool = False) -> float:
    """Width of ``text`` in inches."""
    font = get_font(bold)
    units = sum(font.advance(ch) for ch in text)
    return units / font.upm * size_pt / 72.0


def text_metrics(size_pt: float, bold: bool = False) -> tuple[float, float]:
    """Return ``(ascent, descent)`` in inches."""
    font = get_font(bold)
    return (
        font.ascent / font.upm * size_pt / 72.0,
        font.descent / font.upm * size_pt / 72.0,
    )


def glyph_advance(ch: str, size_pt: float, bold: bool = False, dpi: float = 72.0) -> float:
    font = get_font(bold)
    return font.advance(ch) / font.upm * size_pt / 72.0 * dpi


def glyph_contours(ch: str, size_pt: float, bold: bool = False, dpi: float = 72.0) -> list[np.ndarray]:
    """Glyph outlines in output units, origin at the baseline, y pointing down."""
    font = get_font(bold)
    scale = size_pt / 72.0 * dpi / font.upm
    out: list[np.ndarray] = []
    for contour in font.contours(ch):
        arr = contour.copy()
        arr[:, 0] *= scale
        arr[:, 1] *= -scale
        out.append(arr)
    return out


def place_text(
    text: str,
    x: float,
    y: float,
    size_pt: float,
    bold: bool = False,
    hjust: float = 0.0,
    vjust: float = 0.5,
) -> tuple[list[tuple[str, float, float]], float]:
    """Lay out a single line of text.

    Returns ``(glyphs, width)`` where each glyph is ``(char, pen_x, baseline_y)``.
    Coordinates are in inches, y down.
    """
    font = get_font(bold)
    advances = [font.advance(ch) / font.upm * size_pt / 72.0 for ch in text]
    width = float(sum(advances))
    ascent, descent = text_metrics(size_pt, bold)
    height = ascent + descent
    # vjust=0 -> bottom of the text sits at y; vjust=1 -> top sits at y.
    top = y - height * (1.0 - vjust)
    baseline = top + ascent
    pen = x - width * hjust
    glyphs: list[tuple[str, float, float]] = []
    for ch, adv in zip(text, advances):
        glyphs.append((ch, pen, baseline))
        pen += adv
    return glyphs, width
