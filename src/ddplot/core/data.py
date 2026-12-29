"""Input normalisation: turn user data into a dict of numpy arrays.

DDPlot deliberately keeps the data layer tiny and dependency-free.  pandas,
polars, Arrow tables and plain dicts are all accepted; internally everything is
a ``dict[str, np.ndarray]``.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .._num import is_datetime, unique_codes

__all__ = ["to_columns", "is_discrete", "factorize", "factorize_sorted", "factorize_multi_sorted", "length_of"]


def _as_array(value: Any) -> np.ndarray:
    if isinstance(value, np.ndarray):
        return value
    if hasattr(value, "to_numpy"):  # pandas Series / ExtensionArray
        return np.asarray(value.to_numpy())
    if hasattr(value, "to_pylist"):  # pyarrow
        return np.asarray(value.to_pylist())
    if isinstance(value, (list, tuple, range)):
        return np.asarray(value)
    return np.asarray(value)


def _validate(columns: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    lengths: dict[str, int] = {}
    for name, values in columns.items():
        arr = np.asarray(values)
        if arr.ndim == 0:
            raise ValueError(
                f"column {name!r} is a single value, not a sequence; "
                "wrap it in a list, e.g. [value]"
            )
        lengths[name] = len(arr)
    if len(set(lengths.values())) > 1:
        detail = ", ".join(f"{k}={v}" for k, v in lengths.items())
        raise ValueError(f"columns have different lengths: {detail}")
    return columns


def to_columns(data: Any) -> dict[str, np.ndarray]:
    """Normalise ``data`` into ``{column_name: ndarray}``."""
    if data is None:
        return {}
    if isinstance(data, dict):
        return _validate({str(k): _as_array(v) for k, v in data.items()})
    # pandas DataFrame
    if hasattr(data, "columns") and hasattr(data, "__getitem__"):
        return _validate({str(c): _as_array(data[c]) for c in data.columns})
    # polars DataFrame
    if hasattr(data, "to_dict") and hasattr(data, "columns"):
        try:
            raw = data.to_dict(as_series=False)
            return _validate({str(k): _as_array(v) for k, v in raw.items()})
        except TypeError:
            pass
    # sequence of records
    if isinstance(data, (list, tuple)) and data and isinstance(data[0], dict):
        keys = list(data[0].keys())
        return _validate(
            {str(k): _as_array([row.get(k) for row in data]) for k in keys}
        )
    raise TypeError(
        "data must be a dict of columns, a pandas/polars DataFrame, "
        f"or a list of records; got {type(data)!r}"
    )


def length_of(columns: dict[str, np.ndarray]) -> int:
    for value in columns.values():
        return len(value)
    return 0


def is_discrete(values: np.ndarray) -> bool:
    """True when a column should be treated as categorical."""
    arr = np.asarray(values)
    if arr.dtype.kind == "M":
        return False
    if arr.dtype.kind == "O" and is_datetime(arr):
        return False
    return arr.dtype.kind in "OUSb"


def factorize(values: np.ndarray) -> tuple[np.ndarray, list[Any]]:
    """Return integer codes and the ordered list of unique values."""
    arr = np.asarray(values)
    if arr.dtype.kind in "OUSb":
        fast = unique_codes(arr)
        if fast is not None:
            codes, uniques_arr = fast
            return codes, [u.item() if hasattr(u, "item") else u for u in uniques_arr]
        seen: dict[Any, int] = {}
        codes_out = np.empty(len(arr), dtype=np.int64)
        uniques: list[Any] = []
        for i, item in enumerate(arr):
            key = item.item() if hasattr(item, "item") else item
            if isinstance(key, float) and np.isnan(key):
                key = None
            if key not in seen:
                seen[key] = len(uniques)
                uniques.append(key)
            codes_out[i] = seen[key]
        return codes_out, uniques
    uniques_arr, codes = np.unique(arr, return_inverse=True)
    return codes.astype(np.int64).reshape(-1), list(uniques_arr)


def factorize_multi(columns: list[np.ndarray]) -> np.ndarray:
    """Combine several categorical columns into a single group code."""
    if not columns:
        return np.zeros(0, dtype=np.int64)
    n = len(columns[0])
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    codes = np.zeros(n, dtype=np.int64)
    for col in columns:
        c, _ = factorize(col)
        codes = codes * (int(c.max()) + 1 if len(c) else 1) + c
    # re-factorize to compact codes
    _, inv = np.unique(codes, return_inverse=True)
    return inv.astype(np.int64)


def _sort_uniques(uniques: list[Any]) -> list[int]:
    try:
        return sorted(range(len(uniques)), key=lambda i: uniques[i])
    except TypeError:
        return sorted(range(len(uniques)), key=lambda i: str(uniques[i]))


def factorize_sorted(values: np.ndarray) -> tuple[np.ndarray, list[Any]]:
    """Like :func:`factorize`, but categories are in sorted order."""
    codes, uniques = factorize(values)
    order = _sort_uniques(uniques)
    if order != list(range(len(uniques))):
        # remap[old] = new, applied as a vectorised gather
        remap = np.empty(len(order), dtype=np.int64)
        remap[np.asarray(order, dtype=np.int64)] = np.arange(len(order), dtype=np.int64)
        codes = remap[codes]
        uniques = [uniques[i] for i in order]
    return codes, uniques


def factorize_multi_sorted(columns: list[np.ndarray]) -> np.ndarray:
    """Combine categorical columns, ordering combinations deterministically."""
    if not columns:
        return np.zeros(0, dtype=np.int64)
    n = len(columns[0])
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    # Lexicographic ordering of the value tuples is exactly numeric ordering of
    # a composite key, provided each column's own codes are value-sorted — so
    # the whole thing collapses to a couple of vectorised passes.
    codes = np.zeros(n, dtype=np.int64)
    total = 1
    for col in columns:
        c, uniques = factorize_sorted(np.asarray(col))
        k = max(len(uniques), 1)
        if total > (1 << 62) // k:
            return _factorize_multi_sorted_slow(columns, n)
        codes = codes * k + c
        total *= k
    _, inv = np.unique(codes, return_inverse=True)
    return np.asarray(inv, dtype=np.int64).reshape(-1)


def _factorize_multi_sorted_slow(columns: list[np.ndarray], n: int) -> np.ndarray:
    combos = [tuple(col[i].item() if hasattr(col[i], "item") else col[i]
                    for col in columns) for i in range(n)]
    uniques: list[Any] = []
    seen: dict[Any, int] = {}
    raw = np.empty(n, dtype=np.int64)
    for i, combo in enumerate(combos):
        if combo not in seen:
            seen[combo] = len(uniques)
            uniques.append(combo)
        raw[i] = seen[combo]
    order = _sort_uniques(uniques)
    remap = {old: new for new, old in enumerate(order)}
    return np.array([remap[int(c)] for c in raw], dtype=np.int64)
