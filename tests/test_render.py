"""End-to-end rendering tests for the SVG and raster backends."""

from __future__ import annotations

import struct
import zlib

import numpy as np

import ddplot as dp


def _chart():
    rng = np.random.default_rng(3)
    df = {"x": rng.normal(size=40), "y": rng.normal(size=40), "g": rng.choice(["a", "b"], 40)}
    return dp.chart(df, x="x", y="y", color="g").points().title("test")


def test_svg_structure():
    svg = _chart().to_svg()
    assert svg.startswith("<svg")
    assert svg.rstrip().endswith("</svg>")
    assert "<path" in svg  # text converted to outlines
    assert "clipPath" in svg


def test_png_is_valid():
    raw = _chart().to_png(dpi=72)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    # parse IHDR
    width, height = struct.unpack(">II", raw[16:24])
    assert width > 0 and height > 0


def test_png_pixels_are_not_blank():
    raw = _chart().to_png(dpi=72)
    pos = 8
    idat = b""
    width = height = 0
    while pos < len(raw):
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        tag = raw[pos + 4:pos + 8]
        chunk = raw[pos + 8:pos + 8 + length]
        if tag == b"IHDR":
            width, height = struct.unpack(">II", chunk[:8])
        elif tag == b"IDAT":
            idat += chunk
        pos += 12 + length
    pixels = np.frombuffer(zlib.decompress(idat), np.uint8).reshape(height, 1 + width * 3)[:, 1:]
    assert pixels.min() < 250  # something was drawn


def test_backend_parity_sizes():
    chart = _chart()
    svg = chart.to_svg()
    png = chart.to_png(dpi=96)
    assert len(svg) > 1000
    assert len(png) > 1000
