"""Small numeric helpers shared by the scales and the data layer.

Kept in its own module so ``scales`` and ``core.data`` can both use them
without importing each other (which would create a cycle).
"""

from __future__ import annotations

import datetime

import numpy as np

__all__ = ["unique_codes", "is_datetime", "datetime_to_days"]

_NS_PER_DAY = 86_400_000_000_000.0


def is_datetime(values) -> bool:
    """True for ``datetime64`` arrays or object arrays of date/datetime."""
    arr = np.asarray(values)
    if arr.dtype.kind == "M":
        return True
    if arr.dtype.kind == "O" and arr.size:
        for item in arr.ravel()[:4]:
            if isinstance(item, (np.datetime64, datetime.datetime, datetime.date)):
                return True
        return False
    return False


def datetime_to_days(values: np.ndarray) -> np.ndarray:
    """Convert any datetime-ish array to float days since 1970-01-01."""
    arr = np.asarray(values)
    if arr.dtype.kind == "M" or (arr.dtype.kind == "O" and arr.size):
        try:
            ns = arr.astype("datetime64[ns]").astype(np.int64)
        except (TypeError, ValueError):
            return arr.astype(float)
        return ns.astype(np.float64) / _NS_PER_DAY
    return arr.astype(float)


def unique_codes(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Vectorised ``(codes, uniques)`` in first-appearance order.

    Returns ``None`` when numpy cannot order the values (mixed Python types,
    ``None`` mixed with strings, ...) so callers can fall back to the explicit
    Python loop.  ``codes`` are ``int64`` and line up with ``uniques``.
    """
    arr = np.asarray(arr).ravel()
    if arr.size == 0:
        return np.zeros(0, dtype=np.int64), arr[:0]
    try:
        uniq, first, inv = np.unique(arr, return_index=True, return_inverse=True)
    except (TypeError, ValueError):
        return None
    inv = np.asarray(inv).reshape(-1)
    if len(uniq) == 1:
        return np.zeros(arr.size, dtype=np.int64), uniq
    # np.unique returns lexicographic order; re-key by each value's first
    # occurrence so categories keep the order they appear in the data.
    order = np.argsort(first, kind="stable")
    remap = np.empty(len(order), dtype=np.int64)
    remap[order] = np.arange(len(order), dtype=np.int64)
    return remap[inv], uniq[order]
