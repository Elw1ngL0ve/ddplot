"""DDPlot's own rasteriser.

Design goals:

* pure numpy, no C extensions, no matplotlib;
* analytic horizontal coverage + vertical supersampling (``SY``) for smooth edges;
* tile-free but bbox-limited, so a small shape costs only its own area;
* marker stamping via ``np.bincount`` so a million points is a handful of
  vectorised passes rather than a million Python calls.
"""

from __future__ import annotations

from typing import Any, Iterable

import numpy as np

__all__ = ["Canvas"]

SY = 4


def _circle_poly(center: np.ndarray, r: float, n: int = 10) -> np.ndarray:
    angles = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
    return np.column_stack([center[0] + r * np.cos(angles), center[1] + r * np.sin(angles)])


def _signed_area(poly: np.ndarray) -> float:
    x = poly[:, 0]
    y = poly[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _orient(poly: np.ndarray) -> np.ndarray:
    """Force a contour to a consistent winding direction.

    Stroke geometry is built from many overlapping quads/circles; if their
    windings disagree the nonzero fill rule subtracts overlaps and the stroke
    develops holes.  Keeping every contour positive makes overlaps add.
    """
    return poly if _signed_area(poly) >= 0.0 else poly[::-1]


def _kernel(radius: float, shape: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Coverage kernel for one marker shape."""
    k = int(np.ceil(radius)) + 1
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1].astype(np.float64)
    if shape in ("square", "s"):
        cov = np.clip(radius + 0.5 - np.maximum(np.abs(xx), np.abs(yy)), 0.0, 1.0)
    elif shape in ("diamond", "d"):
        cov = np.clip(radius + 0.5 - (np.abs(xx) + np.abs(yy)) * 0.70710678, 0.0, 1.0)
    elif shape in ("triangle", "t"):
        s = 4
        sub = (np.arange(s) + 0.5) / s - 0.5
        acc = np.zeros_like(xx)
        h = radius * 1.0
        for dy in sub:
            for dx in sub:
                px = xx + dx
                py = yy + dy
                # upright triangle, centroid at origin
                inside = (
                    (py <= h * 0.5)
                    & (py >= -h)
                    & (np.abs(px) <= (h + py) / 1.5)
                )
                acc += inside
        cov = acc / (s * s)
    elif shape in ("cross", "+", "x"):
        arm = max(radius * 0.42, 0.6)
        cov = np.maximum(
            np.clip(radius + 0.5 - np.abs(xx), 0, 1) * (np.abs(yy) <= arm),
            np.clip(radius + 0.5 - np.abs(yy), 0, 1) * (np.abs(xx) <= arm),
        )
    else:
        cov = np.clip(radius + 0.5 - np.hypot(xx, yy), 0.0, 1.0)
    nonzero = cov > 0
    if nonzero.any():
        rows = np.nonzero(nonzero.any(axis=1))[0]
        cols = np.nonzero(nonzero.any(axis=0))[0]
        cov = cov[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        yy = yy[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        xx = xx[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    return cov, yy, xx


class Canvas:
    def __init__(self, width: int, height: int, background: Iterable[float] = (1, 1, 1)) -> None:
        self.w = max(int(width), 1)
        self.h = max(int(height), 1)
        self.rgb = np.empty((self.h, self.w, 3), dtype=np.float32)
        self.rgb[:] = np.asarray(tuple(background)[:3], dtype=np.float32)

    # ------------------------------------------------------------------
    # path filling
    # ------------------------------------------------------------------
    def _coverage(self, contours: list[np.ndarray], clip=None):
        cs = [np.asarray(c, dtype=float) for c in contours if len(c) >= 3]
        if not cs:
            return None
        pts = np.concatenate(cs, axis=0)
        xmin = float(np.nanmin(pts[:, 0]))
        xmax = float(np.nanmax(pts[:, 0]))
        ymin = float(np.nanmin(pts[:, 1]))
        ymax = float(np.nanmax(pts[:, 1]))
        if not np.isfinite([xmin, xmax, ymin, ymax]).all():
            return None
        if clip is not None:
            xmin = max(xmin, clip[0])
            ymin = max(ymin, clip[1])
            xmax = min(xmax, clip[2])
            ymax = min(ymax, clip[3])
        ix0 = max(int(np.floor(xmin)) - 1, 0)
        ix1 = min(int(np.ceil(xmax)) + 2, self.w)
        iy0 = max(int(np.floor(ymin)) - 1, 0)
        iy1 = min(int(np.ceil(ymax)) + 2, self.h)
        if ix1 <= ix0 or iy1 <= iy0:
            return None

        xs, ys, xs2, ys2 = [], [], [], []
        for c in cs:
            x = c[:, 0]
            y = c[:, 1]
            x2 = np.roll(x, -1)
            y2 = np.roll(y, -1)
            keep = y2 != y
            if not keep.any():
                continue
            xs.append(x[keep])
            ys.append(y[keep])
            xs2.append(x2[keep])
            ys2.append(y2[keep])
        if not xs:
            return None

        x = np.concatenate(xs)
        y = np.concatenate(ys)
        x2 = np.concatenate(xs2)
        y2 = np.concatenate(ys2)
        dy = y2 - y
        sign = np.where(dy > 0, 1.0, -1.0)

        bw = ix1 - ix0
        bh = iy1 - iy0
        hsub = bh * SY

        ylo = np.minimum(y, y2)
        yhi = np.maximum(y, y2)
        r0 = np.ceil((ylo - iy0) * SY - 0.5).astype(np.int64)
        r1 = np.floor((yhi - iy0) * SY - 0.5).astype(np.int64)
        r0 = np.maximum(r0, 0)
        r1 = np.minimum(r1, hsub - 1)
        counts = r1 - r0 + 1
        ok = counts > 0
        if not ok.any():
            return None

        idx = np.nonzero(ok)[0]
        cnt = counts[idx]
        total = int(cnt.sum())
        if total == 0:
            return None

        rep = np.repeat(idx, cnt)
        starts = np.repeat(r0[idx], cnt)
        cum = np.cumsum(cnt)
        offs = np.arange(total) - np.repeat(cum - cnt, cnt)
        rows = starts + offs

        yc = (rows + 0.5) / SY + iy0
        t = (yc - y[rep]) / dy[rep]
        xc = x[rep] + t * (x2[rep] - x[rep])
        s = sign[rep]

        xr = xc - ix0
        c0 = np.floor(xr).astype(np.int64)
        frac = xr - c0
        c0 = np.clip(c0, 0, bw)
        c1 = np.clip(c0 + 1, 0, bw + 1)

        stride = bw + 2
        flat0 = rows * stride + c0
        flat1 = rows * stride + c1
        size = stride * hsub
        delta = np.bincount(flat0, weights=s * (1.0 - frac), minlength=size).reshape(hsub, stride)
        delta += np.bincount(flat1, weights=s * frac, minlength=size).reshape(hsub, stride)

        winding = np.cumsum(delta, axis=1)[:, :bw]
        cov_sub = np.clip(np.abs(winding), 0.0, 1.0)
        cov = cov_sub.reshape(bh, SY, bw).mean(axis=1).astype(np.float32)
        return cov, ix0, iy0, ix1, iy1

    # ------------------------------------------------------------------
    # axis-aligned rectangles (the overwhelmingly common case)
    # ------------------------------------------------------------------
    def _rect_coverage(self, xa: float, ya: float, xb: float, yb: float, clip=None):
        """Exact analytic coverage for an axis-aligned rectangle."""
        if xa > xb:
            xa, xb = xb, xa
        if ya > yb:
            ya, yb = yb, ya
        if clip is not None:
            xa = max(xa, clip[0])
            ya = max(ya, clip[1])
            xb = min(xb, clip[2])
            yb = min(yb, clip[3])
        if xb <= xa or yb <= ya:
            return None
        ix0 = max(int(xa), 0)
        iy0 = max(int(ya), 0)
        ix1 = min(int(np.ceil(xb)), self.w)
        iy1 = min(int(np.ceil(yb)), self.h)
        if ix1 <= ix0 or iy1 <= iy0:
            return None
        xs = np.arange(ix0, ix1, dtype=np.float32)
        ys = np.arange(iy0, iy1, dtype=np.float32)
        covx = np.clip(np.minimum(xb, xs + 1.0) - np.maximum(xa, xs), 0.0, 1.0)
        covy = np.clip(np.minimum(yb, ys + 1.0) - np.maximum(ya, ys), 0.0, 1.0)
        cov = covy[:, None] * covx[None, :]
        return cov, ix0, iy0, ix1, iy1

    def fill_rect(self, x0: float, y0: float, x1: float, y1: float, rgb,
                  alpha: float = 1.0, clip=None) -> None:
        if alpha <= 0:
            return
        xa, ya, xb, yb = float(x0), float(y0), float(x1), float(y1)
        if xa > xb:
            xa, xb = xb, xa
        if ya > yb:
            ya, yb = yb, ya
        if clip is not None:
            xa = max(xa, clip[0])
            ya = max(ya, clip[1])
            xb = min(xb, clip[2])
            yb = min(yb, clip[3])
        if xb <= xa or yb <= ya:
            return
        ix0 = max(int(xa), 0)
        iy0 = max(int(ya), 0)
        ix1 = min(int(np.ceil(xb)), self.w)
        iy1 = min(int(np.ceil(yb)), self.h)
        if ix1 <= ix0 or iy1 <= iy0:
            return
        colour = np.asarray(tuple(rgb)[:3], dtype=np.float32)

        if alpha >= 1.0 - 1e-9:
            # Opaque fills: write the fully covered interior in one shot and
            # only blend the one-pixel antialiased border.
            fx0 = max(int(np.ceil(xa)), ix0)
            fx1 = min(int(np.floor(xb)), ix1)
            fy0 = max(int(np.ceil(ya)), iy0)
            fy1 = min(int(np.floor(yb)), iy1)
            if fx1 > fx0 and fy1 > fy0:
                self.rgb[fy0:fy1, fx0:fx1] = colour
            my0, my1 = max(fy0, iy0), max(fy1, iy0)
            strips = []
            if fy0 > iy0:
                strips.append((slice(iy0, fy0), slice(ix0, ix1)))
            if fy1 < iy1:
                strips.append((slice(fy1, iy1), slice(ix0, ix1)))
            if fx0 > ix0:
                strips.append((slice(my0, my1), slice(ix0, fx0)))
            if fx1 < ix1:
                strips.append((slice(my0, my1), slice(fx1, ix1)))
            for ys, xs in strips:
                if ys.start >= ys.stop or xs.start >= xs.stop:
                    continue
                xs_pix = np.arange(xs.start, xs.stop, dtype=np.float32)
                ys_pix = np.arange(ys.start, ys.stop, dtype=np.float32)
                sub = np.clip(np.minimum(yb, ys_pix + 1.0) - np.maximum(ya, ys_pix), 0, 1)[:, None]
                sub = sub * np.clip(np.minimum(xb, xs_pix + 1.0) - np.maximum(xa, xs_pix), 0, 1)[None, :]
                region = self.rgb[ys, xs]
                region *= (1.0 - sub)[..., None]
                region += colour * sub[..., None]
            return

        xs = np.arange(ix0, ix1, dtype=np.float32)
        ys = np.arange(iy0, iy1, dtype=np.float32)
        covx = np.clip(np.minimum(xb, xs + 1.0) - np.maximum(xa, xs), 0.0, 1.0)
        covy = np.clip(np.minimum(yb, ys + 1.0) - np.maximum(ya, ys), 0.0, 1.0)
        a = (covy[:, None] * covx[None, :]) * float(alpha)
        region = self.rgb[iy0:iy1, ix0:ix1]
        region *= (1.0 - a)[..., None]
        region += colour * a[..., None]

    def fill_path(self, contours: list[np.ndarray], rgb, alpha: float = 1.0, clip=None) -> None:
        if alpha <= 0:
            return
        result = self._coverage(contours, clip)
        if result is None:
            return
        cov, x0, y0, x1, y1 = result
        a = cov * float(alpha)
        region = self.rgb[y0:y1, x0:x1]
        region *= (1.0 - a)[..., None]
        region += np.asarray(tuple(rgb)[:3], dtype=np.float32) * a[..., None]

    # ------------------------------------------------------------------
    # markers
    # ------------------------------------------------------------------
    def draw_markers(self, xs, ys, diam, colours, alphas, shape: Any = "circle", clip=None) -> None:
        n = len(xs)
        if n == 0:
            return
        xs = np.asarray(xs, dtype=float)
        ys = np.asarray(ys, dtype=float)
        diam = np.asarray(diam, dtype=float)
        colours = np.asarray(colours, dtype=float)
        alphas = np.asarray(alphas, dtype=float)
        if colours.ndim == 1:
            colours = np.tile(colours, (n, 1))
        radii = np.maximum(diam / 2.0, 0.35)
        radii = np.round(radii * 2.0) / 2.0

        shape_arr = None
        if isinstance(shape, np.ndarray):
            shape_arr = np.asarray(shape).astype(str)
            if len(shape_arr) != n:
                shape_arr = None

        # Group colours with an integer key rather than np.unique(axis=0),
        # which sorts every row (O(n log n) on three float columns) — this is
        # the hot path for every scatter plot.
        if np.array_equal(colours, colours[0]):
            unique_cols = colours[:1]
            inverse = np.zeros(n, dtype=np.int64)
        else:
            q = np.rint(colours * 4096.0).astype(np.int64)
            q -= q.min(axis=0)
            key = (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
            _unique_key, first, inverse = np.unique(
                key, return_index=True, return_inverse=True
            )
            inverse = np.asarray(inverse, dtype=np.int64)
            unique_cols = colours[first]

        if len(unique_cols) <= 64:
            # Discrete colours (the common case): one coverage pass per colour
            # instead of three full-canvas bincounts per chunk.
            radii_values = np.unique(radii)
            for gi, colour in enumerate(unique_cols):
                colour_mask = inverse == gi
                if not colour_mask.any():
                    continue
                acc = np.zeros(self.h * self.w, dtype=np.float32)
                self._stamp(acc, xs, ys, radii, alphas, shape_arr, shape, colour_mask,
                            clip, radii_values=radii_values)
                if not acc.any():
                    continue
                self._blend_alpha(acc, np.asarray(colour, dtype=np.float32))
            return

        # Many distinct colours: accumulate a weighted average per pixel.
        acc_a = np.zeros(self.h * self.w, dtype=np.float64)
        acc_c = np.zeros(self.h * self.w * 3, dtype=np.float64)
        self._stamp(acc_a, xs, ys, radii, alphas, shape_arr, shape, None, clip,
                    acc_c=acc_c, colours=colours)
        if not acc_a.any():
            return
        nz = np.flatnonzero(acc_a)
        y0, y1 = int(nz[0] // self.w), int(nz[-1] // self.w) + 1
        x0, x1 = int((nz % self.w).min()), int((nz % self.w).max()) + 1
        A = np.clip(acc_a.reshape(self.h, self.w)[y0:y1, x0:x1], 0.0, 1.0)
        C = acc_c.reshape(self.h, self.w, 3)[y0:y1, x0:x1]
        denom = acc_a.reshape(self.h, self.w, 1)[y0:y1, x0:x1]
        np.divide(C, denom, out=C, where=denom > 0)
        region = self.rgb[y0:y1, x0:x1]
        region *= (1.0 - A)[..., None]
        region += C.astype(np.float32)

    def _blend_alpha(self, acc: np.ndarray, colour: np.ndarray) -> None:
        nz = np.flatnonzero(acc)
        if nz.size == 0:
            return
        y0, y1 = int(nz[0] // self.w), int(nz[-1] // self.w) + 1
        x0, x1 = int((nz % self.w).min()), int((nz % self.w).max()) + 1
        A = np.clip(acc.reshape(self.h, self.w)[y0:y1, x0:x1], 0.0, 1.0)
        region = self.rgb[y0:y1, x0:x1]
        region *= (1.0 - A)[..., None]
        region += colour[None, None, :] * A[..., None]

    def _stamp(self, acc, xs, ys, radii, alphas, shape_arr, shape, colour_mask,
               clip, acc_c=None, colours=None, radii_values=None) -> None:
        keys: list[tuple[float, str]] = []
        base_mask = np.ones(len(radii), dtype=bool) if colour_mask is None else colour_mask
        if radii_values is None:
            radii_values = np.unique(radii[base_mask])
        for r in radii_values:
            if shape_arr is None:
                keys.append((float(r), str(shape)))
            else:
                for shp in np.unique(shape_arr[base_mask & (radii == r)]):
                    keys.append((float(r), str(shp)))

        chunk = 50000
        for radius, shp in keys:
            sel = base_mask & (radii == radius)
            if shape_arr is not None:
                sel = sel & (shape_arr == shp)
            if not sel.any():
                continue
            cov, yy, xx = _kernel(radius, shp)
            flat_k = cov.ravel()
            oy = yy.ravel().astype(np.int64)
            ox = xx.ravel().astype(np.int64)
            cx = np.round(xs[sel]).astype(np.int64)
            cy = np.round(ys[sel]).astype(np.int64)
            al_sel = alphas[sel]
            cols_sel = colours[sel] if colours is not None else None
            size = self.h * self.w
            for start in range(0, len(cx), chunk):
                px = cx[start:start + chunk]
                py = cy[start:start + chunk]
                X = px[:, None] + ox[None, :]
                Y = py[:, None] + oy[None, :]
                valid = (X >= 0) & (X < self.w) & (Y >= 0) & (Y < self.h)
                if clip is not None:
                    valid &= (X >= clip[0]) & (X < clip[2]) & (Y >= clip[1]) & (Y < clip[3])
                w = flat_k[None, :] * al_sel[start:start + chunk, None]
                w = w * valid
                if not w.any():
                    continue
                flat = Y * self.w + X
                f = flat[valid]
                wv = w[valid]
                # bin only the span actually covered, then add in place —
                # avoids a full-canvas temporary per chunk
                lo = int(f.min())
                hi = int(f.max()) + 1
                acc[lo:hi] += np.bincount(f - lo, weights=wv, minlength=hi - lo)
                if acc_c is not None and cols_sel is not None:
                    for channel in range(3):
                        weights = wv * cols_sel[start:start + chunk, channel].repeat(
                            valid.sum(axis=1)
                        )
                        lo_c = int(f.min())
                        hi_c = int(f.max()) + 1
                        acc_c[lo_c:hi_c:3] += np.bincount(
                            f - lo_c, weights=weights, minlength=hi_c - lo_c
                        )

    # ------------------------------------------------------------------
    # strokes
    # ------------------------------------------------------------------
    def draw_polylines(self, lines: list[np.ndarray], rgb, width: float, alpha: float = 1.0, clip=None) -> None:
        r = max(float(width) / 2.0, 0.35)
        contours: list[np.ndarray] = []
        for pts in lines:
            pts = np.asarray(pts, dtype=float)
            if len(pts) < 2:
                if len(pts) == 1:
                    contours.append(_circle_poly(pts[0], r))
                continue
            for i in range(len(pts) - 1):
                p = pts[i]
                q = pts[i + 1]
                d = q - p
                length = float(np.hypot(d[0], d[1]))
                if length < 1e-9:
                    continue
                nrm = np.array([-d[1], d[0]]) / length * r
                contours.append(_orient(np.array([p + nrm, q + nrm, q - nrm, p - nrm])))
            for p in pts:
                contours.append(_orient(_circle_poly(p, r)))
        if contours:
            self.fill_path(contours, rgb, alpha, clip)

    def draw_rects(self, x0, y0, x1, y1, fills, alphas, stroke=None, linewidth=0.0, clip=None) -> None:
        x0 = np.asarray(x0, dtype=float)
        y0 = np.asarray(y0, dtype=float)
        x1 = np.asarray(x1, dtype=float)
        y1 = np.asarray(y1, dtype=float)
        fills = np.asarray(fills, dtype=float)
        alphas = np.asarray(alphas, dtype=float)
        n = len(x0)
        if n == 0:
            return
        if fills.ndim == 1:
            fills = np.tile(fills, (n, 1))
        if alphas.ndim == 0:
            alphas = np.full(n, float(alphas))

        if n <= 5000:
            # Accumulate premultiplied coverage for every rectangle at once.
            # This is exact for non-overlapping shapes (bars, tiles, heatmaps)
            # and keeps shared edges seamless even across colours.
            xa_all = np.minimum(x0, x1)
            xb_all = np.maximum(x0, x1)
            ya_all = np.minimum(y0, y1)
            yb_all = np.maximum(y0, y1)
            gx0 = max(int(np.floor(xa_all.min())) - 1, 0)
            gx1 = min(int(np.ceil(xb_all.max())) + 1, self.w)
            gy0 = max(int(np.floor(ya_all.min())) - 1, 0)
            gy1 = min(int(np.ceil(yb_all.max())) + 1, self.h)
            if gx1 <= gx0 or gy1 <= gy0:
                return
            hh, ww = gy1 - gy0, gx1 - gx0
            acc_a = np.zeros((hh, ww), dtype=np.float32)
            acc_c = np.zeros((hh, ww, 3), dtype=np.float32)
            for i in range(n):
                res = self._rect_coverage(float(x0[i]), float(y0[i]),
                                          float(x1[i]), float(y1[i]), clip)
                if res is None:
                    continue
                cov, ix0, iy0, ix1, iy1 = res
                a = cov * alphas[i]
                sl = (slice(iy0 - gy0, iy1 - gy0), slice(ix0 - gx0, ix1 - gx0))
                acc_a[sl] += a
                acc_c[sl] += a[..., None] * np.asarray(fills[i], dtype=np.float32)
            A = np.clip(acc_a, 0.0, 1.0)
            if acc_a.max() > 1.0:
                acc_c /= np.maximum(acc_a, 1.0)[..., None]
            region = self.rgb[gy0:gy1, gx0:gx1]
            region *= (1.0 - A)[..., None]
            region += acc_c
            return

        # Very many rectangles: rasterise one colour group at a time through
        # the winding union (fast, and sub-pixel inflation avoids seams).
        unique = np.unique(fills, axis=0)
        for colour in unique:
            mask = np.all(fills == colour, axis=1)
            if not mask.any():
                continue
            idx = np.nonzero(mask)[0]
            contours = []
            for i in idx:
                xa, xb = float(x0[i]), float(x1[i])
                ya, yb = float(y0[i]), float(y1[i])
                contours.append(np.array([[xa - 0.35, ya - 0.35], [xb + 0.35, ya - 0.35],
                                          [xb + 0.35, yb + 0.35], [xa - 0.35, yb + 0.35]]))
            a = float(np.mean(alphas[mask]))
            self.fill_path(contours, colour, a, clip)

    # ------------------------------------------------------------------
    def to_uint8(self) -> np.ndarray:
        return (np.clip(self.rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
