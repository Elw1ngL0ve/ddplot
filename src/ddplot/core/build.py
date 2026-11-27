"""The build pipeline: ``Plot`` -> ``BuiltPlot``.

The stage order follows ggplot2 (see ``ARCHITECTURE.md`` §2.3): evaluate
aesthetics, group, run the statistic, resolve ``after_stat``, adjust position,
train scales, map scales, then resolve ``after_scale``.  Getting this order
wrong produces plots that *look* right but encode the wrong numbers, so it is
covered by tests.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ..coords import CoordCartesian
from ..facets import FacetNull
from ..positions import POSITIONS, position_identity
from .._num import is_datetime
from ..scales import (
    AlphaScale,
    ColourContinuousScale,
    ColourDiscreteScale,
    ContinuousScale,
    DateScale,
    DiscreteScale,
    SizeScale,
    parse_colour,
    format_number,
)
from ..stats import STATS, stat_identity
from ..theme import Theme
from .aes import AfterScale, AfterStat, Aes
from .built import BuiltPlot, LegendGroup, LegendItem, PanelInfo, ResolvedLayer
from .data import factorize, factorize_multi_sorted, factorize_sorted, is_discrete, length_of, to_columns

__all__ = ["build", "DEFAULT_STATS"]

DEFAULT_STATS = {
    "bar": "count",
    "col": "identity",
    "density": "density",
    "box": "box",
    "violin": "violin",
    "hex": "hexbin",
}

_DEFAULT_FILL = (0.35, 0.35, 0.35)
_DEFAULT_COLOUR = (0.0, 0.0, 0.0)

_CONST_ALIASES = {"color": "colour"}


def _norm_consts(values: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for key, value in values.items():
        out[_CONST_ALIASES.get(key, key)] = value
    return out


def _constant(value: Any, n: int, colour: bool = False) -> np.ndarray:
    if colour:
        rgb = parse_colour(value)
        return np.tile(np.asarray(rgb, dtype=float), (n, 1))
    return np.full(n, float(value))


def _as_rgb_array(values: Any, n: int, default: tuple[float, float, float]) -> np.ndarray:
    if values is None:
        return np.tile(np.asarray(default, dtype=float), (n, 1))
    arr = np.asarray(values)
    if arr.ndim == 2 and arr.shape[1] >= 3:
        return arr[:, :3].astype(float)
    if arr.ndim == 1 and arr.dtype.kind in "OUS":
        return np.array([parse_colour(v) for v in arr], dtype=float)
    return np.tile(np.asarray(default, dtype=float), (n, 1))


def _stack(codes: np.ndarray, groups: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Cumulative stacking of ``y`` within each ``code`` in group order."""
    lo = np.zeros_like(y, dtype=float)
    hi = np.zeros_like(y, dtype=float)
    for code in np.unique(codes):
        mask = codes == code
        idx = np.nonzero(mask)[0]
        order = np.argsort(groups[idx], kind="stable")
        running = 0.0
        for i in idx[order]:
            value = float(y[i]) if np.isfinite(y[i]) else 0.0
            lo[i] = running
            running += value
            hi[i] = running
    return lo, hi


def _dodge_offsets(codes: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return per-row rank and count of groups within each x category."""
    rank = np.zeros(len(codes), dtype=float)
    count = np.ones(len(codes), dtype=float)
    for code in np.unique(codes):
        mask = codes == code
        idx = np.nonzero(mask)[0]
        uniq_groups = np.unique(groups[idx])
        k = len(uniq_groups)
        for j, g in enumerate(uniq_groups):
            sel = idx[groups[idx] == g]
            rank[sel] = j
            count[sel] = k
    return rank, count


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except (TypeError, ValueError):
        return False


def _pick_scale(existing: Any, requested: Any) -> Any:
    return requested if requested is not None else existing


def _continuous_legend(scale: Any, title: str) -> LegendGroup | None:
    breaks = np.asarray(scale.breaks(5))
    if len(breaks) == 0:
        return None
    colours = np.asarray(scale.map(breaks), dtype=float)
    span = float(getattr(scale, "hi", 1.0)) - float(getattr(scale, "lo", 0.0))
    items = [
        LegendItem(format_number(float(b), span), colour=tuple(colours[i]))
        for i, b in enumerate(breaks)
    ]
    items.reverse()
    return LegendGroup(title, items)


def build(plot: Any) -> BuiltPlot:
    theme = (plot.theme or Theme()).resolve()
    coord = plot.coord or CoordCartesian()
    flipped = bool(getattr(coord, "flipped", False))

    data = to_columns(plot.data)
    facet = plot.facet or FacetNull()
    facet_res = facet.compute(data)

    panels = [
        PanelInfo(pid, facet_res.panel_row.get(pid, 0), facet_res.panel_col.get(pid, 0),
                  list(facet_res.strips.get(pid, [])))
        for pid in sorted(facet_res.panel_row)
    ]

    _free = getattr(facet, "free", "fixed") or "fixed"
    free_x = _free in ("free", "free_x")
    free_y = _free in ("free", "free_y")


    raw_layers: list[dict[str, Any]] = []
    for index, layer in enumerate(plot.layers):
        layer_data = data if layer.data is None else {**data, **to_columns(layer.data)}
        if not layer_data:
            # An image layer may legitimately carry no tabular data at all
            # (a panel background, say) — give it a single synthetic row.
            if layer.params.get("image") is not None:
                layer_data = {"PANEL": np.zeros(1, dtype=np.int64)}
            else:
                continue
        n = length_of(layer_data)
        if n == 0:
            continue
        mapping: Aes = plot.mapping.merged(layer.mapping)
        consts = _norm_consts({**plot.defaults, **layer.params})

        cols: dict[str, np.ndarray] = {}
        deferred: dict[str, tuple[str, str]] = {}
        for key, value in mapping.mapping.items():
            if isinstance(value, AfterStat):
                deferred[key] = ("stat", value.name)
            elif isinstance(value, AfterScale):
                deferred[key] = ("scale", value.name)
            elif isinstance(value, str) and value in layer_data:
                cols[key] = layer_data[value]
            elif callable(value):
                cols[key] = np.asarray(value(layer_data))
            else:
                consts[key] = value

        # ---- promote column-name constants -----------------------------
        # Kid-friendly verbs accept ``.ribbon(ymin="lo")`` or
        # ``.text(label="name")``; if the value names a column, treat it as a
        # mapping instead of a fixed literal.
        for key in ("x", "y", "colour", "fill", "size", "shape", "alpha",
                    "linetype", "ymin", "ymax", "xmin", "xmax", "xend", "yend",
                    "label", "text"):
            value = consts.get(key)
            if isinstance(value, str) and value in layer_data:
                cols[key] = layer_data[value]
                del consts[key]

        # ---- grouping -------------------------------------------------
        if "group" in cols:
            group, _ = factorize_sorted(cols["group"])
        else:
            group_cols = [
                cols[k]
                for k in ("colour", "fill", "shape", "linetype")
                if k in cols and is_discrete(cols[k])
            ]
            group = factorize_multi_sorted(group_cols) if group_cols else np.zeros(n, dtype=np.int64)
        if len(group) != n:
            group = np.resize(group, n)

        panel_ids = facet_res.panel
        if len(panel_ids) != n:
            panel_ids = np.zeros(n, dtype=np.int64)

        d: dict[str, np.ndarray] = dict(cols)
        d["group"] = group.astype(np.int64)
        d["PANEL"] = panel_ids.astype(np.int64)

        # ---- statistic ------------------------------------------------
        stat_name = layer.stat or DEFAULT_STATS.get(layer.geom, "identity")
        stat_fn = STATS.get(stat_name, stat_identity)
        pre_stat = dict(cols)
        pre_group = group.astype(np.int64)
        d = stat_fn(d, {**consts, **layer.params})

        # Hex bins colour themselves by the cell count unless the user maps a
        # different fill.
        if layer.geom == "hex" and "fill" not in d and "fill" not in consts and "fill" not in deferred:
            if "count" in d:
                d["fill"] = np.asarray(d["count"], dtype=float)

        # ---- carry aesthetics through the stat ------------------------
        # Statistics like density/smooth summarise rows into a new grid.  The
        # aesthetic columns (colour, fill, ...) must follow their group so the
        # new rows keep the right legend entries and colours.
        post_group = d.get("group")
        if post_group is not None and len(post_group) != len(pre_group):
            pg = np.asarray(post_group, dtype=np.int64)
            first: dict[int, int] = {}
            for i, gval in enumerate(pre_group):
                first.setdefault(int(gval), i)
            take = np.fromiter(
                (first.get(int(g), 0) for g in pg), dtype=np.int64, count=len(pg)
            )
            for key in ("colour", "fill", "alpha", "size", "shape", "linetype", "text", "label"):
                if key in pre_stat and key not in d:
                    d[key] = np.asarray(pre_stat[key])[take]

        # ---- after_stat ----------------------------------------------
        for key, (kind, name) in deferred.items():
            if kind == "stat":
                if name in d:
                    d[key] = d[name]
                else:
                    plot_warn = f"after_stat({name!r}) not produced by stat {stat_name!r}"
                    d.setdefault("_warnings", np.array([plot_warn], dtype=object))

        # ---- position -------------------------------------------------
        position_fn = POSITIONS.get(layer.position, position_identity)
        if layer.position in POSITIONS:
            d = position_fn(d, {**consts, **layer.params})

        raw_layers.append(
            {
                "index": index,
                "layer": layer,
                "data": d,
                "consts": consts,
                "deferred": deferred,
            }
        )

    # ---- train scales --------------------------------------------------
    x_scale: Any = ContinuousScale("x")
    y_scale: Any = ContinuousScale("y")
    colour_scale: Any = None
    fill_scale: Any = None
    size_scale: Any = None
    alpha_scale: Any = None

    x_discrete = False
    y_discrete = False
    x_date = False
    y_date = False
    colour_discrete = False
    fill_discrete = False

    for item in raw_layers:
        d = item["data"]
        if "x" in d and len(d["x"]):
            x_discrete = x_discrete or is_discrete(np.asarray(d["x"]))
            x_date = x_date or is_datetime(np.asarray(d["x"]))
        if "y" in d and len(d["y"]):
            y_discrete = y_discrete or is_discrete(np.asarray(d["y"]))
            y_date = y_date or is_datetime(np.asarray(d["y"]))
        if "colour" in d:
            colour_discrete = colour_discrete or is_discrete(np.asarray(d["colour"]))
        if "fill" in d:
            fill_discrete = fill_discrete or is_discrete(np.asarray(d["fill"]))

    requested = {}
    for s in getattr(plot, "scales", ()):
        aesthetic = getattr(s, "aesthetic", None)
        if aesthetic in ("x", "y"):
            requested[aesthetic] = s
    x_scale = requested.get("x") or (
        DiscreteScale("x") if x_discrete else (DateScale("x") if x_date else ContinuousScale("x"))
    )
    y_scale = requested.get("y") or (
        DiscreteScale("y") if y_discrete else (DateScale("y") if y_date else ContinuousScale("y"))
    )

    for item in raw_layers:
        d = item["data"]
        if "x" in d:
            x_scale.train(np.asarray(d["x"]))
        # position="fill" bars live in 0..1 — their raw counts must not
        # stretch the y axis.
        if "y" in d and not (
            item["layer"].geom in ("bar", "col")
            and item["layer"].position == "fill"
        ):
            y_scale.train(np.asarray(d["y"]))

    # Bars, areas and densities must include the zero baseline.
    needs_zero = any(item["layer"].geom in ("bar", "col", "area", "density") for item in raw_layers)
    if needs_zero and not y_discrete:
        y_scale.train(np.array([0.0]))

    # Stacked bars can exceed the tallest single bar, so train on the totals.
    for item in raw_layers:
        layer = item["layer"]
        d = item["data"]
        if layer.geom in ("bar", "col") and layer.position in ("stack", "fill") and "y" in d:
            if layer.position == "fill":
                y_scale.train(np.array([0.0, 1.0]))
            else:
                x = np.asarray(d["x"])
                y = np.asarray(d["y"], dtype=float)
                if len(x):
                    codes, _ = factorize(x)
                    totals = np.bincount(codes, weights=y)
                    y_scale.train(totals)
        if layer.geom == "box":
            for key in ("lo", "hi"):
                if key in d:
                    y_scale.train(np.asarray(d[key], dtype=float))
        if layer.geom in ("errorbar", "pointrange", "ribbon", "smooth"):
            for key in ("ymin", "ymax"):
                if key in d:
                    y_scale.train(np.asarray(d[key], dtype=float))

    if any("colour" in item["data"] for item in raw_layers):
        colour_scale = ColourDiscreteScale("colour") if colour_discrete else ColourContinuousScale("colour")
        for item in raw_layers:
            if "colour" in item["data"]:
                colour_scale.train(np.asarray(item["data"]["colour"]))

    if any("fill" in item["data"] for item in raw_layers):
        fill_scale = ColourDiscreteScale("fill") if fill_discrete else ColourContinuousScale("fill")
        for item in raw_layers:
            if "fill" in item["data"]:
                fill_scale.train(np.asarray(item["data"]["fill"]))

    if any("size" in item["data"] for item in raw_layers):
        size_scale = SizeScale("size")
        for item in raw_layers:
            if "size" in item["data"]:
                size_scale.train(np.asarray(item["data"]["size"], dtype=float))

    if any("alpha" in item["data"] for item in raw_layers):
        alpha_scale = AlphaScale("alpha")
        for item in raw_layers:
            if "alpha" in item["data"]:
                alpha_scale.train(np.asarray(item["data"]["alpha"], dtype=float))

    for scale in (x_scale, y_scale, colour_scale, fill_scale, size_scale, alpha_scale):
        if scale is not None:
            scale.finish()

    # explicit coordinate limits
    if not x_discrete and getattr(coord, "xlim", None):
        x_scale.lo, x_scale.hi = float(coord.xlim[0]), float(coord.xlim[1])
        x_scale._span = x_scale.hi - x_scale.lo
    if not y_discrete and getattr(coord, "ylim", None):
        y_scale.lo, y_scale.hi = float(coord.ylim[0]), float(coord.ylim[1])
        y_scale._span = y_scale.hi - y_scale.lo

    # ---- per-panel scales for free facets ------------------------------
    panel_x_scales: dict[int, Any] = {}
    panel_y_scales: dict[int, Any] = {}
    if (free_x or free_y) and len(facet_res.panel_row) > 1:
        import copy as _copy
        panel_ids_all = sorted(facet_res.panel_row)
        if free_x:
            for pid in panel_ids_all:
                sc = _copy.deepcopy(x_scale)
                sc.lo = None
                sc.hi = None
                if hasattr(sc, "_span"):
                    sc._span = 1.0
                if hasattr(sc, "categories"):
                    sc.categories = []
                if hasattr(sc, "_lut"):
                    sc._lut = []
                for item in raw_layers:
                    d = item["data"]
                    if "x" in d:
                        arr = np.asarray(d["x"])
                        pids = np.asarray(d.get("PANEL", np.zeros(len(arr), dtype=np.int64)))
                        mask = (pids == pid)
                        if mask.any():
                            sc.train(arr[mask])
                if needs_zero and not getattr(sc, "discrete", False) and free_y is False:
                    pass
                sc.finish() if hasattr(sc, "finish") else None
                panel_x_scales[pid] = sc
        if free_y:
            for pid in panel_ids_all:
                sc = _copy.deepcopy(y_scale)
                sc.lo = None
                sc.hi = None
                if hasattr(sc, "_span"):
                    sc._span = 1.0
                if hasattr(sc, "categories"):
                    sc.categories = []
                if hasattr(sc, "_lut"):
                    sc._lut = []
                for item in raw_layers:
                    d = item["data"]
                    if "y" in d and not (
                        item["layer"].geom in ("bar", "col")
                        and item["layer"].position == "fill"
                    ):
                        arr = np.asarray(d["y"])
                        pids = np.asarray(d.get("PANEL", np.zeros(len(arr), dtype=np.int64)))
                        mask = (pids == pid)
                        if mask.any():
                            sc.train(arr[mask])
                if needs_zero and not getattr(sc, "discrete", False):
                    sc.train(np.array([0.0]))
                # stacked bars totals per panel
                for item in raw_layers:
                    layer = item["layer"]
                    d = item["data"]
                    if layer.geom in ("bar", "col") and layer.position in ("stack", "fill") and "y" in d:
                        if layer.position == "fill":
                            sc.train(np.array([0.0, 1.0]))
                        else:
                            x = np.asarray(d["x"]); y = np.asarray(d["y"], dtype=float)
                            pids = np.asarray(d.get("PANEL", np.zeros(len(x), dtype=np.int64)))
                            m = (pids == pid)
                            if m.any():
                                codes, _ = factorize(x[m])
                                totals = np.bincount(codes, weights=y[m])
                                sc.train(totals)
                if layer_box := True:
                    pass
                for item in raw_layers:
                    d = item["data"]
                    layer = item["layer"]
                    if layer.geom == "box":
                        for key in ("lo", "hi"):
                            if key in d:
                                pids = np.asarray(d.get("PANEL", np.zeros(len(d[key]), dtype=np.int64)))
                                mask = (pids == pid)
                                if mask.any():
                                    sc.train(np.asarray(d[key], dtype=float)[mask])
                    if layer.geom in ("errorbar", "pointrange", "ribbon", "smooth"):
                        for key in ("ymin", "ymax"):
                            if key in d:
                                pids = np.asarray(d.get("PANEL", np.zeros(len(d[key]), dtype=np.int64)))
                                mask = (pids == pid)
                                if mask.any():
                                    sc.train(np.asarray(d[key], dtype=float)[mask])
                sc.finish() if hasattr(sc, "finish") else None
                panel_y_scales[pid] = sc

    # ---- map scales ----------------------------------------------------
    resolved: list[ResolvedLayer] = []
    for item in raw_layers:
        d = item["data"]
        layer = item["layer"]
        consts = item["consts"]
        n = length_of(d)

        rl = ResolvedLayer(
            geom=layer.geom,
            index=item["index"],
            panel_ids=np.asarray(d.get("PANEL", np.zeros(n, dtype=np.int64))).astype(np.int64),
            group=np.asarray(d.get("group", np.zeros(n, dtype=np.int64))).astype(np.int64),
            params=layer.params,
        )

        if "x" in d:
            xarr = np.asarray(d["x"])
            pids = np.asarray(d.get("PANEL", np.zeros(len(xarr), dtype=np.int64))).astype(np.int64)
            if free_x and panel_x_scales:
                out = np.empty(len(xarr), dtype=float)
                for pid in panel_x_scales:
                    m = (pids == pid)
                    if m.any():
                        out[m] = panel_x_scales[pid].map(xarr[m])
                rl.x = out
            else:
                rl.x = x_scale.map(xarr)
        if "y" in d:
            yarr = np.asarray(d["y"])
            pids = np.asarray(d.get("PANEL", np.zeros(len(yarr), dtype=np.int64))).astype(np.int64)
            if free_y and panel_y_scales:
                out = np.empty(len(yarr), dtype=float)
                for pid in panel_y_scales:
                    m = (pids == pid)
                    if m.any():
                        out[m] = panel_y_scales[pid].map(yarr[m])
                rl.y = out
            else:
                rl.y = y_scale.map(yarr)

        # colour / fill
        if "colour" in d and colour_scale is not None:
            rl.colour = colour_scale.map(np.asarray(d["colour"]))
        elif "colour" in consts:
            rl.colour = _constant(consts["colour"], n, colour=True)
        else:
            rl.colour = np.tile(np.asarray(_DEFAULT_COLOUR, dtype=float), (n, 1))

        if "fill" in d and fill_scale is not None:
            rl.fill = fill_scale.map(np.asarray(d["fill"]))
        elif "fill" in consts:
            rl.fill = _constant(consts["fill"], n, colour=True)
        else:
            rl.fill = np.tile(np.asarray(_DEFAULT_FILL, dtype=float), (n, 1))

        # density/area: when only colour is mapped, fill with that colour
        if layer.geom in ("density", "area") and "fill" not in d and "fill" not in consts and "colour" in d:
            rl.fill = rl.colour.copy()

        if layer.geom == "box" and "fill" not in d and "fill" not in consts:
            rl.fill = np.tile(np.array([1.0, 1.0, 1.0]), (n, 1))

        if layer.geom == "smooth" and "fill" not in d and "fill" not in consts:
            rl.fill = rl.colour.copy()

        if "size" in d and size_scale is not None:
            rl.size = size_scale.map(np.asarray(d["size"], dtype=float))
        elif "size" in consts:
            rl.size = np.full(n, float(consts["size"]))
        else:
            rl.size = np.full(n, float(consts.get("size", 1.8)))

        if "alpha" in d and alpha_scale is not None:
            rl.alpha = alpha_scale.map(np.asarray(d["alpha"], dtype=float))
        elif "alpha" in consts:
            rl.alpha = np.full(n, float(consts["alpha"]))
        else:
            rl.alpha = np.full(n, float(consts.get("alpha", 1.0)))

        if (
            layer.geom in ("density", "area")
            and "fill" not in d
            and "fill" not in consts
            and "colour" in d
            and "alpha" not in consts
            and "alpha" not in d
        ):
            rl.alpha = np.full(n, 0.6)

        rl.linewidth = np.full(n, float(consts.get("linewidth", consts.get("lw", 0.6))))

        if "shape" in d:
            rl.shape = np.asarray(d["shape"]).astype(str)
        elif "shape" in consts:
            rl.shape = str(consts["shape"])
        else:
            rl.shape = "circle"

        if "text" in d:
            rl.text = np.asarray(d["text"]).astype(str)
        elif "label" in d:
            rl.text = np.asarray(d["label"]).astype(str)
        elif "text" in consts:
            rl.text = np.full(n, str(consts["text"]))
        elif "label" in consts:
            rl.text = np.full(n, str(consts["label"]))

        # ---- geometry-specific extents --------------------------------
        geom = layer.geom
        if geom in ("bar", "col"):
            _bar_extents(rl, d, x_scale, y_scale, consts, layer)
        elif geom == "area":
            base = float(consts.get("baseline", 0.0))
            rl.extra["baseline"] = float(y_scale.map(np.array([base]))[0])
        elif geom == "ribbon":
            if "ymin" in d:
                rl.ymin = y_scale.map(np.asarray(d["ymin"], dtype=float))
            if "ymax" in d:
                rl.ymax = y_scale.map(np.asarray(d["ymax"], dtype=float))
        elif geom == "smooth":
            if "ymin" in d:
                rl.ymin = y_scale.map(np.asarray(d["ymin"], dtype=float))
            if "ymax" in d:
                rl.ymax = y_scale.map(np.asarray(d["ymax"], dtype=float))
        elif geom in ("tile", "rect"):
            _tile_extents(rl, d, x_scale, y_scale, consts)
        elif geom in ("segment", "errorbar", "pointrange"):
            _segment_extents(rl, d, x_scale, y_scale, consts)
        elif geom == "box":
            _box_extents(rl, d, x_scale, y_scale, consts)
        elif geom == "violin":
            _violin_extents(rl, d, x_scale, y_scale, consts)
        elif geom == "rule":
            rl.extra["intercept"] = float(consts.get("intercept", 0.0))
            rl.extra["orientation"] = consts.get("orientation", "h")
        elif geom == "hex":
            _hex_extents(rl, d, x_scale, y_scale, consts)
        elif geom == "image":
            _image_extents(rl, d, x_scale, y_scale, consts)

        # after_scale: colour/fill literals
        for key, (kind, name) in item["deferred"].items():
            if kind == "scale" and key in ("colour", "fill"):
                source = d.get(name)
                if source is not None:
                    rgb = np.array([parse_colour(v) for v in np.asarray(source)], dtype=float)
                    if key == "colour":
                        rl.colour = rgb
                    else:
                        rl.fill = rgb

        # Adaptive downsampling for very large point clouds: keep the visual
        # shape while cutting render cost.  Scales were already trained on the
        # full data, so extents are preserved.
        if rl.geom == "point" and rl.x is not None and len(rl.x) > 200000:
            step = max(1, len(rl.x) // 200000)
            sl = slice(0, None, step)
            rl.x = np.asarray(rl.x)[sl]
            rl.y = np.asarray(rl.y)[sl]
            rl.colour = np.asarray(rl.colour)[sl]
            rl.fill = np.asarray(rl.fill)[sl]
            rl.size = np.asarray(rl.size)[sl]
            rl.alpha = np.asarray(rl.alpha)[sl]
            rl.group = np.asarray(rl.group)[sl]
            rl.panel_ids = np.asarray(rl.panel_ids)[sl]

        resolved.append(rl)

    if flipped:
        _flip_layers(resolved)
        # The data arrays just swapped axes, so the scales that describe the
        # screen axes must swap with them.  Without this the tick marks and
        # data would be drawn against different coordinate systems.
        x_scale, y_scale = y_scale, x_scale

    # ---- axes and legend ----------------------------------------------
    x_breaks = x_scale.breaks()
    y_breaks = y_scale.breaks()
    x_labels = x_scale.labels()
    y_labels = y_scale.labels()

    # position="fill" axes read as percentages
    if any(
        it["layer"].geom in ("bar", "col") and it["layer"].position == "fill"
        for it in raw_layers
    ):
        y_labels = [
            f"{float(lab) * 100:g}%" if _is_number(lab) else lab for lab in y_labels
        ]

    legends: list[LegendGroup] = []
    colour_map = plot.mapping.mapping.get("colour")
    if colour_scale is not None and getattr(colour_scale, "discrete", False):
        title = plot.labels.get("colour") or (str(colour_map) if isinstance(colour_map, str) else "colour")
        items = [
            LegendItem(str(cat), colour=colour_scale._lut[i] if i < len(colour_scale._lut) else (0.5, 0.5, 0.5))
            for i, cat in enumerate(colour_scale.categories)
        ]
        legends.append(LegendGroup(title, items))

    fill_map = plot.mapping.mapping.get("fill")
    if fill_scale is not None and getattr(fill_scale, "discrete", False):
        title = plot.labels.get("fill") or (str(fill_map) if isinstance(fill_map, str) else "fill")
        items = [
            LegendItem(str(cat), colour=fill_scale._lut[i] if i < len(fill_scale._lut) else (0.5, 0.5, 0.5))
            for i, cat in enumerate(fill_scale.categories)
        ]
        legends.append(LegendGroup(title, items))

    # Continuous colour/fill: a compact stepped colourbar.
    if colour_scale is not None and not getattr(colour_scale, "discrete", False):
        title = plot.labels.get("colour") or (str(colour_map) if isinstance(colour_map, str) else "colour")
        group = _continuous_legend(colour_scale, title)
        if group is not None:
            legends.append(group)
    if fill_scale is not None and not getattr(fill_scale, "discrete", False):
        title = plot.labels.get("fill") or (str(fill_map) if isinstance(fill_map, str) else "fill")
        group = _continuous_legend(fill_scale, title)
        if group is not None:
            legends.append(group)

    # Continuous size: a stepped size legend (marker size swatches).
    if size_scale is not None:
        size_map = plot.mapping.mapping.get("size")
        title = plot.labels.get("size") or (str(size_map) if isinstance(size_map, str) else "size")
        breaks = np.asarray(size_scale.breaks(5))
        if len(breaks):
            items = []
            for i, b in enumerate(breaks):
                span = float(getattr(size_scale, "hi", 1.0)) - float(getattr(size_scale, "lo", 0.0))
                items.append(LegendItem(format_number(float(b), span),
                                       colour=(0.35, 0.35, 0.35),
                                       size=float(size_scale.map(np.asarray([b]))[0])))
            items.reverse()
            legends.append(LegendGroup(title, items))

    labels = dict(plot.labels)
    if "title" not in labels and "x" in plot.mapping.mapping:
        pass
    if "x" not in labels:
        xmap = plot.mapping.mapping.get("x")
        if isinstance(xmap, str):
            labels["x"] = xmap
    if "y" not in labels:
        ymap = plot.mapping.mapping.get("y")
        if isinstance(ymap, str):
            labels["y"] = ymap
    if flipped:
        labels["x"], labels["y"] = labels.get("y", ""), labels.get("x", "")

    warnings: list[str] = []
    for item in raw_layers:
        extra = item["data"].get("_warnings")
        if extra is not None:
            warnings.extend(str(w) for w in extra)

    # store free scales on built plot for axes rendering
    _panel_scales = {"x": panel_x_scales, "y": panel_y_scales} if (free_x or free_y) else {}

    return BuiltPlot(
        plot=plot,
        panels=panels,
        nrow=max(facet_res.nrow, 1),
        ncol=max(facet_res.ncol, 1),
        layers=resolved,
        x_scale=x_scale,
        y_scale=y_scale,
        colour_scale=colour_scale,
        fill_scale=fill_scale,
        size_scale=size_scale,
        alpha_scale=alpha_scale,
        x_breaks=x_breaks,
        y_breaks=y_breaks,
        x_labels=x_labels,
        y_labels=y_labels,
        legends=legends,
        labels=labels,
        theme=theme,
        flipped=flipped,
        warnings=warnings,
    )
    built._panel_scales = _panel_scales
    built.free_x = free_x
    built.free_y = free_y


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------


def _bar_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts, layer) -> None:
    x = np.asarray(d["x"])
    y = np.asarray(d.get("y", np.zeros(len(x))), dtype=float)
    groups = np.asarray(d.get("group", np.zeros(len(x), dtype=np.int64)))
    n = len(x)

    if getattr(x_scale, "discrete", False):
        codes = x_scale.codes(x)
        band = x_scale.band()
        width_frac = float(consts.get("width", 0.9))
        if layer.position == "dodge":
            rank, count = _dodge_offsets(codes, groups)
            w = width_frac * band / np.maximum(count, 1)
            xmin = (codes + 0.5) / x_scale.n - width_frac * band / 2 + rank * w
            xmax = xmin + w
        else:
            xmin = (codes + 0.5) / x_scale.n - width_frac * band / 2
            xmax = xmin + width_frac * band
        rl.xmin, rl.xmax = xmin, xmax
    else:
        if "width" in d:
            width = np.asarray(d["width"], dtype=float)
        else:
            width = np.full(n, float(consts.get("width", 0.9)))
        rl.xmin = x_scale.map(x - width / 2)
        rl.xmax = x_scale.map(x + width / 2)

    if layer.position == "fill" and "group" in d:
        # Each x category's stack is scaled to total 1 (a 100% stacked bar).
        y = np.where(np.isfinite(y), y, 0.0)
        codes = np.asarray(rl.xmin)
        totals = np.zeros(len(y), dtype=float)
        for code in np.unique(codes):
            m = codes == code
            totals[m] = y[m].sum()
        totals[totals == 0] = 1.0
        lo, hi = _stack(codes, groups, y / totals)
        rl.ymin = y_scale.map(lo)
        rl.ymax = y_scale.map(hi)
    elif layer.position == "stack" and "group" in d:
        lo, hi = _stack(np.asarray(rl.xmin), groups, y)
        rl.ymin = y_scale.map(lo)
        rl.ymax = y_scale.map(hi)
    elif layer.position == "dodge" and "group" in d and "y" in d:
        rl.ymin = y_scale.map(np.zeros(n))
        rl.ymax = y_scale.map(y)
    else:
        rl.ymin = y_scale.map(np.zeros(n))
        rl.ymax = y_scale.map(y)


def _tile_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts) -> None:
    x = np.asarray(d.get("x", np.zeros(0)))
    y = np.asarray(d.get("y", np.zeros(len(x))))
    n = len(x)
    wx = float(consts.get("width", 1.0))
    wy = float(consts.get("height", 1.0))
    if "xmin" in d and "xmax" in d:
        rl.xmin = x_scale.map(np.asarray(d["xmin"]))
        rl.xmax = x_scale.map(np.asarray(d["xmax"]))
    else:
        rl.xmin = x_scale.map(x - wx / 2)
        rl.xmax = x_scale.map(x + wx / 2)
    if "ymin" in d and "ymax" in d:
        rl.ymin = y_scale.map(np.asarray(d["ymin"]))
        rl.ymax = y_scale.map(np.asarray(d["ymax"]))
    else:
        rl.ymin = y_scale.map(y - wy / 2)
        rl.ymax = y_scale.map(y + wy / 2)
    rl.x = x_scale.map(x)
    rl.y = y_scale.map(y)


def _segment_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts) -> None:
    x = np.asarray(d.get("x", np.zeros(0)))
    y = np.asarray(d.get("y", np.zeros(len(x))))
    n = len(x)
    if "xend" in d:
        rl.extra["xend"] = x_scale.map(np.asarray(d["xend"]))
    else:
        rl.extra["xend"] = rl.x
    if "yend" in d:
        rl.extra["yend"] = y_scale.map(np.asarray(d["yend"]))
    else:
        rl.extra["yend"] = rl.y
    if "ymin" in d:
        rl.ymin = y_scale.map(np.asarray(d["ymin"]))
    if "ymax" in d:
        rl.ymax = y_scale.map(np.asarray(d["ymax"]))
    if rl.ymin is None:
        rl.ymin = rl.y
    if rl.ymax is None:
        rl.ymax = rl.y


def _box_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts) -> None:
    x = np.asarray(d.get("x", np.zeros(0)))
    n = len(x)
    if getattr(x_scale, "discrete", False):
        codes = x_scale.codes(x)
        band = x_scale.band()
        rl.x = (codes + 0.5) / x_scale.n
        rl.extra["half_width"] = 0.35 * band
    else:
        rl.x = x_scale.map(x)
        rl.extra["half_width"] = 0.35 * float(consts.get("width", 0.9)) / 2

    for key in ("q1", "med", "q3", "lo", "hi"):
        if key in d:
            rl.extra[key] = y_scale.map(np.asarray(d[key], dtype=float))
    rl.ymin = rl.extra.get("q1")
    rl.ymax = rl.extra.get("q3")
    rl.y = rl.extra.get("med")


def _violin_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts) -> None:
    x = np.asarray(d.get("x", np.zeros(0)))
    n = len(x)
    if getattr(x_scale, "discrete", False):
        codes = x_scale.codes(x)
        band = x_scale.band()
        rl.extra["center"] = (codes + 0.5) / x_scale.n
        rl.extra["half_width"] = 0.40 * band
    else:
        rl.extra["center"] = x_scale.map(x)
        rl.extra["half_width"] = 0.20
    rl.extra["density"] = np.asarray(d.get("density", np.zeros(n)), dtype=float)
    rl.y = y_scale.map(np.asarray(d.get("y", np.zeros(n)), dtype=float))


def _image_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts) -> None:
    """Resolve the rectangle an image occupies (or the whole panel).

    Placement rules, in order:

    * a column of images (``image="col"``) → one image per row, at that row's
      ``x``/``y`` (or ``xmin``/``xmax``/``ymin``/``ymax``);
    * a single image with constant coordinates (``.image(image=arr, x=..., y=...)``)
      → exactly one image at that data position;
    * a single image with no coordinates → the whole panel (background).
    """
    images = d.get("image", consts.get("image"))
    if images is None:
        rl.extra["panel"] = True
        return

    single = (
        isinstance(images, np.ndarray)
        and images.dtype != object
        and images.ndim in (2, 3)
    )
    rl.extra["images"] = images
    rl.extra["image_single"] = single

    positioned = any(k in consts for k in ("x", "y", "xmin", "xmax", "ymin", "ymax"))
    if single and not positioned:
        rl.extra["panel"] = True
        return

    n = length_of(d)

    def _axis(scale, keys, center_key, frac_key, default_frac, axis_n):
        lo_key, hi_key = keys
        if lo_key in d and hi_key in d:
            return scale.map(np.asarray(d[lo_key])), scale.map(np.asarray(d[hi_key]))
        if lo_key in consts and hi_key in consts:
            return (scale.map(np.atleast_1d(np.asarray(consts[lo_key], dtype=float))),
                    scale.map(np.atleast_1d(np.asarray(consts[hi_key], dtype=float))))
        discrete = bool(getattr(scale, "discrete", False))
        band = scale.band() if discrete else 0.0
        frac = float(consts.get(frac_key, default_frac))
        span = float(getattr(scale, "hi", 1.0)) - float(getattr(scale, "lo", 0.0))

        if center_key in consts:
            if discrete:
                codes = scale.codes(np.atleast_1d(consts[center_key]))
                centre = (codes + 0.5) / scale.n
                half = frac * band / 2.0
                return centre - half, centre + half
            c = float(consts[center_key])
            w = frac * span
            return scale.map(np.array([c - w / 2.0])), scale.map(np.array([c + w / 2.0]))
        if center_key not in d:
            return None, None
        vals = np.asarray(d[center_key])
        if discrete:
            codes = scale.codes(vals)
            centre = (codes + 0.5) / scale.n
            half = frac * band / 2.0
            return centre - half, centre + half
        if center_key == "x" and "width" in d:
            widths = np.asarray(d["width"], dtype=float)
        elif center_key == "y" and "height" in d:
            widths = np.asarray(d["height"], dtype=float)
        else:
            widths = np.full(axis_n, frac * span)
        vf = vals.astype(float)
        return scale.map(vf - widths / 2.0), scale.map(vf + widths / 2.0)

    xl, xr = _axis(x_scale, ("xmin", "xmax"), "x", "width_frac", 0.2, n)
    yl, yr = _axis(y_scale, ("ymin", "ymax"), "y", "height_frac", 0.2, n)
    if xl is None or yl is None:
        rl.extra["panel"] = True
        return
    rl.xmin, rl.xmax = xl, xr
    rl.ymin, rl.ymax = yl, yr


def _hex_extents(rl: ResolvedLayer, d, x_scale, y_scale, consts) -> None:
    x = np.asarray(d["x"], dtype=float)
    y = np.asarray(d["y"], dtype=float)
    rl.x = x_scale.map(x)
    rl.y = y_scale.map(y)
    half_w = np.asarray(d.get("hex_w", np.zeros(len(x))), dtype=float)
    radius = half_w / np.sqrt(3.0)
    # Convert the cell size from data units to normalised panel units.
    rl.extra["hex_rx"] = np.abs(x_scale.map(x + radius) - rl.x)
    rl.extra["hex_ry"] = np.abs(y_scale.map(y + radius) - rl.y)


def _flip_layers(layers: list[ResolvedLayer]) -> None:
    for rl in layers:
        rl.extra["flipped"] = True
        if rl.geom == "box":
            # Before: category = rl.x, values (q1/med/q3/lo/hi) on y.
            # After:  category = rl.y, values on x.
            rl.y = rl.x
            rl.x = rl.extra.get("med")
            rl.xmin = rl.extra.get("q1")
            rl.xmax = rl.extra.get("q3")
            rl.ymin = None
            rl.ymax = None
            continue
        if rl.geom == "violin":
            # Before: values = rl.y, category = extra["center"] on x.
            # After:  values = rl.x, category = rl.y.
            rl.x = rl.y
            rl.y = rl.extra.get("center")
            continue
        rl.x, rl.y = rl.y, rl.x
        rl.xmin, rl.ymin = rl.ymin, rl.xmin
        rl.xmax, rl.ymax = rl.ymax, rl.xmax
        if "xend" in rl.extra and "yend" in rl.extra:
            rl.extra["xend"], rl.extra["yend"] = rl.extra["yend"], rl.extra["xend"]
        if rl.geom == "rule":
            rl.extra["orientation"] = "v" if rl.extra.get("orientation", "h") == "h" else "h"
