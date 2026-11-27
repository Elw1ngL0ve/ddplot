"""PDF backend — real vector output.

Everything in the scene is emitted as PDF path operators: rectangles, fills,
strokes and text-as-glyph-outlines.  No rasterisation is involved, so a PDF
stays crisp at any zoom level and stays small for sparse plots.

The whole page uses a single transformation ``[1 0 0 -1 0 H]`` so that scene
coordinates (inches, y growing downwards) can be written straight out.
"""

from __future__ import annotations

import zlib
from typing import Any

import numpy as np

from ..scene.nodes import Image, Markers, Polylines, Polygons, Rect, Rects, Scene, Texts
from ..text import glyph_contours, place_text

__all__ = ["PdfBackend"]

PT = 72.0
_KAPPA = 0.5522847498307936


def _n(value: float) -> str:
    """Format a PDF number compactly."""
    value = float(value)
    if value != value:  # NaN
        return "0"
    s = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _rgb(c) -> str:
    r, g, b = float(c[0]), float(c[1]), float(c[2])
    return f"{_n(r)} {_n(g)} {_n(b)}"


class _Writer:
    """Accumulates content-stream operators for one page."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.fill: tuple[float, float, float] | None = None
        self.stroke: tuple[float, float, float] | None = None
        self.linewidth: float | None = None
        self.gstate: str | None = None
        self.alphas: dict[int, float] = {}  # milli-alpha -> value
        self.images: list[np.ndarray] = []  # RGBA uint8 arrays
        self._stack: list[tuple] = []

    # -- graphics state -------------------------------------------------
    def set_fill(self, c) -> None:
        rgb = (float(c[0]), float(c[1]), float(c[2]))
        if rgb != self.fill:
            self.fill = rgb
            self.parts.append(f"{_rgb(rgb)} rg")

    def set_stroke(self, c) -> None:
        rgb = (float(c[0]), float(c[1]), float(c[2]))
        if rgb != self.stroke:
            self.stroke = rgb
            self.parts.append(f"{_rgb(rgb)} RG")

    def set_linewidth(self, w: float) -> None:
        if w != self.linewidth:
            self.linewidth = w
            self.parts.append(f"{_n(w)} w")

    def set_alpha(self, alpha: float) -> None:
        a = 1.0 if alpha >= 1.0 else float(alpha)
        if a < 0.0:
            a = 0.0
        if a == 1.0:
            name = "/GTr"
        else:
            key = int(round(a * 1000))
            self.alphas[key] = key / 1000.0
            name = f"/GSA{key}"
        if name != self.gstate:
            self.gstate = name
            self.parts.append(f"{name} gs")

    def push(self) -> None:
        self.parts.append("q")
        # PDF's q/Q save and restore the *whole* graphics state, so the cached
        # colour/width must be saved too — otherwise a clip pop would make us
        # skip a colour change that the interpreter has just undone.
        self._stack.append((self.fill, self.stroke, self.linewidth, self.gstate))

    def pop(self) -> None:
        self.parts.append("Q")
        if self._stack:
            self.fill, self.stroke, self.linewidth, self.gstate = self._stack.pop()

    def clip(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.parts.append(f"{_n(x0)} {_n(y0)} {_n(x1 - x0)} {_n(y1 - y0)} re W n")

    def out(self, s: str) -> None:
        self.parts.append(s)


class PdfBackend:
    name = "pdf"

    def __init__(self, dpi: float = 144.0, compress: bool = True):
        # ``dpi`` is accepted for API parity with the raster backends; vector
        # output has no resolution.
        self.dpi = float(dpi)
        self.compress = bool(compress)

    # ------------------------------------------------------------------
    def render(self, scene: Scene) -> bytes:
        return self.render_pages([scene])

    def render_pages(self, scenes: list[Scene]) -> bytes:
        if not scenes:
            scenes = [Scene(7.0, 7.0, (1.0, 1.0, 1.0))]
        writers = []
        for scene in scenes:
            w = _Writer()
            self._page(scene, w)
            writers.append((scene, w))
        return self._assemble(writers)

    # ------------------------------------------------------------------
    def _page(self, scene: Scene, w: _Writer) -> None:
        page_w = scene.width * PT
        page_h = scene.height * PT

        w.out("q")
        # scene inches -> PDF points, with y flipped (scene y grows downwards)
        w.out(f"{_n(PT)} 0 0 {_n(-PT)} 0 {_n(page_h)} cm")
        w.out(f"{_n(page_w)} {_n(page_h)} re W n")
        w.out(f"{_rgb(scene.background)} rg")
        w.out(f"0 0 {_n(page_w)} {_n(page_h)} re f")

        for element in scene.elements:
            clip = getattr(element, "clip", None)
            if clip is not None:
                w.push()
                w.clip(clip.x0, clip.y0, clip.x1, clip.y1)
            try:
                self._element(element, w)
            finally:
                if clip is not None:
                    w.pop()

        w.out("Q")

    # ------------------------------------------------------------------
    def _element(self, element: Any, w: _Writer) -> None:
        if isinstance(element, Rect):
            self._rect(element, w)
        elif isinstance(element, Rects):
            self._rects(element, w)
        elif isinstance(element, Markers):
            self._markers(element, w)
        elif isinstance(element, Polylines):
            self._polylines(element, w)
        elif isinstance(element, Polygons):
            self._polygons(element, w)
        elif isinstance(element, Texts):
            self._texts(element, w)
        elif isinstance(element, Image):
            self._image(element, w)

    # -- shapes ---------------------------------------------------------
    def _rect(self, el: Rect, w: _Writer) -> None:
        if el.fill is None and el.stroke is None:
            return
        x0, x1 = sorted((el.x0, el.x1))
        y0, y1 = sorted((el.y0, el.y1))
        wd, ht = x1 - x0, y1 - y0
        w.set_alpha(el.alpha)

        # Hairlines (grid lines, panel borders) become stroked paths so they
        # still show up when the rectangle itself is thinner than half a point.
        if ht * PT < 0.5 and el.fill is not None and el.stroke is None:
            w.set_stroke(el.fill)
            w.set_linewidth(max(ht, 0.5 / PT))
            w.out(f"{_n(x0)} {_n((y0 + y1) / 2)} m {_n(x1)} {_n((y0 + y1) / 2)} l S")
            return
        if wd * PT < 0.5 and el.fill is not None and el.stroke is None:
            w.set_stroke(el.fill)
            w.set_linewidth(max(wd, 0.5 / PT))
            w.out(f"{_n((x0 + x1) / 2)} {_n(y0)} m {_n((x0 + x1) / 2)} {_n(y1)} l S")
            return

        do_fill, do_stroke = el.fill is not None, el.stroke is not None
        if do_fill:
            w.set_fill(el.fill)
        if do_stroke:
            w.set_stroke(el.stroke)
            w.set_linewidth(max(el.linewidth, 0.001))
        w.out(f"{_n(x0)} {_n(y0)} {_n(wd)} {_n(ht)} re")
        w.out("B" if (do_fill and do_stroke) else ("f" if do_fill else "S"))

    def _rects(self, el: Rects, w: _Writer) -> None:
        fills = np.asarray(el.fill, dtype=float)
        alphas = np.asarray(el.alpha, dtype=float)
        x0 = np.minimum(el.x0, el.x1)
        y0 = np.minimum(el.y0, el.y1)
        wd = np.abs(np.asarray(el.x1) - np.asarray(el.x0))
        ht = np.abs(np.asarray(el.y1) - np.asarray(el.y0))
        parts = w.parts
        for i in range(len(x0)):
            if wd[i] <= 0 or ht[i] <= 0:
                continue
            w.set_alpha(float(alphas[i]))
            w.set_fill(fills[i])
            parts.append(f"{_n(x0[i])} {_n(y0[i])} {_n(wd[i])} {_n(ht[i])} re f")

    def _markers(self, el: Markers, w: _Writer) -> None:
        xs = np.asarray(el.x, dtype=float)
        ys = np.asarray(el.y, dtype=float)
        rs = np.maximum(np.asarray(el.diam, dtype=float) / 2.0, 0.0004)
        colours = np.asarray(el.colour, dtype=float)
        alphas = np.asarray(el.alpha, dtype=float)
        shape = el.shape
        parts = w.parts

        for i in range(len(xs)):
            shp = shape[i] if isinstance(shape, np.ndarray) else shape
            w.set_alpha(float(alphas[i]))
            w.set_fill(colours[i])
            x, y, r = float(xs[i]), float(ys[i]), float(rs[i])
            if shp in ("square", "s"):
                parts.append(f"{_n(x - r)} {_n(y - r)} {_n(2 * r)} {_n(2 * r)} re f")
            elif shp in ("triangle", "t"):
                parts.append(
                    f"{_n(x)} {_n(y - r)} m {_n(x + r)} {_n(y + r)} l "
                    f"{_n(x - r)} {_n(y + r)} l h f"
                )
            elif shp in ("diamond", "d"):
                parts.append(
                    f"{_n(x)} {_n(y - r)} m {_n(x + r)} {_n(y)} l "
                    f"{_n(x)} {_n(y + r)} l {_n(x - r)} {_n(y)} l h f"
                )
            else:
                k = r * _KAPPA
                parts.append(
                    f"{_n(x)} {_n(y - r)} m "
                    f"{_n(x + k)} {_n(y - r)} {_n(x + r)} {_n(y - k)} {_n(x + r)} {_n(y)} c "
                    f"{_n(x + r)} {_n(y + k)} {_n(x + k)} {_n(y + r)} {_n(x)} {_n(y + r)} c "
                    f"{_n(x - k)} {_n(y + r)} {_n(x - r)} {_n(y + k)} {_n(x - r)} {_n(y)} c "
                    f"{_n(x - r)} {_n(y - k)} {_n(x - k)} {_n(y - r)} {_n(x)} {_n(y - r)} c f"
                )

    def _polylines(self, el: Polylines, w: _Writer) -> None:
        w.set_stroke(el.colour)
        w.set_linewidth(max(el.width, 0.001))
        w.set_alpha(el.alpha)
        parts = w.parts
        for line in el.lines:
            line = np.asarray(line, dtype=float)
            if len(line) < 2:
                continue
            # drop consecutive duplicates: zero-length segments make PDF viewers
            # render joins oddly
            keep = np.ones(len(line), dtype=bool)
            keep[1:] = (np.diff(line[:, 0]) != 0) | (np.diff(line[:, 1]) != 0)
            line = line[keep]
            if len(line) < 2:
                continue
            seg = [f"{_n(line[0, 0])} {_n(line[0, 1])} m"]
            seg.extend(f"{_n(x)} {_n(y)} l" for x, y in line[1:])
            seg.append("S")
            parts.append(" ".join(seg))

    def _polygons(self, el: Polygons, w: _Writer) -> None:
        do_fill = el.fill is not None
        do_stroke = el.stroke is not None and el.linewidth > 0
        w.set_alpha(el.alpha)
        if do_fill:
            w.set_fill(el.fill)
        if do_stroke:
            w.set_stroke(el.stroke)
            w.set_linewidth(max(el.linewidth, 0.001))
        parts = w.parts
        op = "B" if (do_fill and do_stroke) else ("f" if do_fill else "S")
        for poly in el.polys:
            poly = np.asarray(poly, dtype=float)
            if len(poly) < 3:
                continue
            seg = [f"{_n(poly[0, 0])} {_n(poly[0, 1])} m"]
            seg.extend(f"{_n(x)} {_n(y)} l" for x, y in poly[1:])
            seg.append("h")
            parts.append(" ".join(seg))
            parts.append(op)

    def _texts(self, el: Texts, w: _Writer) -> None:
        for i, text in enumerate(el.text):
            if not text:
                continue
            glyphs, _ = place_text(
                str(text), float(el.x[i]), float(el.y[i]), el.size,
                bold=el.bold, hjust=el.hjust, vjust=el.vjust,
            )
            contours: list[np.ndarray] = []
            for ch, pen_x, baseline in glyphs:
                for contour in glyph_contours(ch, el.size, bold=el.bold, dpi=1.0):
                    c = np.asarray(contour, dtype=float)
                    c[:, 0] += pen_x
                    c[:, 1] += baseline
                    contours.append(c)
            if not contours:
                continue
            w.push()
            w.set_alpha(el.alpha)
            if el.angle:
                # rotate about the anchor: T(cx,cy) . R . T(-cx,-cy)
                cx, cy = float(el.x[i]), float(el.y[i])
                a = np.deg2rad(float(el.angle))
                ca, sa = np.cos(a), np.sin(a)
                w.out(f"1 0 0 1 {_n(-cx)} {_n(-cy)} cm")
                w.out(f"{_n(ca)} {_n(sa)} {_n(-sa)} {_n(ca)} {_n(cx)} {_n(cy)} cm")
            w.set_fill(el.colour)
            parts = w.parts
            for c in contours:
                parts.append(f"{_n(c[0, 0])} {_n(c[0, 1])} m")
                parts.extend(f"{_n(x)} {_n(y)} l" for x, y in c[1:])
                parts.append("h")
            parts.append("f")
            w.pop()

    def _image(self, el: Image, w: _Writer) -> None:
        x0, x1 = sorted((el.x0, el.x1))
        y0, y1 = sorted((el.y0, el.y1))
        if x1 <= x0 or y1 <= y0 or el.rgba is None:
            return
        w.set_alpha(el.alpha)
        idx = len(w.images)
        w.images.append(np.asarray(el.rgba))
        # The image unit square maps onto the target rectangle.  Because the
        # page CTM flips y, the image is flipped back here.
        w.out(
            f"q {_n(x1 - x0)} 0 0 {_n(-(y1 - y0))} {_n(x0)} {_n(y1)} cm "
            f"/Im{idx} Do Q"
        )

    # -- assembly -------------------------------------------------------
    def _assemble(self, writers: list[tuple[Scene, _Writer]]) -> bytes:
        objects: list[bytes] = []

        def add(obj: bytes) -> int:
            objects.append(obj)
            return len(objects)

        # 1. ExtGStates for every alpha used anywhere.
        gstate_num: dict[int, int] = {}
        all_alphas: set[int] = set()
        for _, w in writers:
            all_alphas.update(w.alphas)
        for key in sorted(all_alphas):
            value = key / 1000.0
            gstate_num[key] = add(
                b"<< /Type /ExtGState /ca %s /CA %s >>"
                % (f"{value:g}".encode("ascii"), f"{value:g}".encode("ascii"))
            )
        default_gs = add(b"<< /Type /ExtGState /ca 1 /CA 1 >>")

        # 2. Images first, so their object numbers are known when the page
        #    resources are written.
        image_nums: list[list[int]] = []
        for _, w in writers:
            nums = [_add_image(self, add, rgba) for rgba in w.images]
            image_nums.append(nums)

        # 3. Content streams and page objects.  The /Pages reference is patched
        #    once the page-tree object has been allocated (the reference is
        #    circular, so one of the two has to be fixed up afterwards).
        page_obj_nums: list[int] = []
        PARENT = b"/Parent 0 0 R"

        for (scene, w), nums in zip(writers, image_nums):
            gs_parts = [f"/GTr {default_gs} 0 R"]
            for key in sorted(w.alphas):
                gs_parts.append(f"/GSA{key} {gstate_num[key]} 0 R")

            content = "\n".join(w.parts).encode("latin-1", "replace")
            if self.compress:
                content = zlib.compress(content, 6)
                stream = (
                    b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
                    % (len(content), content)
                )
            else:
                stream = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content)
            content_num = add(stream)

            res = b"/ExtGState << " + " ".join(gs_parts).encode("ascii") + b" >>"
            if nums:
                xobj = b" /XObject << " + b" ".join(
                    f"/Im{i} {n} 0 R".encode("ascii") for i, n in enumerate(nums)
                ) + b" >>"
                res += xobj

            page_w = scene.width * PT
            page_h = scene.height * PT
            page_num = add(
                b"<< /Type /Page " + PARENT
                + b" /MediaBox [0 0 %s %s] /Resources << %s >> /Contents %d 0 R >>"
                % (
                    f"{page_w:g}".encode(),
                    f"{page_h:g}".encode(),
                    res,
                    content_num,
                )
            )
            page_obj_nums.append(page_num)

        pages_obj = add(
            b"<< /Type /Pages /Kids [%s] /Count %d >>"
            % (b" ".join(b"%d 0 R" % n for n in page_obj_nums), len(page_obj_nums))
        )
        patch = b"/Parent %d 0 R" % pages_obj
        for num in page_obj_nums:
            idx = num - 1
            objects[idx] = objects[idx].replace(PARENT, patch, 1)
        catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)

        # 4. Serialise.
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for i, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
        xref_pos = len(out)
        out += b"xref\n0 %d\n" % (len(objects) + 1)
        out += b"0000000000 65535 f \n"
        for i in range(1, len(objects) + 1):
            out += b"%010d 00000 n \n" % offsets[i]
        out += b"trailer\n<< /Size %d /Root %d 0 R >>\n" % (len(objects) + 1, catalog)
        out += b"startxref\n%d\n%%%%EOF\n" % xref_pos
        return bytes(out)


def _add_image(backend: PdfBackend, add, rgba: np.ndarray) -> int:
    """Embed an RGBA array as a FlateDecode image XObject (PNG-style rows)."""
    arr = np.asarray(rgba)
    if arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype(np.uint8)
    if arr.ndim == 2:
        arr = np.dstack([arr, arr, arr])
    if arr.ndim != 3 or arr.shape[2] not in (3, 4):
        raise ValueError("image must be HxWx3 or HxWx4")
    h, w = arr.shape[:2]
    has_alpha = arr.shape[2] == 4

    smask = b""
    if has_alpha:
        alpha = np.ascontiguousarray(arr[:, :, 3])
        arows = b"".join(b"\x00" + alpha[i].tobytes() for i in range(h))
        acomp = zlib.compress(arows, 6)
        aparms = b"/DecodeParms << /Predictor 15 /Colors 1 /BitsPerComponent 8 /Columns %d >>" % w
        anum = add(
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode %s "
            b"/Length %d >>\nstream\n%s\nendstream"
            % (w, h, aparms, len(acomp), acomp)
        )
        smask = b" /SMask %d 0 R" % anum

    rgb = np.ascontiguousarray(arr[:, :, :3])
    rows = b"".join(b"\x00" + rgb[i].tobytes() for i in range(h))
    comp = zlib.compress(rows, 6)
    parms = b"/DecodeParms << /Predictor 15 /Colors 3 /BitsPerComponent 8 /Columns %d >>" % w
    num = add(
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode %s%s "
        b"/Interpolate true /Length %d >>\nstream\n%s\nendstream"
        % (w, h, parms, smask, len(comp), comp)
    )
    return num
