"""Scales: map data values to visual values.

Continuous scales normalise to ``[0, 1]`` inside a panel; discrete scales place
categories on evenly spaced bands.  Colour scales produce RGB triples.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .._num import datetime_to_days, is_datetime, unique_codes
from ..colormaps import hex_to_rgb, palette, sample_colormap

__all__ = [
    "Scale",
    "ContinuousScale",
    "DiscreteScale",
    "TransformedContinuousScale",
    "ColourContinuousScale",
    "ColourDiscreteScale",
    "SizeScale",
    "AlphaScale",
    "nice_ticks",
    "format_number",
    "scale_x_log10",
    "scale_y_log10",
    "scale_x_log2",
    "scale_y_log2",
    "scale_x_ln",
    "scale_y_ln",
    "scale_x_sqrt",
    "scale_y_sqrt",
    "scale_x_reverse",
    "scale_y_reverse",
    "DateScale",
    "scale_x_date",
    "scale_y_date",
    "format_date",
]


def nice_ticks(lo: float, hi: float, n: int = 5) -> np.ndarray:
    """Human-friendly tick positions between ``lo`` and ``hi``."""
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        return np.array([lo if np.isfinite(lo) else 0.0])
    raw = (hi - lo) / max(n, 1)
    magnitude = 10.0 ** np.floor(np.log10(raw))
    norm = raw / magnitude
    if norm < 1.5:
        step = magnitude
    elif norm < 3.0:
        step = 2.0 * magnitude
    elif norm < 7.0:
        step = 5.0 * magnitude
    else:
        step = 10.0 * magnitude
    start = np.ceil(lo / step) * step
    ticks = np.arange(start, hi + step * 0.5, step)
    return ticks[np.isfinite(ticks)]


def format_number(value: float, span: float) -> str:
    """Format a tick label without trailing noise."""
    if not np.isfinite(value):
        return ""
    if abs(value) < 1e-12:
        return "0"
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    if span >= 1000:
        if abs(value) >= 1e6:
            return f"{value / 1e6:g}M"
        if abs(value) >= 1e3:
            return f"{value / 1e3:g}k"
    if abs(value) >= 1e5 or (value != 0 and abs(value) < 1e-3):
        return f"{value:.3g}"
    if abs(span) < 1:
        return f"{value:.3f}".rstrip("0").rstrip(".")
    if abs(span) < 10:
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{value:.1f}"


class Scale:
    """Base scale."""

    aesthetic: str = ""
    discrete: bool = False

    def train(self, values: np.ndarray) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def finish(self) -> None:  # pragma: no cover - interface
        pass

    def map(self, values: np.ndarray) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError

    def breaks(self, n: int = 5) -> np.ndarray:
        return np.array([])

    def labels(self, n: int = 5) -> list[str]:
        return [str(b) for b in self.breaks(n)]


class ContinuousScale(Scale):
    discrete = False

    def __init__(self, aesthetic: str = "x", expand: float = 0.05) -> None:
        self.aesthetic = aesthetic
        self.expand = expand
        self.lo: float | None = None
        self.hi: float | None = None
        self._span = 1.0

    def train(self, values: np.ndarray) -> None:
        arr = np.asarray(values, dtype=float).ravel()
        arr = arr[np.isfinite(arr)]
        if arr.size == 0:
            return
        vmin, vmax = float(arr.min()), float(arr.max())
        self.lo = vmin if self.lo is None else min(self.lo, vmin)
        self.hi = vmax if self.hi is None else max(self.hi, vmax)

    def finish(self) -> None:
        if self.lo is None or self.hi is None:
            self.lo, self.hi = 0.0, 1.0
        if self.hi == self.lo:
            pad = 0.5 if self.hi == 0 else abs(self.hi) * 0.5
            self.lo -= pad
            self.hi += pad
        span = self.hi - self.lo
        self.lo -= self.expand * span
        self.hi += self.expand * span
        self._span = self.hi - self.lo

    def map(self, values: np.ndarray) -> np.ndarray:
        arr = np.asarray(values, dtype=float)
        with np.errstate(invalid="ignore"):
            return (arr - self.lo) / self._span

    def breaks(self, n: int = 5) -> np.ndarray:
        return nice_ticks(float(self.lo), float(self.hi), n)

    def labels(self, n: int = 5) -> list[str]:
        return [format_number(float(b), self._span) for b in self.breaks(n)]

    def positions(self, n: int = 5) -> np.ndarray:
        return self.map(self.breaks(n))


def format_date(days: float, span: float, has_time: bool = False,
                step: float = 1.0) -> str:
    """Format a tick expressed as days since 1970-01-01.

    The format follows the *tick spacing* rather than the axis span, so labels
    never repeat (a 100-day step on a two-year axis shows months, not years).
    """
    import datetime as _dt

    stamp = _dt.datetime(1970, 1, 1) + _dt.timedelta(days=float(days))
    if step < 1 / 24:
        return stamp.strftime("%H:%M")
    if step < 1.0:
        return stamp.strftime("%d %b %H:%M")
    if step < 28.0:
        return stamp.strftime("%d %b")
    if step < 300.0:
        return stamp.strftime("%b %Y")
    return stamp.strftime("%Y")


class DateScale(ContinuousScale):
    """Continuous scale for date/time columns.

    Values are converted to days since 1970-01-01 before training, so plain
    arithmetic (stacking, widths, smooth fits) keeps working, and tick labels
    come back as dates instead of raw day counts.
    """

    def __init__(self, aesthetic: str = "x", expand: float = 0.05) -> None:
        super().__init__(aesthetic, expand=expand)
        self._has_time = False

    def train(self, values: np.ndarray) -> None:
        days = datetime_to_days(values)
        if days.size:
            frac = days - np.floor(days)
            if np.any(np.abs(frac) > 1e-9):
                self._has_time = True
        super().train(days)

    def map(self, values: np.ndarray) -> np.ndarray:
        return super().map(datetime_to_days(values))

    def breaks(self, n: int = 5) -> np.ndarray:
        span = float(self.hi) - float(self.lo)
        if self._has_time and span <= 2.0:
            # Round to clock-friendly steps (15min, 1h, 6h, 12h, ...)
            # instead of generic "nice" day fractions like 0.2 d = 4h48m.
            steps = np.array([1 / 96, 1 / 48, 1 / 24, 1 / 12, 1 / 6, 1 / 4,
                              1 / 3, 1 / 2, 1.0, 2.0])
        elif span <= 14.0:
            # Day-granularity data over a short range: whole days only.
            steps = np.array([1.0, 2.0, 7.0, 14.0])
        else:
            return super().breaks(n)
        idx = int(np.searchsorted(steps, span / max(n, 1), side="right")) - 1
        step = float(steps[min(max(idx, 0), len(steps) - 1)])
        first = np.ceil(self.lo / step) * step
        return np.arange(first, self.hi + step * 0.5, step)

    def labels(self, n: int = 5) -> list[str]:
        span = float(self.hi) - float(self.lo)
        br = self.breaks(n)
        step = float(np.diff(br).min()) if len(br) > 1 else 1.0
        return [format_date(float(b), span, self._has_time, step) for b in br]


def scale_x_date() -> DateScale:
    """Date axis for x (auto-detected for ``datetime64`` columns)."""
    return DateScale("x")


def scale_y_date() -> DateScale:
    """Date axis for y (auto-detected for ``datetime64`` columns)."""
    return DateScale("y")


class DiscreteScale(Scale):
    discrete = True

    def __init__(self, aesthetic: str = "x") -> None:
        self.aesthetic = aesthetic
        self.categories: list[Any] = []
        self._index: dict[Any, int] = {}

    def train(self, values: np.ndarray) -> None:
        arr = np.asarray(values).ravel()
        fast = unique_codes(arr)
        if fast is None:
            for item in arr:
                key = item.item() if hasattr(item, "item") else item
                if isinstance(key, float) and np.isnan(key):
                    key = None
                if key not in self._index:
                    self._index[key] = len(self.categories)
                    self.categories.append(key)
            return
        _codes, uniques = fast
        for item in uniques:
            key = item.item() if hasattr(item, "item") else item
            if isinstance(key, float) and np.isnan(key):
                key = None
            if key not in self._index:
                self._index[key] = len(self.categories)
                self.categories.append(key)

    def finish(self) -> None:
        if self.categories and all(c is not None for c in self.categories):
            try:
                ordered = sorted(self.categories)
            except TypeError:
                ordered = sorted(self.categories, key=str)
            self.categories = ordered
            self._index = {c: i for i, c in enumerate(ordered)}

    @property
    def n(self) -> int:
        return max(len(self.categories), 1)

    def codes(self, values: np.ndarray) -> np.ndarray:
        arr = np.asarray(values).ravel()
        fast = unique_codes(arr)
        if fast is None:
            out = np.full(len(arr), -1, dtype=np.int64)
            for i, item in enumerate(arr):
                key = item.item() if hasattr(item, "item") else item
                if isinstance(key, float) and np.isnan(key):
                    key = None
                out[i] = self._index.get(key, -1)
            return out
        row_codes, uniques = fast
        lut = np.full(len(uniques), -1, dtype=np.int64)
        for i, item in enumerate(uniques):
            key = item.item() if hasattr(item, "item") else item
            if isinstance(key, float) and np.isnan(key):
                key = None
            lut[i] = self._index.get(key, -1)
        return lut[row_codes]

    def map(self, values: np.ndarray) -> np.ndarray:
        codes = self.codes(values)
        return (codes + 0.5) / self.n

    def band(self) -> float:
        return 1.0 / self.n

    def breaks(self, n: int = 5) -> np.ndarray:
        return (np.arange(self.n) + 0.5) / self.n

    def labels(self, n: int = 5) -> list[str]:
        return ["" if c is None else str(c) for c in self.categories]


class ColourContinuousScale(ContinuousScale):
    def __init__(self, aesthetic: str = "colour", cmap: str = "viridis") -> None:
        super().__init__(aesthetic, expand=0.0)
        self.cmap = cmap

    def map(self, values: np.ndarray) -> np.ndarray:
        return sample_colormap(self.cmap, super().map(values))


class ColourDiscreteScale(DiscreteScale):
    def __init__(self, aesthetic: str = "colour", palette_name: str = "default") -> None:
        super().__init__(aesthetic)
        self.palette_name = palette_name
        self._lut: list[tuple[float, float, float]] = []

    def finish(self) -> None:
        super().finish()
        self._lut = palette(self.palette_name, max(len(self.categories), 1))

    def map(self, values: np.ndarray) -> np.ndarray:
        codes = self.codes(values)
        if not self._lut:
            self.finish()
        lut = np.asarray(self._lut, dtype=float)
        k = max(len(lut), 1)
        idx = np.where(codes >= 0, codes % k, 0)
        out = lut[idx]
        if np.any(codes < 0):
            out = out.copy()
            out[codes < 0] = (0.5, 0.5, 0.5)
        return out


class TransformedContinuousScale(ContinuousScale):
    """A continuous scale that transforms values before normalising.

    ``kind`` is one of ``"log10"``, ``"log2"``, ``"ln"``, ``"sqrt"`` or
    ``"reverse"``.  Breaks are chosen in transformed space and inverted, so a
    log axis gets ticks at 1, 10, 100 rather than at arbitrary positions.
    """

    def __init__(self, aesthetic: str = "x", kind: str = "log10",
                 expand: float = 0.05) -> None:
        super().__init__(aesthetic, expand=expand)
        self.kind = kind

    # -- forward / inverse -------------------------------------------------
    def _forward(self, arr: np.ndarray) -> np.ndarray:
        arr = np.asarray(arr, dtype=float)
        if self.kind in ("log10", "log2", "ln"):
            with np.errstate(invalid="ignore", divide="ignore"):
                arr = np.where(arr > 0, arr, np.nan)
            if self.kind == "log10":
                return np.log10(arr)
            if self.kind == "log2":
                return np.log2(arr)
            return np.log(arr)
        if self.kind == "sqrt":
            with np.errstate(invalid="ignore"):
                return np.sqrt(np.where(arr >= 0, arr, np.nan))
        if self.kind == "reverse":
            return -arr
        return arr

    def _inverse(self, arr: np.ndarray) -> np.ndarray:
        arr = np.asarray(arr, dtype=float)
        if self.kind == "log10":
            return np.power(10.0, arr)
        if self.kind == "log2":
            return np.power(2.0, arr)
        if self.kind == "ln":
            return np.exp(arr)
        if self.kind == "sqrt":
            return np.square(arr)
        if self.kind == "reverse":
            return -arr
        return arr

    # -- Scale interface ---------------------------------------------------
    def train(self, values: np.ndarray) -> None:
        super().train(self._forward(values))

    def map(self, values: np.ndarray) -> np.ndarray:
        out = super().map(self._forward(values))
        # Invalid / non-positive inputs (e.g. a zero baseline on a log axis)
        # collapse to just below the panel so they clip instead of producing
        # NaN coordinates.
        return np.where(np.isfinite(out), out, -1.0)

    def breaks(self, n: int = 5) -> np.ndarray:
        if self.lo is None or self.hi is None:
            return np.array([])
        if self.kind == "log10":
            lo_d = 10.0 ** self.lo
            hi_d = 10.0 ** self.hi
            k0 = int(np.floor(np.log10(max(lo_d, 1e-300))))
            k1 = int(np.ceil(np.log10(max(hi_d, 1e-300))))
            candidates = []
            for k in range(k0 - 1, k1 + 1):
                for mult in (1.0, 2.0, 5.0):
                    value = mult * 10.0 ** k
                    if lo_d <= value <= hi_d:
                        candidates.append(value)
            ticks = np.array(sorted(candidates))
            if len(ticks) < 3:
                ticks = self._inverse(nice_ticks(float(self.lo), float(self.hi), n))
            return ticks
        ticks = nice_ticks(float(self.lo), float(self.hi), n)
        return self._inverse(ticks)

    def labels(self, n: int = 5) -> list[str]:
        breaks = self.breaks(n)
        if len(breaks) == 0:
            return []
        span = float(np.nanmax(breaks) - np.nanmin(breaks))
        return [format_number(float(b), span) for b in breaks]


class SizeScale(ContinuousScale):
    def __init__(self, aesthetic: str = "size", lo_mm: float = 1.0, hi_mm: float = 8.0) -> None:
        super().__init__(aesthetic, expand=0.0)
        self.lo_mm = lo_mm
        self.hi_mm = hi_mm

    def map(self, values: np.ndarray) -> np.ndarray:
        return self.lo_mm + super().map(values) * (self.hi_mm - self.lo_mm)


class AlphaScale(ContinuousScale):
    def __init__(self, aesthetic: str = "alpha", lo: float = 0.15, hi: float = 1.0) -> None:
        super().__init__(aesthetic, expand=0.0)
        self.lo_a = lo
        self.hi_a = hi

    def map(self, values: np.ndarray) -> np.ndarray:
        return self.lo_a + super().map(values) * (self.hi_a - self.lo_a)


def parse_colour(value: Any) -> tuple[float, float, float]:
    """Accept ``#rrggbb``, ``rgb()``-style tuples, or named basics."""
    if isinstance(value, (tuple, list, np.ndarray)) and len(value) >= 3:
        return (float(value[0]), float(value[1]), float(value[2]))
    if isinstance(value, str):
        text = value.strip().lower()
        named = {
            "black": (0, 0, 0), "white": (1, 1, 1), "red": (0.89, 0.10, 0.11),
            "green": (0.22, 0.60, 0.24), "blue": (0.12, 0.33, 0.75),
            "orange": (1.0, 0.55, 0.0), "purple": (0.45, 0.25, 0.65),
            "grey": (0.5, 0.5, 0.5), "gray": (0.5, 0.5, 0.5),
            "yellow": (0.95, 0.85, 0.10), "pink": (1.0, 0.55, 0.70),
            "brown": (0.55, 0.35, 0.20), "cyan": (0.0, 0.75, 0.85),
            "navy": (0.0, 0.15, 0.45), "teal": (0.0, 0.55, 0.55),
            "none": (1.0, 1.0, 1.0),
        }
        if text in named:
            return named[text]
        if text.startswith("#"):
            return hex_to_rgb(text)
    return (0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------
# convenience scale constructors
# ---------------------------------------------------------------------------

def scale_x_log10() -> TransformedContinuousScale:
    return TransformedContinuousScale("x", "log10")


def scale_y_log10() -> TransformedContinuousScale:
    return TransformedContinuousScale("y", "log10")


def scale_x_log2() -> TransformedContinuousScale:
    return TransformedContinuousScale("x", "log2")


def scale_y_log2() -> TransformedContinuousScale:
    return TransformedContinuousScale("y", "log2")


def scale_x_ln() -> TransformedContinuousScale:
    return TransformedContinuousScale("x", "ln")


def scale_y_ln() -> TransformedContinuousScale:
    return TransformedContinuousScale("y", "ln")


def scale_x_sqrt() -> TransformedContinuousScale:
    return TransformedContinuousScale("x", "sqrt")


def scale_y_sqrt() -> TransformedContinuousScale:
    return TransformedContinuousScale("y", "sqrt")


def scale_x_reverse() -> TransformedContinuousScale:
    return TransformedContinuousScale("x", "reverse")


def scale_y_reverse() -> TransformedContinuousScale:
    return TransformedContinuousScale("y", "reverse")
