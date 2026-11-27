"""Raster backend: our own canvas + PNG encoder."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..raster.canvas import Canvas
from ..scene.nodes import Image, Markers, Polylines, Polygons, Rect, Rects, Texts
from ..text import glyph_contours, place_text

__all__ = ["RasterBackend", "render_raster"]


def _clip_px(clip, dpi: float):
    if clip is None:
        return None
    return (clip.x0 * dpi, clip.y0 * dpi, clip.x1 * dpi, clip.y1 * dpi)


def _rotate(points: np.ndarray, angle: float, cx: float, cy: float) -> np.ndarray:
    a = np.deg2rad(angle)
    ca, sa = np.cos(a), np.sin(a)
    x = points[:, 0] - cx
    y = points[:, 1] - cy
    out = np.empty_like(points)
    out[:, 0] = cx + x * ca - y * sa
    out[:, 1] = cy + x * sa + y * ca
    return out


def render_raster(scene, dpi: float = 96.0) -> np.ndarray:
    width = max(int(round(scene.width * dpi)), 1)
    height = max(int(round(scene.height * dpi)), 1)
    canvas = Canvas(width, height, scene.background)

    for element in scene.elements:
        clip = _clip_px(getattr(element, "clip", None), dpi)

        if isinstance(element, Rect):
            _draw_rect(canvas, element, dpi, clip)
        elif isinstance(element, Rects):
            canvas.draw_rects(
                np.asarray(element.x0) * dpi, np.asarray(element.y0) * dpi,
                np.asarray(element.x1) * dpi, np.asarray(element.y1) * dpi,
                element.fill, element.alpha, clip=clip,
            )
        elif isinstance(element, Markers):
            canvas.draw_markers(
                np.asarray(element.x) * dpi, np.asarray(element.y) * dpi,
                np.asarray(element.diam) * dpi, element.colour, element.alpha,
                shape=element.shape, clip=clip,
            )
        elif isinstance(element, Polylines):
            lines = [np.asarray(line, dtype=float) * dpi for line in element.lines]
            canvas.draw_polylines(lines, element.colour, element.width * dpi, element.alpha, clip=clip)
        elif isinstance(element, Polygons):
            polys = [np.asarray(p, dtype=float) * dpi for p in element.polys]
            canvas.fill_path(polys, element.fill, element.alpha, clip=clip)
            if element.stroke is not None and element.linewidth > 0:
                for p in polys:
                    canvas.draw_polylines([np.vstack([p, p[:1]])], element.stroke,
                                          element.linewidth * dpi, element.alpha, clip=clip)
        elif isinstance(element, Texts):
            _draw_texts(canvas, element, dpi, clip)
        elif isinstance(element, Image):
            _draw_image(canvas, element, dpi, clip)

    return canvas.to_uint8()


def _draw_rect(canvas: Canvas, el: Rect, dpi: float, clip) -> None:
    x0 = min(el.x0, el.x1) * dpi
    x1 = max(el.x0, el.x1) * dpi
    y0 = min(el.y0, el.y1) * dpi
    y1 = max(el.y0, el.y1) * dpi
    if abs(y1 - y0) < 0.5:
        if el.fill is not None:
            canvas.draw_polylines([np.array([[x0, y0], [x1, y0]])], el.fill,
                                  max(el.linewidth * dpi, 0.7), el.alpha, clip=clip)
        return
    if abs(x1 - x0) < 0.5:
        if el.fill is not None:
            canvas.draw_polylines([np.array([[x0, y0], [x0, y1]])], el.fill,
                                  max(el.linewidth * dpi, 0.7), el.alpha, clip=clip)
        return
    if el.fill is not None:
        canvas.fill_rect(x0, y0, x1, y1, el.fill, el.alpha, clip=clip)
    if el.stroke is not None and el.linewidth > 0:
        outline = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])
        canvas.draw_polylines([outline], el.stroke, el.linewidth * dpi, el.alpha, clip=clip)


def _draw_texts(canvas: Canvas, el: Texts, dpi: float, clip) -> None:
    for i, text in enumerate(el.text):
        if text is None or text == "":
            continue
        glyphs, _ = place_text(
            str(text), float(el.x[i]), float(el.y[i]), el.size,
            bold=el.bold, hjust=el.hjust, vjust=el.vjust,
        )
        contours = []
        for ch, pen_x, baseline in glyphs:
            for contour in glyph_contours(ch, el.size, bold=el.bold, dpi=dpi):
                c = contour.copy()
                c[:, 0] += pen_x * dpi
                c[:, 1] += baseline * dpi
                contours.append(c)
        if not contours:
            continue
        if el.angle:
            cx = float(el.x[i]) * dpi
            cy = float(el.y[i]) * dpi
            contours = [_rotate(c, el.angle, cx, cy) for c in contours]
        canvas.fill_path(contours, el.colour, el.alpha, clip=clip)


def _draw_image(canvas, el: Image, dpi: float, clip) -> None:
    """Resample an RGBA array into the canvas rectangle (bilinear)."""
    if el.rgba is None:
        return
    arr = np.asarray(el.rgba)
    if arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype(np.uint8)
    if arr.ndim == 2:
        arr = np.dstack([arr, arr, arr])
    sh, sw = arr.shape[:2]

    x0, x1 = sorted((el.x0, el.x1))
    y0, y1 = sorted((el.y0, el.y1))
    px0, px1 = x0 * dpi, x1 * dpi
    py0, py1 = y0 * dpi, y1 * dpi
    if clip is not None:
        px0, py0 = max(px0, clip[0]), max(py0, clip[1])
        px1, py1 = min(px1, clip[2]), min(py1, clip[3])
    ix0, iy0 = max(int(np.floor(px0)), 0), max(int(np.floor(py0)), 0)
    ix1, iy1 = min(int(np.ceil(px1)), canvas.w), min(int(np.ceil(py1)), canvas.h)
    if ix1 <= ix0 or iy1 <= iy0:
        return

    # sample positions (pixel centres) mapped into image space
    u = ((np.arange(ix0, ix1) + 0.5) - px0) / max(px1 - px0, 1e-9)
    v = ((np.arange(iy0, iy1) + 0.5) - py0) / max(py1 - py0, 1e-9)
    u = np.clip(u, 0.0, 1.0) * (sw - 1)
    v = np.clip(v, 0.0, 1.0) * (sh - 1)

    if el.interpolate and sw > 1 and sh > 1:
        u0 = np.floor(u).astype(np.int64)
        v0 = np.floor(v).astype(np.int64)
        u1 = np.minimum(u0 + 1, sw - 1)
        v1 = np.minimum(v0 + 1, sh - 1)
        fu = (u - u0)[None, :, None]
        fv = (v - v0)[:, None, None]
        f = arr[np.ix_(v0, u0)].astype(np.float32)
        g = arr[np.ix_(v0, u1)].astype(np.float32)
        h_ = arr[np.ix_(v1, u0)].astype(np.float32)
        i_ = arr[np.ix_(v1, u1)].astype(np.float32)
        samp = (
            f * (1 - fu) * (1 - fv)
            + g * fu * (1 - fv)
            + h_ * (1 - fu) * fv
            + i_ * fu * fv
        )
    else:
        samp = arr[
            np.clip(np.floor(v).astype(np.int64), 0, sh - 1),
            np.clip(np.floor(u).astype(np.int64), 0, sw - 1),
        ].astype(np.float32)

    rgb = samp[:, :, :3] / 255.0
    a = (samp[:, :, 3] / 255.0 if samp.shape[2] == 4 else np.ones(rgb.shape[:2], np.float32))
    a = a * float(el.alpha)
    region = canvas.rgb[iy0:iy1, ix0:ix1]
    canvas.rgb[iy0:iy1, ix0:ix1] = region * (1.0 - a[..., None]) + rgb * a[..., None]


class RasterBackend:
    name = "raster"

    def __init__(self, dpi: float = 96.0) -> None:
        self.dpi = dpi

    def render(self, scene) -> np.ndarray:
        return render_raster(scene, self.dpi)
