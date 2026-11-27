"""Backend tests: vector PDF output and the image geom across backends."""

from __future__ import annotations

import zlib

import numpy as np
import pytest

import ddplot as dp

try:  # dev-only dependency used to verify the PDF actually rasterises
    import pypdfium2 as pdfium
except Exception:  # pragma: no cover - optional
    pdfium = None

try:
    from PIL import Image
except Exception:  # pragma: no cover - optional
    Image = None


def _png_rgb(chart, dpi: float = 96.0):
    from io import BytesIO

    if Image is None:  # pragma: no cover
        pytest.skip("Pillow not installed")
    return np.asarray(Image.open(BytesIO(chart.to_png(dpi=dpi))).convert("RGB"), dtype=int)


def _data(n: int = 60, seed: int = 0):
    rng = np.random.default_rng(seed)
    return {"x": rng.normal(size=n), "y": rng.normal(size=n),
            "g": rng.choice(["a", "b"], n)}


def _content_streams(pdf: bytes) -> list[bytes]:
    out = []
    pos = 0
    while True:
        i = pdf.find(b"stream\n", pos)
        if i < 0:
            break
        start = i + 7
        end = pdf.find(b"\nendstream", start)
        if end < 0:
            break
        try:
            out.append(zlib.decompress(pdf[start:end]))
        except Exception:
            pass
        pos = end + 1
    return out


def test_pdf_is_vector_not_raster():
    """A plain scatter must not be embedded as a bitmap."""
    chart = dp.chart(_data(), x="x", y="y").points().title("vector")
    pdf = chart.to_pdf()
    assert pdf.startswith(b"%PDF-")
    assert b"%%EOF" in pdf
    assert b"/Subtype /Image" not in pdf, "plot should be emitted as paths"
    content = b"\n".join(_content_streams(pdf))
    assert b" re" in content and b" c" in content  # rects + marker curves


def test_pdf_text_is_glyph_paths():
    pdf = dp.chart(_data(), x="x", y="y").points().title("Hello PDF").to_pdf()
    content = b"\n".join(_content_streams(pdf))
    # text is converted to outlines: no font resource, but plenty of path ops
    assert b"/Font" not in pdf
    assert content.count(b" m\n") + content.count(b" m ") > 10


def test_pdf_alpha_uses_extgstate():
    pdf = dp.chart(_data(), x="x", y="y").points(alpha=0.4).to_pdf()
    assert b"/ExtGState" in pdf
    assert b"/ca 0.4" in pdf or b"/ca 0.40" in pdf


@pytest.mark.skipif(pdfium is None, reason="pypdfium2 not installed")
def test_pdf_rasterises_like_the_png_backend():
    chart = (dp.chart(_data(200), x="x", y="y", color="g").points().smooth()
             .title("compare").theme_minimal())
    pdf = chart.to_pdf()
    open("/tmp/ddplot_cmp.pdf", "wb").write(pdf)

    ref = _png_rgb(chart, dpi=96)
    doc = pdfium.PdfDocument("/tmp/ddplot_cmp.pdf")
    page = doc[0]
    page_w_pt, _page_h_pt = page.get_size()
    got = np.asarray(
        page.render(scale=ref.shape[1] / page_w_pt).to_pil().convert("RGB"), dtype=int
    )
    h = min(ref.shape[0], got.shape[0])
    w = min(ref.shape[1], got.shape[1])
    diff = np.abs(ref[:h, :w] - got[:h, :w]).max(axis=2)
    # antialiasing differs between rasterisers; the shapes must still agree
    assert diff.mean() < 12.0, f"mean diff {diff.mean():.1f}"
    assert (diff > 60).mean() < 0.05


@pytest.mark.skipif(pdfium is None, reason="pypdfium2 not installed")
@pytest.mark.skipif(pdfium is None, reason="pypdfium2 not installed")
def test_pdf_pages_parse():
    pdf = dp.chart(_data(), x="x", y="y").bars().to_pdf()
    assert len(pdfium.PdfDocument(pdf)) == 1


def _icon(size: int = 32) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size]
    r = np.sqrt((xx - size / 2) ** 2 + (yy - size / 2) ** 2)
    img = np.zeros((size, size, 4), np.uint8)
    img[r < size * 0.4] = (200, 30, 30, 255)
    return img


def test_image_geom_in_all_backends():
    icon = _icon()
    chart = (dp.chart(_data(), x="x", y="y")
             .points()
             .image(image=icon, x=0.0, y=0.0, width_frac=0.3)
             .title("icons"))

    # raster: red pixels appear near the middle
    arr = _png_rgb(chart, dpi=96)
    red = ((arr[:, :, 0] > 150) & (arr[:, :, 1] < 90) & (arr[:, :, 2] < 90)).sum()
    assert red > 200

    # svg: embedded PNG data URI
    svg = chart.to_svg()
    assert "data:image/png;base64," in svg

    # pdf: image xobject present
    pdf = chart.to_pdf()
    assert b"/Subtype /Image" in pdf


def test_image_geom_panel_background():
    bg = np.zeros((8, 8, 4), np.uint8)
    bg[:, :, 0] = 30
    bg[:, :, 1] = 120
    bg[:, :, 2] = 220
    bg[:, :, 3] = 255
    chart = dp.chart(_data(), x="x", y="y").points().image(image=bg)
    arr = _png_rgb(chart, dpi=72)
    blue = ((arr[:, :, 2] > 180) & (arr[:, :, 0] < 120)).mean()
    assert blue > 0.35  # most of the panel is the background image


def test_image_geom_per_row():
    icons = np.empty(60, dtype=object)
    for i in range(60):
        icons[i] = _icon(16)
    chart = dp.chart(_data(60), x="x", y="y").image(image=icons)
    arr = _png_rgb(chart, dpi=72)
    red = ((arr[:, :, 0] > 150) & (arr[:, :, 1] < 90) & (arr[:, :, 2] < 90)).sum()
    assert red > 500


def test_rug_geom_renders_all_backends():
    df = _data()
    plain = dp.chart(df, x="x", y="y")
    chart = plain.points().rug(sides="tblr", length=0.04)
    for ext in ("svg", "png", "pdf"):
        raw = chart.to_backend(ext) if hasattr(chart, "to_backend") else None
        assert raw is None or len(raw) > 0
    assert _png_rgb(plain.points(), dpi=72).shape == _png_rgb(chart, dpi=72).shape
    assert _png_rgb(plain.points(), dpi=72).tobytes() != _png_rgb(chart, dpi=72).tobytes()
    assert chart.to_svg().startswith("<svg")
    assert len(chart.to_pdf()) > 1000
