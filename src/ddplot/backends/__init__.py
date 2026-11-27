"""Backend registration."""

from __future__ import annotations

from .base import Backend, available_backends, get_backend, register_backend
from .raster import RasterBackend
from .svg import SvgBackend
from .html import HtmlBackend
from .pdf import PdfBackend

register_backend("svg", SvgBackend)
register_backend("raster", RasterBackend)
register_backend("png", RasterBackend)
register_backend("html", HtmlBackend)
register_backend("pdf", PdfBackend)

__all__ = ["Backend", "get_backend", "register_backend", "available_backends", "SvgBackend", "RasterBackend", "HtmlBackend", "PdfBackend"]
