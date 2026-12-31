"""Turn a :class:`BuiltPlot` into a backend-agnostic :class:`Scene`."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..layout import compute_layout
from ..text import place_text, text_metrics, text_width
from .nodes import Clip, Image, Markers, Polylines, Polygons, Rect, Rects, Scene, Texts

__all__ = ["emit_scene"]

MM = 1.0 / 25.4


def _rgb(c: Any) -> tuple[float, float, float]:
    if isinstance(c, str):
        from ..scales import parse_colour

        return parse_colour(c)
    arr = np.asarray(c, dtype=float)
    return (float(arr[0]), float(arr[1]), float(arr[2]))


def _hex(c: Any) -> str:
    from ..colormaps import rgb_to_hex

    return rgb_to_hex(_rgb(c))


def _px(rect: tuple[float, float, float, float], nx, ny):
    x0, y0, x1, y1 = rect
    return x0 + np.asarray(nx) * (x1 - x0), y0 + (1.0 - np.asarray(ny)) * (y1 - y0)


def _positions(scale, breaks) -> np.ndarray:
    values = np.asarray(breaks, dtype=float)
    if getattr(scale, "discrete", False):
        return values
    return np.asarray(scale.map(values))


def emit_scene(built) -> Scene:
    theme = built.theme
    layout = compute_layout(built, theme)
    scene = Scene(
        width=layout.width,
        height=layout.height,
        background=_rgb(theme["background"]),
    )
    scene_labels = built.labels or {}
    scene.alt = scene_labels.get("alt") or scene_labels.get("title") or "DDPlot chart"

    # The scene background already covers the whole figure; no need to draw
    # another full-size rectangle on top of it.
    x_positions = _positions(built.x_scale, built.x_breaks)
    y_positions = _positions(built.y_scale, built.y_breaks)
    polar = getattr(getattr(built.plot, "coord", None), "kind", "") == "polar"
    coord = built.plot.coord

    # ------------------------------------------------------------------
    # panels, grid, data
    # ------------------------------------------------------------------
    for info in built.panels:
        rect = layout.panels.get(info.id)
        if rect is None:
            continue
        x0, y0, x1, y1 = rect
        clip = Clip(x0, y0, x1, y1)

        if polar:
            cx, cy, radius = _polar_frame(rect)
            ring = np.linspace(0.0, 2.0 * np.pi, 129)
            circle = np.column_stack([cx + radius * np.cos(ring),
                                      cy + radius * np.sin(ring)])
            scene.add(Polygons([circle], _rgb(theme["panel_background"])))
            grid_colour = _rgb(theme["grid_major"])
            grid_w = theme.get("grid_major_width", 1.0) / 72.0
            if theme.get("grid_y", True):
                for pos in y_positions:
                    if 0.0 < pos <= 1.0:
                        scene.add(Polygons(
                            [np.column_stack([cx + pos * radius * np.cos(ring),
                                              cy + pos * radius * np.sin(ring)])],
                            grid_colour, linewidth=0.0, stroke=grid_colour, clip=clip))
        else:
            scene.add(Rect(x0, y0, x1, y1, fill=_rgb(theme["panel_background"]), clip=None))

            # grid lines
            if theme.get("grid_x", True):
                for pos in x_positions:
                    if 0.0 <= pos <= 1.0:
                        gx = x0 + float(pos) * (x1 - x0)
                        scene.add(Rect(gx, y0, gx, y1, fill=_rgb(theme["grid_major"]),
                                       linewidth=theme.get("grid_major_width", 1.0) / 72.0, clip=clip))
            if theme.get("grid_y", True):
                for pos in y_positions:
                    if 0.0 <= pos <= 1.0:
                        gy = y0 + (1.0 - float(pos)) * (y1 - y0)
                        scene.add(Rect(x0, gy, x1, gy, fill=_rgb(theme["grid_major"]),
                                       linewidth=theme.get("grid_major_width", 1.0) / 72.0, clip=clip))

            # panel border
            border_w = theme.get("panel_border_width", 0.0)
            if border_w:
                scene.add(Rect(x0, y0, x1, y1, fill=None, stroke=_rgb(theme["panel_border"]),
                               linewidth=border_w / 72.0))

        # data
        for layer in built.layers:
            mask = layer.panel_ids == info.id
            if not np.any(mask):
                continue
            if polar:
                scene.elements.extend(_emit_polar_layer(layer, mask, rect, clip, built, theme))
            else:
                scene.elements.extend(_emit_layer(layer, mask, rect, clip, built, theme))

        # strips
        strip_rect = layout.strips.get(info.id)
        if strip_rect and info.strip:
            sx0, sy0, sx1, sy1 = strip_rect
            scene.add(Rect(sx0, sy0, sx1, sy1, fill=_rgb(theme["strip_background"])))
            text = "  ".join(info.strip)
            scene.add(Texts(
                np.array([(sx0 + sx1) / 2.0]), np.array([(sy0 + sy1) / 2.0]),
                [text], theme["strip_text_size"], _rgb(theme["strip_text"]),
                hjust=0.5, vjust=0.5, bold=True,
            ))

    # ------------------------------------------------------------------
    # axes
    # ------------------------------------------------------------------
    if not polar:
        _emit_axes(scene, built, layout, theme, x_positions, y_positions)

    # ------------------------------------------------------------------
    # titles
    # ------------------------------------------------------------------
    labels = built.labels or {}
    if layout.title_pos and labels.get("title"):
        tx, ty = layout.title_pos
        scene.add(Texts(np.array([tx]), np.array([ty]), [labels["title"]],
                        theme["title_size"], _rgb(theme["title"]),
                        hjust=0.0, vjust=1.0, bold=True))
    if layout.subtitle_pos and labels.get("subtitle"):
        tx, ty = layout.subtitle_pos
        scene.add(Texts(np.array([tx]), np.array([ty]), [labels["subtitle"]],
                        theme["subtitle_size"], _rgb(theme["subtitle"]),
                        hjust=0.0, vjust=1.0))
    if layout.caption_pos and labels.get("caption"):
        tx, ty = layout.caption_pos
        scene.add(Texts(np.array([tx]), np.array([ty]), [labels["caption"]],
                        theme["caption_size"], _rgb(theme["caption"]),
                        hjust=0.0, vjust=0.0))

    # ------------------------------------------------------------------
    # legend
    # ------------------------------------------------------------------
    if layout.legend and built.legends:
        _emit_legend(scene, built, layout, theme)

    return scene


# ---------------------------------------------------------------------------
# polar coordinates
# ---------------------------------------------------------------------------


def _polar_frame(rect):
    cx = (rect[0] + rect[2]) / 2.0
    cy = (rect[1] + rect[3]) / 2.0
    radius = 0.5 * min(rect[2] - rect[0], rect[3] - rect[1]) * 0.92
    return cx, cy, radius


def _polar_xy(rect, theta, r, coord):
    cx, cy, radius = _polar_frame(rect)
    start = float(getattr(coord, "start", 0.0))
    direction = float(getattr(coord, "direction", 1))
    angles = start + direction * 2.0 * np.pi * np.asarray(theta, dtype=float)
    rr = np.asarray(r, dtype=float) * radius
    return cx + rr * np.sin(angles), cy - rr * np.cos(angles)


def _wedge_poly(rect, coord, t0, t1, r0, r1):
    cx, cy, radius = _polar_frame(rect)
    start = float(getattr(coord, "start", 0.0))
    direction = float(getattr(coord, "direction", 1))
    a0 = start + direction * 2.0 * np.pi * t0
    a1 = start + direction * 2.0 * np.pi * t1
    # Overlap neighbouring wedges by a hair so antialiased edges meet without
    # a background sliver showing through.
    pad = 0.0035
    if a1 >= a0:
        a0 -= pad
        a1 += pad
    else:
        a0 += pad
        a1 -= pad
    steps = int(min(128, max(3, np.ceil(abs(a1 - a0) / (2.0 * np.pi) * 64))))
    angles = np.linspace(a0, a1, steps + 1)
    ox = cx + r1 * radius * np.sin(angles)
    oy = cy - r1 * radius * np.cos(angles)
    if r0 <= 1e-9:
        ix = np.array([cx])
        iy = np.array([cy])
    else:
        inner = angles[::-1]
        ix = cx + r0 * radius * np.sin(inner)
        iy = cy - r0 * radius * np.cos(inner)
    return np.column_stack([np.concatenate([ox, ix]), np.concatenate([oy, iy])])


def _emit_polar_layer(layer, mask, rect, clip, built, theme) -> list[Any]:
    coord = built.plot.coord
    theta_is_x = getattr(coord, "theta", "x") == "x"
    geom = layer.geom
    out: list[Any] = []

    groups: dict[tuple[float, float, float], list[np.ndarray]] = {}
    alphas: dict[tuple[float, float, float], float] = {}

    if geom in ("bar", "col", "tile", "rect"):
        if theta_is_x:
            t0 = layer.xmin[mask]
            t1 = layer.xmax[mask]
            r0 = layer.ymin[mask]
            r1 = layer.ymax[mask]
        else:
            t0 = layer.ymin[mask]
            t1 = layer.ymax[mask]
            if geom in ("bar", "col"):
                r0 = np.zeros(int(mask.sum()))
                r1 = np.ones(int(mask.sum()))
            else:
                r0 = layer.xmin[mask]
                r1 = layer.xmax[mask]
        if geom in ("bar", "col"):
            # Normalise the angular span so a bar chart becomes a full pie
            # instead of leaving expansion gaps at 12 o'clock.
            lo = float(np.nanmin(t0))
            hi = float(np.nanmax(t1))
            if hi > lo:
                t0 = (t0 - lo) / (hi - lo)
                t1 = (t1 - lo) / (hi - lo)
        fills = layer.fill[mask]
        alpha = layer.alpha[mask]
        for i in range(len(t0)):
            key = tuple(np.round(fills[i], 6))
            groups.setdefault(key, []).append(
                _wedge_poly(rect, coord, float(t0[i]), float(t1[i]),
                            float(r0[i]), float(r1[i])))
            alphas[key] = float(alpha[i])
        for key, polys in groups.items():
            out.append(Polygons(polys, key, alphas[key], clip=clip))
        return out

    if geom in ("point", "hex"):
        theta = layer.x[mask] if theta_is_x else layer.y[mask]
        r = layer.y[mask] if theta_is_x else layer.x[mask]
        x, y = _polar_xy(rect, theta, r, coord)
        diam = np.asarray(layer.size[mask], dtype=float) * MM
        out.append(Markers(x, y, diam, layer.colour[mask], layer.alpha[mask],
                           shape=layer.shape, clip=clip))
        return out

    if geom in ("line", "path", "step", "smooth"):
        theta = layer.x[mask] if theta_is_x else layer.y[mask]
        r = layer.y[mask] if theta_is_x else layer.x[mask]
        groups_rows = layer.group[mask]
        colours = layer.colour[mask]
        alpha = float(np.mean(layer.alpha[mask]))
        width = float(np.mean(layer.linewidth[mask])) * MM
        order = np.argsort(groups_rows, kind="stable")
        gsorted = groups_rows[order]
        bounds = np.nonzero(np.diff(gsorted))[0] + 1
        for chunk in np.split(order, bounds):
            if len(chunk) == 0:
                continue
            idx = np.argsort(theta[chunk]) if geom in ("line", "smooth") else np.arange(len(chunk))
            x, y = _polar_xy(rect, theta[chunk][idx], r[chunk][idx], coord)
            pts = np.column_stack([x, y])
            out.append(Polylines([pts], _rgb(colours[chunk[0]]), width, alpha, clip=clip))
        return out

    if geom in ("text", "label"):
        theta = layer.x[mask] if theta_is_x else layer.y[mask]
        r = layer.y[mask] if theta_is_x else layer.x[mask]
        x, y = _polar_xy(rect, theta, r, coord)
        size = float(layer.params.get("size", 3.6))
        out.append(Texts(x, y, list(layer.text[mask]), size, _rgb(layer.colour[mask][0]),
                         alpha=float(np.mean(layer.alpha[mask])),
                         hjust=float(layer.params.get("hjust", 0.5)),
                         vjust=float(layer.params.get("vjust", 0.5)), clip=clip))
        return out

    if geom in ("area", "density", "ribbon", "smooth") and layer.ymin is not None:
        # Radial bands are approximated by transforming the boundary edges.
        return out

    return out


def _emit_layer(layer, mask, rect, clip, built, theme) -> list[Any]:
    geom = layer.geom
    out: list[Any] = []

    if geom in ("point",):
        x, y = _px(rect, layer.x[mask], layer.y[mask])
        diam = np.asarray(layer.size[mask], dtype=float) * MM
        out.append(Markers(x, y, diam, layer.colour[mask], layer.alpha[mask],
                           shape=layer.shape, clip=clip))
        return out

    if geom == "hex":
        out.extend(_emit_hex(layer, mask, rect, clip))
        return out

    if geom in ("line", "path", "step"):
        out.extend(_emit_lines(layer, mask, rect, clip, geom))
        return out

    if geom in ("area", "density"):
        out.extend(_emit_areas(layer, mask, rect, clip, built, geom))
        return out

    if geom == "ribbon":
        out.extend(_emit_ribbon(layer, mask, rect, clip))
        return out

    if geom == "smooth":
        if layer.ymin is not None and layer.ymax is not None:
            out.extend(_emit_ribbon(layer, mask, rect, clip, alpha=0.22))
        out.extend(_emit_lines(layer, mask, rect, clip, "smooth"))
        return out

    if geom in ("bar", "col", "tile", "rect"):
        out.append(_emit_rects(layer, mask, rect, clip))
        return out

    if geom in ("text", "label"):
        x, y = _px(rect, layer.x[mask], layer.y[mask])
        size = float(layer.params.get("size", 3.6))
        hjust = float(layer.params.get("hjust", 0.5))
        vjust = float(layer.params.get("vjust", 0.5))
        out.append(Texts(x, y, list(layer.text[mask]), size, _rgb(layer.colour[mask][0]),
                         alpha=float(np.mean(layer.alpha[mask])), hjust=hjust, vjust=vjust,
                         clip=clip))
        return out

    if geom in ("segment", "errorbar", "pointrange"):
        out.extend(_emit_segments(layer, mask, rect, clip))
        return out

    if geom == "rule":
        out.append(_emit_rule(layer, mask, rect, clip, built))
        return out

    if geom == "box":
        out.extend(_emit_box(layer, mask, rect, clip))
        return out

    if geom == "violin":
        out.extend(_emit_violin(layer, mask, rect, clip))
        return out

    if geom == "image":
        out.extend(_emit_image(layer, mask, rect, clip))
        return out

    if geom == "rug":
        out.extend(_emit_rug(layer, mask, rect, clip))
        return out

    return out


def _emit_rug(layer, mask, rect, clip) -> list[Any]:
    """Edge ticks as one batched ``Rects`` node (fully vectorised)."""
    sides = str(layer.params.get("sides", "bl")).lower()
    frac = float(layer.params.get("length", 0.03))
    if frac <= 0 or not sides:
        return []
    x0, y0, x1, y1 = rect
    w = float(np.mean(layer.linewidth[mask])) * MM if layer.linewidth is not None else 0.5 * MM
    w = max(w, 0.5 * MM)

    xs = ys = None
    if layer.x is not None:
        xs = x0 + np.asarray(layer.x[mask], dtype=float) * (x1 - x0)
    if layer.y is not None:
        ys = y0 + (1.0 - np.asarray(layer.y[mask], dtype=float)) * (y1 - y0)

    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    if "b" in sides and xs is not None:
        tick = frac * (y1 - y0)
        ix = np.arange(len(xs))
        parts.append((xs - w / 2, np.full(len(xs), y1 - tick),
                      xs + w / 2, np.full(len(xs), y1), ix))
    if "t" in sides and xs is not None:
        tick = frac * (y1 - y0)
        ix = np.arange(len(xs))
        parts.append((xs - w / 2, np.full(len(xs), y0),
                      xs + w / 2, np.full(len(xs), y0 + tick), ix))
    if "l" in sides and ys is not None:
        tick = frac * (x1 - x0)
        iy = np.arange(len(ys))
        parts.append((np.full(len(ys), x0), ys - w / 2,
                      np.full(len(ys), x0 + tick), ys + w / 2, iy))
    if "r" in sides and ys is not None:
        tick = frac * (x1 - x0)
        iy = np.arange(len(ys))
        parts.append((np.full(len(ys), x1 - tick), ys - w / 2,
                      np.full(len(ys), x1), ys + w / 2, iy))
    if not parts:
        return []

    rx0 = np.concatenate([p[0] for p in parts])
    ry0 = np.concatenate([p[1] for p in parts])
    rx1 = np.concatenate([p[2] for p in parts])
    ry1 = np.concatenate([p[3] for p in parts])
    idx = np.concatenate([p[4] for p in parts])
    n = len(rx0)
    if layer.colour is not None:
        cols = np.asarray(layer.colour[mask], dtype=float)
        colours = cols[idx] if len(cols) == int(mask.sum()) else cols[:1].repeat(n, axis=0)
    else:
        colours = np.tile(np.array([0.2, 0.2, 0.2]), (n, 1))
    if layer.alpha is not None:
        al = np.asarray(layer.alpha[mask], dtype=float)
        alphas = al[idx] if len(al) == int(mask.sum()) else al[:1].repeat(n)
    else:
        alphas = np.ones(n)
    return [Rects(rx0, ry0, rx1, ry1, colours, alphas, clip=clip)]


def _emit_image(layer, mask, rect, clip) -> list[Any]:
    """Turn resolved image layers into scene ``Image`` nodes."""
    out: list[Any] = []
    images = layer.extra.get("images")
    if images is None:
        return out
    single = bool(layer.extra.get("image_single"))
    panel = bool(layer.extra.get("panel"))
    rows = np.nonzero(mask)[0]
    if panel or single:
        # one raster covers the panel, or one raster sits at one position
        rows = rows[:1]
    for i in rows:
        rgba = images if single else images[i]
        if rgba is None:
            continue
        if panel:
            x0, y0, x1, y1 = rect
        else:
            if layer.xmin is None or layer.ymin is None:
                x0, y0, x1, y1 = rect
            else:
                xs, ys = _px(rect,
                             [float(layer.xmin[i]), float(layer.xmax[i])],
                             [float(layer.ymin[i]), float(layer.ymax[i])])
                x0, x1 = (xs[0], xs[1]) if xs[0] <= xs[1] else (xs[1], xs[0])
                y0, y1 = (ys[0], ys[1]) if ys[0] <= ys[1] else (ys[1], ys[0])
        alpha = float(layer.alpha[i]) if layer.alpha is not None else 1.0
        out.append(Image(x0, y0, x1, y1, rgba=rgba, alpha=alpha, clip=clip))
    return out


def _emit_lines(layer, mask, rect, clip, geom: str) -> list[Any]:
    out = []
    x, y = _px(rect, layer.x[mask], layer.y[mask])
    groups = layer.group[mask]
    colours = layer.colour[mask]
    alpha = float(np.mean(layer.alpha[mask]))
    width = float(np.mean(layer.linewidth[mask])) * MM
    order = np.argsort(groups, kind="stable")
    groups_sorted = groups[order]
    boundaries = np.nonzero(np.diff(groups_sorted))[0] + 1
    for chunk in np.split(order, boundaries):
        if len(chunk) == 0:
            continue
        cx, cy = x[chunk], y[chunk]
        if geom in ("line", "path", "smooth"):
            sort_idx = np.argsort(cx) if geom in ("line", "smooth") else np.arange(len(cx))
            cx, cy = cx[sort_idx], cy[sort_idx]
        elif geom == "step":
            sx = np.repeat(cx, 2)[1:]
            sy = np.repeat(cy, 2)[:-1]
            cx, cy = sx, sy
        pts = np.column_stack([cx, cy])
        out.append(Polylines([pts], _rgb(colours[chunk[0]]), width, alpha, clip=clip))
    return out


def _emit_areas(layer, mask, rect, clip, built, geom) -> list[Any]:
    out = []
    x, y = _px(rect, layer.x[mask], layer.y[mask])
    groups = layer.group[mask]
    fills = layer.fill[mask]
    alpha = float(np.mean(layer.alpha[mask]))

    if geom == "area":
        base = float(layer.extra.get("baseline", 0.0))
        baseline = rect[1] + (1.0 - base) * (rect[3] - rect[1])
    else:
        base_n = float(built.y_scale.map(np.array([0.0]))[0])
        baseline = rect[1] + (1.0 - base_n) * (rect[3] - rect[1])

    order = np.argsort(groups, kind="stable")
    groups_sorted = groups[order]
    boundaries = np.nonzero(np.diff(groups_sorted))[0] + 1
    for chunk in np.split(order, boundaries):
        if len(chunk) == 0:
            continue
        cx, cy = x[chunk], y[chunk]
        idx = np.argsort(cx)
        cx, cy = cx[idx], cy[idx]
        poly = np.column_stack([
            np.concatenate([cx, cx[::-1]]),
            np.concatenate([cy, np.full(len(cx), baseline)]),
        ])
        out.append(Polygons([poly], _rgb(fills[chunk[0]]), alpha, clip=clip))
    return out


def _emit_ribbon(layer, mask, rect, clip, alpha: float | None = None) -> list[Any]:
    out = []
    x = _px(rect, layer.x[mask], np.zeros(int(mask.sum())))[0]
    ymin = _px(rect, layer.x[mask], layer.ymin[mask])[1]
    ymax = _px(rect, layer.x[mask], layer.ymax[mask])[1]
    groups = layer.group[mask]
    fills = layer.fill[mask]
    if alpha is None:
        alpha = float(np.mean(layer.alpha[mask]))
    order = np.argsort(groups, kind="stable")
    groups_sorted = groups[order]
    boundaries = np.nonzero(np.diff(groups_sorted))[0] + 1
    for chunk in np.split(order, boundaries):
        if len(chunk) == 0:
            continue
        idx = np.argsort(x[chunk])
        cx = x[chunk][idx]
        top = ymin[chunk][idx]
        bottom = ymax[chunk][idx]
        poly = np.column_stack([
            np.concatenate([cx, cx[::-1]]),
            np.concatenate([top, bottom[::-1]]),
        ])
        out.append(Polygons([poly], _rgb(fills[chunk[0]]), alpha, clip=clip))
    return out


def _emit_rects(layer, mask, rect, clip) -> Rects:
    x0, y0 = _px(rect, layer.xmin[mask], layer.ymin[mask])
    x1, y1 = _px(rect, layer.xmax[mask], layer.ymax[mask])
    left = np.minimum(x0, x1)
    right = np.maximum(x0, x1)
    top = np.minimum(y0, y1)
    bottom = np.maximum(y0, y1)
    return Rects(left, top, right, bottom, layer.fill[mask], layer.alpha[mask],
                 stroke=_rgb(layer.params["colour"]) if "colour" in layer.params else None,
                 linewidth=float(layer.params.get("linewidth", 0.0)) * MM, clip=clip)


def _emit_hex(layer, mask, rect, clip) -> list[Any]:
    out: list[Any] = []
    x, y = _px(rect, layer.x[mask], layer.y[mask])
    rx = np.asarray(layer.extra["hex_rx"])[mask] * (rect[2] - rect[0]) * 1.02
    ry = np.asarray(layer.extra["hex_ry"])[mask] * (rect[3] - rect[1]) * 1.02
    fills = layer.fill[mask]
    alphas = layer.alpha[mask]
    angles = np.pi / 6.0 + np.arange(6) * np.pi / 3.0
    groups: dict[tuple[float, float, float], list[np.ndarray]] = {}
    group_alpha: dict[tuple[float, float, float], float] = {}
    for i in range(len(x)):
        poly = np.column_stack([x[i] + rx[i] * np.cos(angles),
                                y[i] + ry[i] * np.sin(angles)])
        key = tuple(np.round(fills[i], 4))
        groups.setdefault(key, []).append(poly)
        group_alpha[key] = float(alphas[i])
    for key, polys in groups.items():
        out.append(Polygons(polys, key, group_alpha[key], clip=clip))
    return out


def _emit_segments(layer, mask, rect, clip) -> list[Any]:
    out = []
    colour = _rgb(layer.colour[mask][0])
    width = float(np.mean(layer.linewidth[mask])) * MM
    alpha = float(np.mean(layer.alpha[mask]))
    if layer.geom in ("errorbar", "pointrange"):
        if layer.extra.get("flipped"):
            y = _px(rect, layer.y[mask], layer.y[mask])[1]
            lo = _px(rect, layer.xmin[mask], layer.y[mask])[0]
            hi = _px(rect, layer.xmax[mask], layer.y[mask])[0]
            lines = [np.array([[lo[i], y[i]], [hi[i], y[i]]]) for i in range(len(y))]
            cap = 0.04
            for i in range(len(y)):
                lines.append(np.array([[lo[i], y[i] - cap], [lo[i], y[i] + cap]]))
                lines.append(np.array([[hi[i], y[i] - cap], [hi[i], y[i] + cap]]))
            out.append(Polylines(lines, colour, width, alpha, clip=clip))
            if layer.geom == "pointrange" and layer.x is not None:
                cx = _px(rect, layer.x[mask], layer.y[mask])[0]
                out.append(Markers(cx, y, np.full(len(y), 0.06),
                                   np.tile(np.asarray(colour), (len(y), 1)),
                                   np.full(len(y), alpha), clip=clip))
            return out
        x = _px(rect, layer.x[mask], layer.ymin[mask])[0]
        lo = _px(rect, layer.x[mask], layer.ymin[mask])[1]
        hi = _px(rect, layer.x[mask], layer.ymax[mask])[1]
        lines = [np.array([[x[i], lo[i]], [x[i], hi[i]]]) for i in range(len(x))]
        cap = 0.04
        for i in range(len(x)):
            lines.append(np.array([[x[i] - cap, lo[i]], [x[i] + cap, lo[i]]]))
            lines.append(np.array([[x[i] - cap, hi[i]], [x[i] + cap, hi[i]]]))
        out.append(Polylines(lines, colour, width, alpha, clip=clip))
        if layer.geom == "pointrange" and layer.y is not None:
            y = _px(rect, layer.x[mask], layer.y[mask])[1]
            out.append(Markers(x, y, np.full(len(x), 0.06), np.tile(np.asarray(colour), (len(x), 1)),
                               np.full(len(x), alpha), clip=clip))
        return out
    x, y = _px(rect, layer.x[mask], layer.y[mask])
    xend = _px(rect, layer.extra["xend"][mask], layer.extra["yend"][mask])[0]
    lines = [np.array([[x[i], y[i]], [xend[i], y[i]]]) for i in range(len(x))]
    out.append(Polylines(lines, colour, width, alpha, clip=clip))
    return out


def _emit_rule(layer, mask, rect, clip, built) -> Any:
    intercept = float(layer.extra.get("intercept", 0.0))
    orientation = layer.extra.get("orientation", "h")
    colour = _rgb(layer.colour[mask][0]) if np.any(mask) else (0.0, 0.0, 0.0)
    width = float(np.mean(layer.linewidth[mask])) * MM if np.any(mask) else 0.01
    x0, y0, x1, y1 = rect
    if orientation == "h":
        pos = float(built.y_scale.map(np.array([intercept]))[0])
        yy = y0 + (1.0 - pos) * (y1 - y0)
        line = np.array([[x0, yy], [x1, yy]])
    else:
        pos = float(built.x_scale.map(np.array([intercept]))[0])
        xx = x0 + pos * (x1 - x0)
        line = np.array([[xx, y0], [xx, y1]])
    return Polylines([line], colour, width, 1.0, clip=clip)


def _emit_box(layer, mask, rect, clip) -> list[Any]:
    out = []
    hw = float(layer.extra.get("half_width", 0.3))
    q1 = layer.extra.get("q1")
    q3 = layer.extra.get("q3")
    med = layer.extra.get("med")
    lo = layer.extra.get("lo")
    hi = layer.extra.get("hi")
    if q1 is None or q3 is None:
        return out
    q1, q3, med = q1[mask], q3[mask], med[mask]
    lo, hi = lo[mask], hi[mask]
    colour = _rgb(layer.colour[mask][0])
    width = float(np.mean(layer.linewidth[mask])) * MM

    if layer.extra.get("flipped"):
        y = np.asarray(layer.y)[mask]                      # category centre
        left = rect[0] + q1 * (rect[2] - rect[0])
        right = rect[0] + q3 * (rect[2] - rect[0])
        top = rect[1] + (1 - (y + hw)) * (rect[3] - rect[1])
        bottom = rect[1] + (1 - (y - hw)) * (rect[3] - rect[1])
        out.append(Rects(left, top, right, bottom, layer.fill[mask],
                         layer.alpha[mask], clip=clip))
        lines = []
        cy = (top + bottom) / 2
        for i in range(len(y)):
            med_x = rect[0] + med[i] * (rect[2] - rect[0])
            lo_x = rect[0] + lo[i] * (rect[2] - rect[0])
            hi_x = rect[0] + hi[i] * (rect[2] - rect[0])
            lines.append(np.array([[med_x, top[i]], [med_x, bottom[i]]]))
            lines.append(np.array([[lo_x, cy[i]], [right[i], cy[i]]]))
            lines.append(np.array([[left[i], cy[i]], [hi_x, cy[i]]]))
            lines.append(np.array([[lo_x, cy[i] - 0.03], [lo_x, cy[i] + 0.03]]))
            lines.append(np.array([[hi_x, cy[i] - 0.03], [hi_x, cy[i] + 0.03]]))
        out.append(Polylines(lines, colour, width, 1.0, clip=clip))
        return out

    x = np.asarray(layer.x)[mask]
    bx0 = rect[0] + (x - hw) * (rect[2] - rect[0])
    bx1 = rect[0] + (x + hw) * (rect[2] - rect[0])
    top = rect[1] + (1 - q3) * (rect[3] - rect[1])
    bottom = rect[1] + (1 - q1) * (rect[3] - rect[1])
    out.append(Rects(bx0, top, bx1, bottom, layer.fill[mask], layer.alpha[mask], clip=clip))

    lines = []
    cx = (bx0 + bx1) / 2
    for i in range(len(x)):
        med_y = rect[1] + (1 - med[i]) * (rect[3] - rect[1])
        lines.append(np.array([[bx0[i], med_y], [bx1[i], med_y]]))
        lo_y = rect[1] + (1 - lo[i]) * (rect[3] - rect[1])
        hi_y = rect[1] + (1 - hi[i]) * (rect[3] - rect[1])
        lines.append(np.array([[cx[i], lo_y], [cx[i], bottom[i]]]))
        lines.append(np.array([[cx[i], top[i]], [cx[i], hi_y]]))
        lines.append(np.array([[cx[i] - 0.03, lo_y], [cx[i] + 0.03, lo_y]]))
        lines.append(np.array([[cx[i] - 0.03, hi_y], [cx[i] + 0.03, hi_y]]))
    out.append(Polylines(lines, colour, width, 1.0, clip=clip))
    return out


def _emit_violin(layer, mask, rect, clip) -> list[Any]:
    out = []
    groups = np.asarray(layer.group)[mask]
    half = float(layer.extra.get("half_width", 0.2))
    density = np.asarray(layer.extra.get("density"))[mask]
    fills = np.asarray(layer.fill)[mask]
    alpha = float(np.mean(layer.alpha[mask]))
    flipped = bool(layer.extra.get("flipped"))

    if flipped:
        center = np.asarray(layer.y)[mask]
        values = np.asarray(layer.x)[mask]
    else:
        center = np.asarray(layer.extra.get("center"))[mask]
        values = np.asarray(layer.y)[mask]

    order = np.argsort(groups, kind="stable")
    groups_sorted = groups[order]
    boundaries = np.nonzero(np.diff(groups_sorted))[0] + 1
    for chunk in np.split(order, boundaries):
        if len(chunk) == 0:
            continue
        c = float(center[chunk][0])
        d = density[chunk]
        vv = values[chunk]
        if flipped:
            upper = c + d * half
            lower = c - d * half
            py_u = rect[1] + (1 - upper) * (rect[3] - rect[1])
            py_l = rect[1] + (1 - lower) * (rect[3] - rect[1])
            px = rect[0] + vv * (rect[2] - rect[0])
            poly = np.column_stack([
                np.concatenate([px, px[::-1]]),
                np.concatenate([py_u, py_l[::-1]]),
            ])
        else:
            upper = c + d * half
            lower = c - d * half
            px_u = rect[0] + upper * (rect[2] - rect[0])
            px_l = rect[0] + lower * (rect[2] - rect[0])
            py = rect[1] + (1 - vv) * (rect[3] - rect[1])
            poly = np.column_stack([
                np.concatenate([px_u, px_l[::-1]]),
                np.concatenate([py, py[::-1]]),
            ])
        out.append(Polygons([poly], _rgb(fills[chunk[0]]), alpha,
                            stroke=_rgb(layer.colour[mask][0]), linewidth=0.4 * MM, clip=clip))
    return out


# ---------------------------------------------------------------------------
# axes, legend
# ---------------------------------------------------------------------------


def _emit_axes(scene, built, layout, theme, x_positions, y_positions) -> None:
    axis_colour = _rgb(theme["axis_line"])
    text_colour = _rgb(theme["axis_text"])
    tick_size = theme["axis_text_size"]
    tick_len = 0.045
    tick_w = theme["axis_line_width"] / 72.0

    # x labels may need rotation
    label_w = max([text_width(str(l), tick_size) for l in built.x_labels] + [0.0])
    cell_w = 1.0
    if layout.panels:
        first = next(iter(layout.panels.values()))
        cell_w = (first[2] - first[0]) / max(int(built.ncol), 1)
    rotate = label_w > cell_w * 0.9

    for info in built.panels:
        rect = layout.panels.get(info.id)
        if rect is None:
            continue
        x0, y0, x1, y1 = rect
        bottom_row = info.row == built.nrow - 1
        left_col = info.col == 0

        if bottom_row:
            scene.add(Rect(x0, y1, x1, y1, fill=axis_colour, linewidth=tick_w))
            for pos, label in zip(x_positions, built.x_labels):
                if not (0.0 <= pos <= 1.0):
                    continue
                xx = x0 + float(pos) * (x1 - x0)
                scene.add(Rect(xx, y1, xx, y1 + tick_len, fill=axis_colour, linewidth=tick_w))
                if rotate:
                    scene.add(Texts(np.array([xx]), np.array([y1 + tick_len + 0.03]), [str(label)],
                                    tick_size, text_colour, hjust=1.0, vjust=1.0, angle=-45))
                else:
                    scene.add(Texts(np.array([xx]), np.array([y1 + tick_len + 0.03]), [str(label)],
                                    tick_size, text_colour, hjust=0.5, vjust=1.0))

        if left_col:
            scene.add(Rect(x0, y0, x0, y1, fill=axis_colour, linewidth=tick_w))
            for pos, label in zip(y_positions, built.y_labels):
                if not (0.0 <= pos <= 1.0):
                    continue
                yy = y0 + (1.0 - float(pos)) * (y1 - y0)
                scene.add(Rect(x0 - tick_len, yy, x0, yy, fill=axis_colour, linewidth=tick_w))
                scene.add(Texts(np.array([x0 - tick_len - 0.03]), np.array([yy]), [str(label)],
                                tick_size, text_colour, hjust=1.0, vjust=0.5))

    # axis titles
    labels = built.labels or {}
    if labels.get("x") and layout.panels:
        first = layout.panels[built.panels[0].id]
        last = layout.panels[built.panels[-1].id]
        cx = (first[0] + last[2]) / 2.0
        cy = layout.height - 0.03
        scene.add(Texts(np.array([cx]), np.array([cy]), [labels["x"]],
                        theme["axis_title_size"], _rgb(theme["axis_title"]),
                        hjust=0.5, vjust=0.0))
    if labels.get("y") and layout.panels:
        first = layout.panels[built.panels[0].id]
        cy = (first[1] + layout.panels[built.panels[-1].id][3]) / 2.0
        scene.add(Texts(np.array([0.10]), np.array([cy]), [labels["y"]],
                        theme["axis_title_size"], _rgb(theme["axis_title"]),
                        hjust=0.5, vjust=0.5, angle=90))


def _emit_legend(scene, built, layout, theme) -> None:
    lx0, ly0, lx1, ly1 = layout.legend
    y = ly0
    key = theme["legend_key_size"]
    for group in built.legends:
        scene.add(Texts(np.array([lx0]), np.array([y]), [group.title],
                        theme["legend_title_size"], _rgb(theme["legend_title"]),
                        hjust=0.0, vjust=1.0, bold=True))
        y += theme["legend_title_size"] / 72.0 * 1.6
        for item in group.items:
            if item.size is not None:
                cx = lx0 + key / 2.0
                cy = y + 0.01 + key / 2.0
                # Convert mm marker diameter to inches-ish scene units.
                d = float(item.size) / 72.0
                scene.add(Markers(np.array([cx]), np.array([cy]), np.array([d]),
                                 np.array([item.colour if item.colour is not None else (0.35, 0.35, 0.35)]),
                                 np.array([1.0]), shape="circle", clip=None))
            else:
                scene.add(Rect(lx0, y + 0.01, lx0 + key, y + 0.01 + key,
                               fill=item.colour if item.colour is not None else (0.5, 0.5, 0.5)))
            scene.add(Texts(np.array([lx0 + key + 0.06]), np.array([y + key / 2.0 + 0.01]),
                            [item.label], theme["legend_text_size"],
                            _rgb(theme["legend_text"]), hjust=0.0, vjust=0.5))
            y += key + 0.07
        y += 0.10
