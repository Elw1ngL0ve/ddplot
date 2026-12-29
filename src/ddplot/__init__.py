"""DDPlot — a from-scratch grammar-of-graphics plotting library.

Quick start::

    import ddplot as dp

    dp.chart(tips, x="total_bill", y="tip", color="day").points().save("tips.png")

Grammar API::

    dp.ggplot(tips, dp.aes(x="total_bill", y="tip")) + dp.geom_point()
"""

from __future__ import annotations

from ._api import (
    Chart,
    area,
    bar,
    benchplot,
    box,
    chart,
    density,
    ggplot,
    hist,
    line,
    pie,
    quick,
    render,
    save,
    ggsave,
    scatter,
)
from .coords import (
    CoordCartesian,
    CoordFixed,
    CoordFlip,
    CoordPolar,
    coord_cartesian,
    coord_fixed,
    coord_flip,
    coord_polar,
)
from .core.aes import Aes, aes, after_scale, after_stat
from .core.layer import Layer
from .core.plot import Plot
from .facets import FacetGrid, FacetNull, FacetWrap, facet_grid, facet_null, facet_wrap
from .geoms import (
    geom_area,
    geom_bar,
    geom_boxplot,
    geom_col,
    geom_density,
    geom_errorbar,
    geom_hex,
    geom_histogram,
    geom_hline,
    geom_image,
    geom_label,
    geom_line,
    geom_path,
    geom_point,
    geom_pointrange,
    geom_rect,
    geom_ribbon,
    geom_rule,
    geom_rug,
    geom_segment,
    geom_smooth,
    geom_step,
    geom_text,
    geom_tile,
    geom_violin,
    geom_vline,
)
from .scales import (
    AlphaScale,
    ColourContinuousScale,
    ColourDiscreteScale,
    ContinuousScale,
    DiscreteScale,
    Scale,
    SizeScale,
    TransformedContinuousScale,
    scale_x_ln,
    scale_x_log10,
    scale_x_log2,
    scale_x_reverse,
    scale_x_sqrt,
    scale_y_ln,
    scale_y_log10,
    scale_y_log2,
    scale_y_reverse,
    scale_y_sqrt,
)
from .theme import Theme, theme, theme_bw, theme_grey, theme_minimal, theme_void

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # entry points
    "chart", "ggplot", "Chart", "Plot", "Layer",
    # aesthetics
    "aes", "Aes", "after_stat", "after_scale",
    # one-liners
    "scatter", "line", "bar", "hist", "box", "density", "area", "pie", "quick",
    # rendering
    "render", "save", "ggsave", "benchplot",
    # geoms
    "geom_point", "geom_line", "geom_path", "geom_step", "geom_area",
    "geom_ribbon", "geom_bar", "geom_col", "geom_histogram", "geom_density",
    "geom_smooth", "geom_text", "geom_label", "geom_tile", "geom_rect",
    "geom_segment", "geom_rule", "geom_hline", "geom_vline", "geom_boxplot",
    "geom_violin", "geom_errorbar", "geom_pointrange", "geom_hex", "geom_image",
    "geom_rug",
    # scales
    "Scale", "ContinuousScale", "DiscreteScale", "ColourContinuousScale",
    "ColourDiscreteScale", "SizeScale", "AlphaScale", "TransformedContinuousScale",
    "scale_x_log10", "scale_y_log10", "scale_x_log2", "scale_y_log2",
    "scale_x_ln", "scale_y_ln", "scale_x_sqrt", "scale_y_sqrt",
    "scale_x_reverse", "scale_y_reverse",
    # facets / coords / theme
    "FacetNull", "FacetWrap", "FacetGrid", "facet_null", "facet_wrap", "facet_grid",
    "CoordCartesian", "CoordFlip", "coord_cartesian", "coord_flip",
    "CoordFixed", "CoordPolar", "coord_fixed", "coord_polar",
    "Theme", "theme", "theme_grey", "theme_minimal", "theme_bw", "theme_void",
]
