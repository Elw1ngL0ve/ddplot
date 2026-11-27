"""Facets: split a plot into panels."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..core.data import factorize, length_of

__all__ = ["Facet", "FacetNull", "FacetWrap", "FacetGrid", "facet_null", "facet_wrap", "facet_grid"]


@dataclass
class FacetResult:
    panel: np.ndarray                     # panel id per row
    nrow: int
    ncol: int
    panel_row: dict[int, int]
    panel_col: dict[int, int]
    strips: dict[int, list[str]]          # panel id -> strip labels
    rows: list[Any] = field(default_factory=list)
    cols: list[Any] = field(default_factory=list)


@dataclass(frozen=True)
class Facet:
    kind: str = "null"

    def compute(self, columns: dict[str, np.ndarray]) -> FacetResult:
        n = length_of(columns)
        return FacetResult(
            panel=np.zeros(n, dtype=np.int64),
            nrow=1,
            ncol=1,
            panel_row={0: 0},
            panel_col={0: 0},
            strips={0: []},
        )


@dataclass(frozen=True)
class FacetNull(Facet):
    kind: str = "null"


@dataclass(frozen=True)
class FacetWrap(Facet):
    fields: tuple[str, ...] = ()
    ncol: int | None = None
    free: str = "fixed"
    kind: str = "wrap"

    def compute(self, columns: dict[str, np.ndarray]) -> FacetResult:
        n = length_of(columns)
        if not self.fields or n == 0:
            return FacetNull().compute(columns)
        key_parts = []
        labels: list[str] = []
        combos: list[tuple[Any, ...]] = []
        seen: dict[tuple[Any, ...], int] = {}
        panel = np.zeros(n, dtype=np.int64)
        for i in range(n):
            combo = tuple(_scalar(columns[f][i]) for f in self.fields)
            if combo not in seen:
                seen[combo] = len(combos)
                combos.append(combo)
                labels.append(" | ".join("" if v is None else str(v) for v in combo))
            panel[i] = seen[combo]
        k = len(combos)
        try:
            order = sorted(range(k), key=lambda i: combos[i])
        except TypeError:
            order = sorted(range(k), key=lambda i: tuple(str(v) for v in combos[i]))
        if order != list(range(k)):
            remap = {old: new for new, old in enumerate(order)}
            panel = np.array([remap[int(p)] for p in panel], dtype=np.int64)
            combos = [combos[i] for i in order]
            labels = [labels[i] for i in order]
        ncol = self.ncol or max(1, int(math.ceil(math.sqrt(k))))
        nrow = int(math.ceil(k / ncol))
        panel_row = {pid: pid // ncol for pid in range(k)}
        panel_col = {pid: pid % ncol for pid in range(k)}
        strips = {pid: [labels[pid]] for pid in range(k)}
        return FacetResult(panel, nrow, ncol, panel_row, panel_col, strips, [None] * k, [None] * k)


@dataclass(frozen=True)
class FacetGrid(Facet):
    rows: tuple[str, ...] = ()
    cols: tuple[str, ...] = ()
    free: str = "fixed"
    kind: str = "grid"

    def compute(self, columns: dict[str, np.ndarray]) -> FacetResult:
        n = length_of(columns)
        if (not self.rows and not self.cols) or n == 0:
            return FacetNull().compute(columns)

        row_codes = np.zeros(n, dtype=np.int64)
        col_codes = np.zeros(n, dtype=np.int64)
        row_vals: list[Any] = [None]
        col_vals: list[Any] = [None]
        if self.rows:
            row_codes, row_vals = _factor(columns[self.rows[0]])
        if self.cols:
            col_codes, col_vals = _factor(columns[self.cols[0]])

        nr = max(len(row_vals), 1)
        nc = max(len(col_vals), 1)
        panel = row_codes * nc + col_codes
        panel_row = {r * nc + c: r for r in range(nr) for c in range(nc)}
        panel_col = {r * nc + c: c for r in range(nr) for c in range(nc)}
        strips = {}
        for r in range(nr):
            for c in range(nc):
                labels = []
                if self.cols:
                    labels.append(str(col_vals[c]))
                if self.rows:
                    labels.append(str(row_vals[r]))
                strips[r * nc + c] = labels
        return FacetResult(panel, nr, nc, panel_row, panel_col, strips, row_vals, col_vals)


def _scalar(value: Any) -> Any:
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and np.isnan(value):
        return None
    return value


def _factor(values: np.ndarray) -> tuple[np.ndarray, list[Any]]:
    codes, uniques = factorize(values)
    try:
        order = sorted(range(len(uniques)), key=lambda i: uniques[i])
    except TypeError:
        order = sorted(range(len(uniques)), key=lambda i: str(uniques[i]))
    if order != list(range(len(uniques))):
        remap = {old: new for new, old in enumerate(order)}
        codes = np.array([remap[int(c)] for c in codes], dtype=np.int64)
        uniques = [uniques[i] for i in order]
    return codes.astype(np.int64), uniques


def facet_null() -> FacetNull:
    return FacetNull()


def facet_wrap(fields: Any, ncol: int | None = None, free: str = "fixed") -> FacetWrap:
    if isinstance(fields, str):
        fields = (fields,)
    return FacetWrap(fields=tuple(fields), ncol=ncol, free=free)


def facet_grid(rows: Any = None, cols: Any = None, free: str = "fixed") -> FacetGrid:
    row_fields = () if rows is None else ((rows,) if isinstance(rows, str) else tuple(rows))
    col_fields = () if cols is None else ((cols,) if isinstance(cols, str) else tuple(cols))
    return FacetGrid(rows=row_fields, cols=col_fields, free=free)
