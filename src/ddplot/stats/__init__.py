"""Statistics: transforms that run between aesthetics and geometry."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..core.data import factorize

__all__ = ["STATS", "stat_identity", "stat_count", "stat_bin", "stat_smooth", "stat_density", "stat_box", "stat_violin"]


def _groups(d: dict[str, np.ndarray], n: int) -> np.ndarray:
    group = d.get("group")
    if group is None:
        return np.zeros(n, dtype=np.int64)
    return np.asarray(group, dtype=np.int64)


def _first_indices(inv: np.ndarray, counts: np.ndarray) -> np.ndarray:
    order = np.argsort(inv, kind="stable")
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    return order[starts]


def _take(d: dict[str, np.ndarray], key: str, idx: np.ndarray, default: Any = None):
    value = d.get(key)
    if value is None:
        return default
    return np.asarray(value)[idx]


def stat_identity(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    return d


def stat_count(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Count rows per x (and per group) — the default for ``geom_bar``."""
    x = np.asarray(d.get("x"))
    n = len(x)
    if n == 0:
        return d
    group = _groups(d, n)
    panel = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    codes, uniques = factorize(x)
    gmax = int(group.max()) + 1 if n else 1
    pmax = int(panel.max()) + 1 if n else 1
    key = (codes.astype(np.int64) * gmax + group) * pmax + panel
    uniq, inv, counts = np.unique(key, return_inverse=True, return_counts=True)
    x_codes = uniq // (gmax * pmax)
    g_out = (uniq // pmax) % gmax
    panel_out = (uniq % pmax).astype(np.int64)
    first = _first_indices(inv, counts)

    out: dict[str, np.ndarray] = {}
    if np.asarray(x).dtype.kind in "iuf":
        out["x"] = np.asarray([uniques[c] for c in x_codes], dtype=np.asarray(x).dtype)
    else:
        out["x"] = np.asarray([uniques[c] for c in x_codes], dtype=object)
    out["y"] = counts.astype(float)
    out["count"] = counts.astype(float)
    out["group"] = g_out
    out["PANEL"] = panel_out.astype(np.int64)
    for key_name in ("colour", "fill", "shape", "linetype", "alpha", "size", "text"):
        value = _take(d, key_name, first)
        if value is not None:
            out[key_name] = value
    out["_stat_count"] = np.ones(len(uniq))
    return out


def stat_bin(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Histogram: bin a numeric x and count."""
    x = np.asarray(d.get("x"), dtype=float)
    n = len(x)
    if n == 0:
        return d
    bins = int(params.get("bins", 30))
    bins = max(1, min(bins, 1000))
    group = _groups(d, n)
    panel = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    finite = np.isfinite(x)
    if not finite.any():
        return d
    lo, hi = float(np.nanmin(x[finite])), float(np.nanmax(x[finite]))
    if lo == hi:
        lo -= 0.5
        hi += 0.5
    edges = np.linspace(lo, hi, bins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])

    out_x: list[np.ndarray] = []
    out_y: list[np.ndarray] = []
    out_g: list[np.ndarray] = []
    out_w: list[np.ndarray] = []
    out_idx: list[np.ndarray] = []
    out_panel: list[np.ndarray] = []
    composite = group * (int(panel.max()) + 1 if n else 1) + panel
    for c in np.unique(composite):
        mask = (composite == c) & finite
        if not mask.any():
            continue
        counts, _ = np.histogram(x[mask], bins=edges)
        out_x.append(centers)
        out_y.append(counts.astype(float))
        out_g.append(np.full(bins, group[mask][0], dtype=np.int64))
        out_w.append(np.full(bins, edges[1] - edges[0]))
        out_idx.append(np.nonzero(mask)[0][:1].repeat(bins))
        out_panel.append(np.full(bins, panel[mask][0], dtype=np.int64))

    if not out_x:
        return d
    result: dict[str, np.ndarray] = {
        "x": np.concatenate(out_x),
        "y": np.concatenate(out_y),
        "group": np.concatenate(out_g),
        "width": np.concatenate(out_w),
        "PANEL": np.concatenate(out_panel),
    }
    idx_all = np.concatenate(out_idx)
    result["count"] = result["y"].copy()
    for key_name in ("colour", "fill"):
        value = _take(d, key_name, idx_all)
        if value is not None:
            result[key_name] = value
    return result


def stat_smooth(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Linear (or polynomial) fit per group, evaluated on a grid."""
    x = np.asarray(d.get("x"), dtype=float)
    y = np.asarray(d.get("y"), dtype=float)
    n = len(x)
    if n == 0:
        return d
    group = _groups(d, n)
    panel = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    method = params.get("method", "lm")
    degree = int(params.get("degree", 1 if method in ("lm", "linear") else 2))
    points = int(params.get("n", 80))

    out_x, out_y, out_g, out_panel = [], [], [], []
    out_se: list[np.ndarray] = []
    composite = group * (int(panel.max()) + 1 if n else 1) + panel
    for c in np.unique(composite):
        mask = (composite == c) & np.isfinite(x) & np.isfinite(y)
        if mask.sum() < 2:
            continue
        gx, gy = x[mask], y[mask]
        grid = np.linspace(gx.min(), gx.max(), points)
        deg = min(degree, len(np.unique(gx)) - 1)
        if deg < 1:
            continue
        try:
            coeffs = np.polyfit(gx, gy, deg)
            fitted = np.polyval(coeffs, grid)
        except (np.linalg.LinAlgError, ValueError):
            continue

        design = np.vander(gx, deg + 1)
        grid_design = np.vander(grid, deg + 1)
        resid = gy - design @ coeffs
        dof = max(len(gx) - (deg + 1), 1)
        sigma2 = float(resid @ resid) / dof
        try:
            xtx_inv = np.linalg.pinv(design.T @ design)
            se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", grid_design, xtx_inv, grid_design) * sigma2, 0.0))
        except np.linalg.LinAlgError:
            se = np.zeros_like(grid)
        if not np.all(np.isfinite(se)):
            se = np.zeros_like(grid)

        out_x.append(grid)
        out_y.append(fitted)
        out_se.append(se)
        out_g.append(np.full(points, group[mask][0], dtype=np.int64))
        out_panel.append(np.full(points, panel[mask][0], dtype=np.int64))
    if not out_x:
        return d
    result = {
        "x": np.concatenate(out_x),
        "y": np.concatenate(out_y),
        "ymin": np.concatenate([f - 1.96 * s for f, s in zip(out_y, out_se)]),
        "ymax": np.concatenate([f + 1.96 * s for f, s in zip(out_y, out_se)]),
        "group": np.concatenate(out_g),
        "PANEL": np.concatenate(out_panel),
    }
    return result


def _kde(values: np.ndarray, grid: np.ndarray, bw: float | None = None) -> np.ndarray:
    values = values[np.isfinite(values)]
    n = len(values)
    if n == 0:
        return np.zeros_like(grid)
    if n > 5000:
        values = values[:: max(1, n // 5000)]
        n = len(values)
    std = float(values.std(ddof=1)) if n > 1 else 0.0
    if std <= 0:
        std = 1e-9
    if bw is None:
        bw = 1.06 * std * n ** (-0.2)
    bw = max(bw, 1e-9)
    out = np.zeros_like(grid)
    chunk = 1000
    for start in range(0, n, chunk):
        block = values[start:start + chunk]
        z = (grid[:, None] - block[None, :]) / bw
        out += np.exp(-0.5 * z * z).sum(axis=1)
    return out / (n * bw * np.sqrt(2 * np.pi))


def stat_density(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Kernel density estimate per group."""
    x = np.asarray(d.get("x"), dtype=float)
    n = len(x)
    if n == 0:
        return d
    group = _groups(d, n)
    panel = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    points = int(params.get("n", 200))
    finite = np.isfinite(x)
    if not finite.any():
        return d
    lo, hi = float(np.nanmin(x[finite])), float(np.nanmax(x[finite]))
    if lo == hi:
        lo -= 0.5
        hi += 0.5
    pad = (hi - lo) * 0.1
    grid = np.linspace(lo - pad, hi + pad, points)
    out_x, out_y, out_g, out_panel = [], [], [], []
    # composite keys so panels don't merge
    composite = group * (int(panel.max()) + 1 if n else 1) + panel
    for c in np.unique(composite):
        mask = (composite == c) & finite
        if mask.sum() < 2:
            continue
        dens = _kde(x[mask], grid, params.get("bw"))
        out_x.append(grid)
        out_y.append(dens)
        out_g.append(np.full(points, group[mask][0], dtype=np.int64))
        out_panel.append(np.full(points, panel[mask][0], dtype=np.int64))
    if not out_x:
        return d
    return {
        "x": np.concatenate(out_x),
        "y": np.concatenate(out_y),
        "group": np.concatenate(out_g),
        "PANEL": np.concatenate(out_panel),
    }


def stat_box(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Five-number summary per (x, group)."""
    x = np.asarray(d.get("x"))
    y = np.asarray(d.get("y"), dtype=float)
    n = len(x)
    if n == 0:
        return d
    group = _groups(d, n)
    panel = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    x_codes, _ = factorize(x)
    gmax = int(group.max()) + 1 if n else 1
    pmax = int(panel.max()) + 1 if n else 1
    key = (x_codes.astype(np.int64) * gmax + group) * pmax + panel
    out: dict[str, list] = {k: [] for k in ("x", "group", "q1", "med", "q3", "lo", "hi", "n", "colour", "fill", "PANEL")}
    for k in np.unique(key):
        mask = (key == k) & np.isfinite(y)
        if not mask.any():
            continue
        vals = y[mask]
        idx = np.nonzero(mask)[0]
        q1, med, q3 = np.percentile(vals, [25, 50, 75])
        iqr = q3 - q1
        lo_cut, hi_cut = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        inside = vals[(vals >= lo_cut) & (vals <= hi_cut)]
        out["x"].append(x[idx[0]])
        out["group"].append(group[idx[0]])
        out["q1"].append(q1)
        out["med"].append(med)
        out["q3"].append(q3)
        out["lo"].append(inside.min() if inside.size else q1)
        out["hi"].append(inside.max() if inside.size else q3)
        out["n"].append(len(vals))
        for key_name in ("colour", "fill"):
            value = d.get(key_name)
            out[key_name].append(np.asarray(value)[idx[0]] if value is not None else None)
        out["PANEL"].append(panel[idx[0]])
    result: dict[str, np.ndarray] = {}
    for key_name, values in out.items():
        if key_name in ("colour", "fill") and all(v is None for v in values):
            continue
        result[key_name] = np.asarray(values)
    result["y"] = np.asarray(out["med"], dtype=float)
    return result


def stat_violin(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Density profile per (x, group), long format, ready for a polygon."""
    x = np.asarray(d.get("x"))
    y = np.asarray(d.get("y"), dtype=float)
    n = len(x)
    if n == 0:
        return d
    group = _groups(d, n)
    panel = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    x_codes, _ = factorize(x)
    gmax = int(group.max()) + 1 if n else 1
    pmax = int(panel.max()) + 1 if n else 1
    key = (x_codes.astype(np.int64) * gmax + group) * pmax + panel
    points = int(params.get("n", 120))
    finite = np.isfinite(y)
    if not finite.any():
        return d
    lo, hi = float(np.nanmin(y[finite])), float(np.nanmax(y[finite]))
    if lo == hi:
        lo -= 0.5
        hi += 0.5
    grid = np.linspace(lo, hi, points)
    out_x, out_y, out_g, out_d, out_cat, out_panel = [], [], [], [], [], []
    for k in np.unique(key):
        mask = (key == k) & finite
        if mask.sum() < 3:
            continue
        dens = _kde(y[mask], grid, params.get("bw"))
        if dens.max() > 0:
            dens = dens / dens.max()
        idx = np.nonzero(mask)[0][0]
        out_x.append(np.full(points, x[idx]))
        out_y.append(grid)
        out_g.append(np.full(points, len(out_g), dtype=np.int64))
        out_d.append(dens)
        out_cat.append(np.full(points, idx))
        out_panel.append(np.full(points, panel[idx], dtype=np.int64))
    if not out_x:
        return d
    idx_all = np.concatenate(out_cat)
    result: dict[str, np.ndarray] = {
        "x": np.concatenate(out_x),
        "y": np.concatenate(out_y),
        "group": np.concatenate(out_g),
        "density": np.concatenate(out_d),
        "PANEL": np.concatenate(out_panel),
    }
    for key_name in ("colour", "fill"):
        value = d.get(key_name)
        if value is not None:
            result[key_name] = np.asarray(value)[idx_all]
    return result


def stat_hexbin(d: dict[str, np.ndarray], params: dict[str, Any]) -> dict[str, np.ndarray]:
    """Bin ``x``/``y`` into a hexagonal grid and count per cell."""
    x = np.asarray(d.get("x"), dtype=float)
    y = np.asarray(d.get("y"), dtype=float)
    n = len(x)
    if n == 0:
        return d
    finite = np.isfinite(x) & np.isfinite(y)
    if not finite.any():
        return d
    bins = int(params.get("bins", 20))
    xmin, xmax = float(np.nanmin(x[finite])), float(np.nanmax(x[finite]))
    ymin, ymax = float(np.nanmin(y[finite])), float(np.nanmax(y[finite]))
    if xmax <= xmin:
        xmin -= 0.5
        xmax += 0.5
    if ymax <= ymin:
        ymin -= 0.5
        ymax += 0.5
    dx = (xmax - xmin) / max(bins, 1)
    dy = dx * np.sqrt(3.0) / 2.0
    row = np.floor((y - ymin) / dy).astype(np.int64)
    offset = (row % 2) * 0.5 * dx
    col = np.floor((x - xmin - offset) / dx).astype(np.int64)
    keep = finite
    row, col = row[keep], col[keep]
    cx = xmin + col * dx + offset[keep] + 0.5 * dx
    cy = ymin + row * dy + 0.5 * dy

    keys = row * 1000003 + col
    uniq, inv, counts = np.unique(keys, return_inverse=True, return_counts=True)
    # first occurrence index per cell (np.unique returns sorted; use argmin trick)
    first = np.array([np.where(inv == k)[0][0] for k in range(len(uniq))], dtype=np.int64)
    panel_arr = np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64)
    # row/col were computed on finite subset; map back through keep mask
    finite_idx = np.nonzero(finite)[0]
    cell_panels = panel_arr[finite_idx][first]
    out = {
        "x": cx[first],
        "y": cy[first],
        "count": counts.astype(float),
        "hex_w": np.full(len(uniq), dx),
        "hex_h": np.full(len(uniq), dy),
        "group": np.zeros(len(uniq), dtype=np.int64),
        "PANEL": cell_panels.astype(np.int64),
    }
    return out


STATS = {
    "identity": stat_identity,
    "count": stat_count,
    "bin": stat_bin,
    "smooth": stat_smooth,
    "density": stat_density,
    "box": stat_box,
    "violin": stat_violin,
    "hexbin": stat_hexbin,
}
