"""Minimal PNG encoder (stdlib ``zlib`` only)."""

from __future__ import annotations

import struct
import zlib

import numpy as np

__all__ = ["encode_png", "encode_png_rgba", "write_png"]


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def encode_png(rgb: np.ndarray, compression: int = 6) -> bytes:
    """Encode an ``(H, W, 3)`` uint8 array as PNG bytes."""
    arr = np.ascontiguousarray(rgb, dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError("expected an (H, W, 3) uint8 array")
    h, w, _ = arr.shape

    raw = np.zeros((h, 1 + w * 3), dtype=np.uint8)
    raw[:, 1:] = arr.reshape(h, w * 3)
    compressed = zlib.compress(raw.tobytes(), compression)

    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return signature + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")


def encode_png_rgba(rgba: np.ndarray, compression: int = 6) -> bytes:
    """Encode an ``(H, W, 4)`` uint8 array as a PNG with an alpha channel."""
    arr = np.ascontiguousarray(rgba, dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError("expected an (H, W, 4) uint8 array")
    h, w, _ = arr.shape

    raw = np.zeros((h, 1 + w * 4), dtype=np.uint8)
    raw[:, 1:] = arr.reshape(h, w * 4)
    compressed = zlib.compress(raw.tobytes(), compression)

    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return signature + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")


def write_png(path: str, rgb: np.ndarray, compression: int = 6) -> None:
    with open(path, "wb") as handle:
        handle.write(encode_png(rgb, compression))
