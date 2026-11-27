# ggplot2 4.0.4 — Source Architecture & DDPlot Implementation Blueprint

Source analysed: `reference/ggplot2-4.0.4-source/` (CRAN tarball `ggplot2_4.0.4.tar.gz`, packaged 2026-11-11).
206 R files, ~48,000 lines of R, 227 `.Rd` help files, 130 test files, 5 Quarto vignettes.

## Headline findings

1. **ggplot2 4.0.4 is a hybrid OO codebase.** User-facing plot data structures are **S7** classes (`class_ggplot`, `class_ggplot_built`, `class_mapping`, `class_theme`, `class_labels`, theme elements). The entire *extension* system (Geom / Stat / Scale / Facet / Coord / Position / Guide / Layer / Layout) is still **ggproto** (environment-based prototype objects with lazy `super`).
2. `ggplot_build()` and `ggplot_gtable()` are **S7 generics**; `ggplot_add()` is a vestigial S3 generic wrapping the S7 `update_ggplot()` generic.
3. **ggplot2 never draws to a device itself.** It emits **grid grobs** arranged in a **gtable**, then calls `grid.draw(gtable)`.
4. **The single most important thing to copy is the stage ordering inside `build_ggplot()`** (§3). Most incompatibilities in reimplementations come from running `after_stat` / `after_scale` or scale training at the wrong point, or from sharing mutable scale objects between plots.

---

## 1. Source tree

| Path | Contents |
|---|---|
| `R/` | 206 `.R` files. Load order is the `Collate:` field of `DESCRIPTION` (lines 51–114). Grouped as `geom-*.R`, `stat-*.R`, `scale-*.R` / `scales-.R`, `facet-*.R`, `coord-*.R`, `position-*.R`, `guide-*.R` / `guides-*.R`, `theme*.R`, plus core `ggproto.R`, `all-classes.R`, `plot.R`, `plot-construction.R`, `plot-build.R`, `layer.R`, `layout.R`, `aes*.R`, `utilities-*.R`. |
| `man/` | 227 generated `.Rd` docs (one per exported function/class). |
| `tests/` | `testthat.R`, `tests/testthat/` (130 test files), `tests/testthat/_snaps/` (visual snapshots). |
| `data/` | 11 lazy-loaded datasets (`diamonds`, `mpg`, `economics`, `txhousing`, …). |
| `inst/doc/` | Built vignettes in `.qmd` / `.R` / `.html` form: `extending-ggplot2`, `ggplot2`, `ggplot2-in-packages`, `ggplot2-specs`, `profiling`. |
| `vignettes/` | 5 Quarto sources. **`extending-ggplot2.qmd` (~55 KB) is the authoritative extension guide.** |
| Root | `DESCRIPTION`, `NAMESPACE` (643 exports), `NEWS.md` (152 KB), `README.md`, `LICENSE`. |

**Imports** (`DESCRIPTION` lines 35–37): `cli`, `grDevices`, `grid`, `gtable (>= 0.3.6)`, `isoband`, `lifecycle`, `rlang`, `S7`, `scales (>= 1.4.0)`, `stats`, `vctrs`, `withr`.
Note: `farver` is *not* used; alpha comes from `scales::alpha`. `isoband` only appears in `R/stat-contour.R`.

---

## 2. Plot lifecycle

### 2.1 Construction

`ggplot()` — `R/plot.R:106` (S3 generic), `ggplot.default()` at :116:

```r
p <- class_ggplot(data = data, mapping = mapping, plot_env = environment)
class(p) <- c(class(p), "gg")   # keep S3 `+` fallback
set_last_plot(p)
```

`class_ggplot` (`R/all-classes.R:331`) properties:
`data, layers, scales, guides, mapping, theme, coordinates, facet, layout, labels, meta, plot_env`.
Defaults: `scales_list()`, `guides_list()`, `coord_cartesian(default = TRUE)`, `facet_null()`, `ggproto(NULL, Layout)`, `theme()`, `labs()`.

`geom_*()` / `stat_*()` → `layer()` (`R/layer.R:99`): validates subclasses, splits params into `aes_params` / `geom_params` / `stat_params`, returns a `LayerInstance` ggproto holding `constructor, geom, geom_params, stat, stat_params, data, mapping, aes_params, position, inherit.aes, show.legend, name, layout`.

`+` — S7 method `R/plot-construction.R:69` → `add_ggplot()` (:101) → `plot_clone()` (`R/plot.R:149`, clones the scales list because ggproto is reference-semantics) → `ggplot_add()` S3 (:251) → S7 generic `update_ggplot()` (:145). Its methods:

| Added object | Effect |
|---|---|
| `data.frame` | set `data` (:181) |
| `class_scale` | `plot@scales$add(object)` (:184) |
| `class_labels` | `update_labels()` (:190) |
| `class_guides` | clone Guides and `$add()` (:193) |
| `class_mapping` | merge defaults with `plot@mapping` (:202) |
| `class_theme` | `add_theme()` (:207) |
| `class_coord` / `class_facet` | replace property (:212 / :223) |
| `class_layer` | append to `plot@layers`, de-duplicated names via `new_layer_names()` (:226 / :260) |
| `list` | recursively add each element (:233) |

### 2.2 Print → draw

`S7::method(print, class_ggplot)` in `R/plot.R:202`:

```r
if (newpage) grid.newpage()
data   <- ggplot_build(x)
gtable <- ggplot_gtable(data)
grid.draw(gtable)
```

`benchplot()` (`R/bench.R:15`) confirms four phases: **construct → `ggplot_build` → `ggplot_gtable` → `grid.draw`**.

### 2.3 `ggplot_build()` — the 19-stage data pipeline

Generic at `R/plot-build.R:28`; implementation `build_ggplot()` at :43 (S7 method). Calls `plot_clone()`, injects `geom_blank()` if no layers, then:

| # | Stage | Code |
|---|---|---|
| 1 | `Layer$layer_data(plot@data)` | `R/layer.R:451` |
| 2 | `Layer$setup_layer(d, plot)` → computed mapping | `R/layer.R:487` |
| 3 | `create_layout(facet, coord, layout)`; `layout$setup(data, plot@data, env)` → `Facet$setup_params/setup_data/compute_layout`, `Coord$setup_params/setup_data/setup_layout`, `Facet$map_data` | `R/layout.R:9,114` |
| 4 | `Layer$compute_aesthetics(d, plot)` (eval + `add_group`); `setup_plot_labels`; `ScalesList$add_defaults` | `R/layer.R:529` |
| 5 | `scales$transform_df` | `R/scales-.R:85` |
| 6 | `layout$train_position(x, y)`; `layout$map_position(data)` | `R/layout.R` |
| 7 | `Layer$compute_statistic` → `Stat$setup_params → setup_data → compute_layer → compute_panel → compute_group` | `R/layer.R:612` |
| 8 | `Layer$map_statistic` (`after_stat`); `scales$add_missing(c("x","y"))` | `R/layer.R:646` |
| 9 | `Layer$compute_geom_1` (`Geom$setup_params/setup_data`) | `R/layer.R:711` |
| 10 | `Layer$compute_position` | `R/layer.R:744` |
| 11 | `.ignore_data`; `layout$reset_scales`; `train_position`; `setup_panel_params` (`Coord` → `ViewScale`); `map_position`; `.expose_data` | `R/layout.R:273` |
| 12 | `layout$setup_panel_guides(...)` (axes) | `R/layout.R:324` |
| 13 | `plot@theme <- plot_theme(plot)` | `R/theme.R:659` |
| 14 | non-position scales `$set_palettes(theme)`, `$train_df`, `plot@guides$build(...)`, `npscales$map_df(data)` | `R/guides-.R:277` |
| 15 | `Layer$compute_geom_2` (`Geom$use_defaults`, `after_scale`) | `R/layer.R:776` |
| 16 | `Layer$finish_statistics` (`Stat$finish_layer`) | `R/layer.R:813` |
| 17 | `layout$finish_data` (`Facet$finish_data`) | `R/layout.R:366` |
| 18 | `plot@labels$alt <- get_alt_text(plot)` | — |
| 19 | `class_ggplot_built(data, layout, plot)` | `R/all-classes.R:400` |

The authored data-flow diagram lives as roxygen docs in `R/layer.R:251–373`. `by_layer()` (`R/plot-build.R:320`) wraps each layer step with contextual error messages.

### 2.4 `ggplot_gtable()` — render phase

Generic `R/plot-build.R:200`, S7 method for `class_ggplot_built` at :206:

1. `Layer$draw_geom(d, layout)` (`R/layer.R:838`) → `Geom$handle_na → draw_layer → draw_panel → draw_group` → geom grobs.
2. `layout$render(geom_grobs, data, theme, labels)` (`R/layout.R:401`) → `Facet$draw_panel_content` → `Coord$draw_panel` (bg + layers + fg + clipped viewport) → `Facet$draw_panels` → `init_gtable()` (`gtable_matrix`) → `attach_axes`, `attach_strips`, `set_panel_size` → `render_labels`, `Facet$draw_labels`.
3. `plot@guides$assemble(theme)` (`R/guides-.R:474`) → `table_add_legends()` (`R/plot-build.R:455`).
4. Title / subtitle / caption via `element_render()`; tag via `table_add_tag()` (:340).
5. `gtable_add_padding(plot_margin)`; plot.background grob at `z = -Inf`.
6. `attr(plot_table, "alt-label") <- plot@labels$alt`.

`ggplotGrob(x)` (:312) = `ggplot_gtable(ggplot_build(x))`.

---

## 3. The ggproto object system

### 3.1 Implementation (`R/ggproto.R`)

- `ggproto(_class, _inherit, ...)` (:67) creates `new.env(parent = emptyenv())`, stores members via `list2env`, and stores `_inherit` **as an expression in a `super` closure** (`substitute(_inherit)` + `parent.frame()`), so cross-package inheritance resolves lazily.
- `fetch_ggproto(x, name)` (:120) walks `super()` recursively (NULL vs missing distinguished).
- `` $.ggproto `` (:164) returns fields directly; functions are wrapped by `make_proto_method()` (:183) which injects `self` if the formals contain it (so `GeomPoint$draw_panel(data, panel_params, coord)` works).
- `ggproto_parent(Parent, self)` (:104) + custom `$` handler (:174) = `super()` equivalent.
- `ggproto_formals()` feeds `Geom$parameters()` / `Stat$parameters()` to infer accepted params from method signatures.
- **ggprotos are environments → modify-in-place.** Hence `plot_clone()`, `ScalesList$clone()`, `Scale$clone()` before training.
- `R/aaa-.R` is roxygen docs; `R/all-classes.R:73–160` registers ggproto classes as S7 `new_S3_class("Geom")` etc. for dispatch.

### 3.2 Class inventory

**Base chaperones (not for extension):** `Layer` (`R/layer.R:381`), `LayerSf` (`layer-sf.R:38`), `Layout` (`layout.R:48`), `ScalesList` (`scales-.R:9`), `Guides` (`guides-.R:121`), `ViewScale` (`scale-view.R:93`), `AxisSecondary` (`axis-secondary.R:160`).

**Geom tree** — `Geom` (`R/geom-.R:77`). Fields: `required_aes, non_missing_aes, optional_aes, default_aes, rename_size, extra_params="na.rm", draw_key`. Methods: `setup_params, setup_data, use_defaults, handle_na, draw_layer, draw_panel, draw_group, parameters(), aesthetics()`.
Children: `GeomBlank`, `GeomPoint`, `GeomPath`→{`GeomLine`, `GeomStep`, `GeomFunction`, `GeomDensity2d`, `GeomContour`}, `GeomPolygon`→{`GeomBin2d`, `GeomMap`, `GeomDensity2dFilled`, `GeomContourFilled`}, `GeomTile`, `GeomRect`, `GeomRaster`, `GeomBar`→`GeomCol`, `GeomBoxplot`, `GeomCrossbar`, `GeomErrorbar`/`h`, `GeomLinerange`, `GeomPointrange`, `GeomRibbon`→`GeomArea`, `GeomSegment`, `GeomCurve`, `GeomText`→`GeomLabel`, `GeomRug`, `GeomHex`, `GeomQuantile`, `GeomDotplot`, `GeomViolin`, `GeomSpoke`, `GeomSmooth`, `GeomAbline`, `GeomHline`, `GeomVline`, `GeomSf`, `GeomCustomAnn`, `GeomLogticks`, `GeomRasterAnn`.

**Stat tree** — `Stat` (`R/stat-.R:74`): `required_aes, non_missing_aes, dropped_aes, default_aes, extra_params, retransform`; methods `setup_params, setup_data, compute_layer, compute_panel, compute_group (abstract), finish_layer, parameters(), aesthetics()`.
Children: `StatIdentity`, `StatManual`, `StatConnect`, `StatAlign`, `StatBin`→{`StatBin2d`, `StatBinhex`}, `StatCount`, `StatDensity`/`2d`/`2dFilled`, `StatBindot`, `StatBoxplot`, `StatContour`/`Filled`, `StatEcdf`, `StatEllipse`, `StatFunction`, `StatQq`/`QqLine`, `StatQuantile`, `StatSmooth`, `StatSum`, `StatSummary`/`2d`/`Bin`/`Hex`, `StatUnique`, `StatYdensity`, `StatSf`/`SfCoordinates`.

**Scale tree** — `Scale` (`R/scale-.R:461`): `range, aesthetics, palette, limits, breaks, labels, guide, position, na.value, expand`; methods `transform_df/transform, train_df/train, map_df/map, rescale, get_limits, dimension, get_breaks/get_breaks_minor, get_labels, break_info, make_title, axis_order, clone, reset, is_empty, is_discrete`.
Subclasses: `ScaleContinuous` (:1014, `trans, oob, rescaler, minor_breaks, n.breaks`) → `ScaleContinuousPosition` (`scale-continuous.R:138`), `ScaleContinuousDate`/`Datetime` (`scale-date.R:381,434`), `ScaleContinuousIdentity`; `ScaleDiscrete` (:1267) → `ScaleDiscretePosition` (`scale-discrete-.R:118`), `ScaleDiscreteIdentity`; `ScaleBinned` (:1492) → `ScaleBinnedPosition`.

**Facet tree** — `Facet` (`R/facet-.R:66`) → `FacetNull` (`facet-null.R:26`), `FacetGrid` (`facet-grid-.R:241`), `FacetWrap` (`facet-wrap.R:235`).

**Coord tree** — `Coord` (`R/coord-.R:73`: `default, clip, reverse`; `setup_params/setup_data/setup_layout, modify_scales, setup_panel_params, setup/train_panel_guides, transform, distance, range, backtransform_range, draw_panel, render_fg/render_bg, render_axis_h/v, labels, aspect`) → `CoordCartesian` (`coord-cartesian-.R:98`) → {`CoordFixed`, `CoordFlip`, `CoordQuickmap`, `CoordSf`}; direct children `CoordPolar`, `CoordMap`, `CoordRadial`, `CoordTransform`→`CoordTrans`.

**Position tree** — `Position` (`R/position-.R:66`) → `Identity`, `Stack`→`Fill` (`position-stack.R:147,253`), `Dodge`→`Dodge2`, `Jitter`, `Jitterdodge`, `Nudge`.

**Guide tree** — `Guide` (`R/guide-.R:160`: `params, available_aes, elements, hashables`) → `GuideLegend`, `GuideBins`, `GuideColourbar`, `GuideColoursteps`, `GuideAxis`→{`Logticks`, `Stack`, `Theta`}, `GuideCustom`, `GuideNone`, `GuideOld`.

**S7 (not ggproto)** in `R/all-classes.R`: `class_gg` (abstract), `class_ggplot` (:331), `class_ggplot_built` (:400), `class_mapping` (:294), `class_theme` (:225), `class_labels` (:258). Theme elements in `R/theme-elements.R`: abstract `element`, `element_blank`, `element_rect`, `element_line`, `element_polygon`, `element_point`, `element_geom`; plus S3 `margin`, `rel`, `waiver`, `zeroGrob`, `derive`.

---

## 4. Layers

`layer()` stores `geom`, `stat`, `position`, raw `geom_params` / `stat_params`, `data`, `mapping`, `aes_params` (fixed aesthetics), `inherit.aes`, `show.legend`, `name`, `layout`, `constructor` call. Params are classified against `geom$parameters(TRUE)`, `stat$parameters(TRUE)`, `geom$aesthetics()`, `position$aesthetics()`; unknown names warn. `key_glyph` overrides the geom's `draw_key` via `set_draw_key()` (:938). `Layer` is explicitly a chaperone, *not* extensible (docs :223–241).

State fields populated during build: `computed_stat_params`, `computed_geom_params`, `computed_mapping`.

**Delayed evaluation:** `map_statistic()` detects `is_calculated_aes` / `is_staged_aes`, back-transforms via `scales$backtransform_df`, evaluates with `mask = list(stage = stage_calculated)` so `after_stat()` returns its inner expression, adds needed scales, re-transforms if `stat$retransform`. `Geom$use_defaults()` (`R/geom-.R:197`) does the same for `after_scale()` with `stage_scaled`, after default aesthetics and `from_theme()` values, before fixed params override mappings. Marker functions `after_stat`, `after_scale`, `stage`, `stage_calculated`, `stage_scaled`, `from_theme` are in `R/aes-evaluation.R:195–226`.

Layers combine only by appending to `plot@layers`; there is no layer "merge" except legend-key merging in guides.

---

## 5. Scales and guides

`ScalesList` (`R/scales-.R:9`) holds `scales` and provides `find, add` (replaces a scale for the same aesthetic with a message), `clone, non_position_scales, get_scales, train_df, map_df, transform_df, backtransform_df, add_defaults` (→ `find_scale(aes, column, env)`), `add_missing, set_palettes` (theme element `palette.<aes>.<discrete|continuous>` else `fallback_palette`).

Constructors `continuous_scale()` (`scale-.R:106`), `discrete_scale()` (:217), `binned_scale()` (:313) create `ggproto(NULL, super, ...)` where `super` is overridable — the documented extension point. Wrappers: `scale-colour.R`, `scale-alpha.R`, `scale-size.R`, `scale-linewidth.R`, `scale-linetype.R`, `scale-shape.R`, `scale-gradient.R`, `scale-brewer.R`, `scale-viridis.R`, `scale-manual.R`, `scale-identity.R`, `scale-date.R`, `scale-expansion.R`, `scale-view.R`. Transforms come from the **scales** package; `scale_type()` / `find_scale()` (`R/scale-type.R:1,62`) dispatch defaults by vector class (`discrete`, `continuous`, `date`, `datetime`, `identity`, …) to `scale_<aes>_<type>()` found via `find_global()` (plot_env first).

Flow: `Scale$transform_df` (before stats) → `Layout$train_position` → `Layout$map_position` → `ScalesList$train_df`/`map_df` (after position/stats) → `Coord$setup_panel_params` builds `ViewScale` objects (`R/scale-view.R:93`, `view_scales_from_scale()` in `coord-cartesian-.R:175`) for final ranges, breaks, rescale to [0,1].

**Guides** `Guides$build()` (`R/guides-.R:277`, pipeline documented :254–275): `setup()` (:331, resolve guide per scale aesthetic via plot `guides()` > `Scale$guide` > default; `validate_guide()` :915) → `train()` (:390: `extract_key`, `extract_decor`, `extract_params`, hash) → `merge()` (:410, group by `order`+`hash`) → `process_layers()` (:449). `Guides$assemble()` (:474) → `draw()` (:571) → `Guide$draw()` (`R/guide-.R:500`: title/ticks/labels/decor grobs, measure, arrange, gtable) → `package_box()` (:592); grouped by theme `legend.position` into `top/right/bottom/left/inside`, inserted by `table_add_legends()`.
Axes are separate: `Coord$setup_panel_guides()` / `train_panel_guides()` (`coord-.R:261,332`) using `guide_axis()`, rendered by `Coord$render_axis_h/v()` via `panel_guides_grob()` (`coord-cartesian-.R:191`).

---

## 6. Aesthetics

`aes()` (`R/aes.R:93`) uses tidy evaluation (`arg_enquos`, `enquos`), standardises names (`col→colour`, `pch→shape`, `cex→size`, `lty→linetype`, `lwd→linewidth`, … from `ggplot_global$base_to_ggplot` in `R/ggplot-global.R:34`), returns `class_mapping` whose elements are quosures or constants.

`eval_aesthetics()` (`R/aes-evaluation.R:349`) evaluates with `rlang::eval_tidy(data = layer_data, env = child_env(base_env()))`, supporting `.data[[...]]`; a `mask` rewrites function calls (`stage` → `stage_calculated` / `stage_scaled`) via `substitute_aes()` / `mask_function()`. Detection helpers `is_calculated_aes`, `is_scaled_aes`, `is_staged_aes`, `is_themed_aes` (:234–290). Global aesthetic tables `x_aes`, `y_aes`, `.all_aesthetics` in `R/ggplot-global.R`.

`Layer$compute_aesthetics()` drops set/calculated/modifiers/themed aesthetics, evaluates the rest, checks lengths, appends `PANEL`, infers `group` via `add_group()`.

---

## 7. Facets and coords

`Layout` (`R/layout.R:48`) coordinates facet + coord + per-panel scales. Core structure: a data frame with one row per panel — `PANEL, ROW, COL, SCALE_X, SCALE_Y`, plus `COORD` (added by `Coord$setup_layout()` at `coord-.R:170` to cache panel params per unique x/y scale pair).

`Facet$compute_layout()`: `FacetNull`, `FacetGrid` (`facet-grid-.R:244`: `combine_vars → df.grid → id()` → free scales per row/column), `FacetWrap` (`facet-wrap.R:238`: `wrap_dims`, `wrap_layout`).

Build-time: `Layout$setup_panel_params()` (:273) calls `Coord$setup_panel_params(scale_x, scale_y)` once per unique COORD; `Layout$setup_panel_guides()` (:324) sets up/trains axes.
Render-time `Layout$render()` (:401) as listed in §2.4.

**Coord transforms are applied at draw time**: geoms call `coord$transform(data, panel_params)` (`CoordCartesian$transform` at `coord-cartesian-.R:128` uses `ViewScale$rescale`/`reverse` + `squish_infinite`) or `coord_munch()` (`R/coord-munch.R:15`) which uses `Coord$distance()` + `transform()` to interpolate paths/polygons for non-linear coords. `CoordPolar`/`Radial`/`Map` override `transform`, `render_bg`, axes; `CoordTransform` applies arbitrary scales-package transforms. Secondary axes: `AxisSecondary`.

---

## 8. Positions

`Position` (`R/position-.R:66`): `required_aes, default_aes`; methods `use_defaults, setup_params, setup_data, compute_layer` (splits by PANEL, gets scales), `compute_panel` (abstract). `Layer$compute_position()` calls `use_defaults → setup_params → setup_data → compute_layer`.
Implementations: `PositionStack` (`position-stack.R:147`, helper `pos_stack()` :223, `PositionFill` :253 with orientation support and `collide()` from `position-collide.R`), `PositionDodge` (`position-dodge.R:104`, `pos_dodge()` :183), `PositionDodge2`, `PositionJitter`, `PositionJitterdodge`, `PositionNudge`, `PositionIdentity`.

---

## 9. Themes

Theme elements are **S7 classes** (`R/theme-elements.R`): abstract `element` (:86), `element_blank` (:94), `element_rect` (:134), `element_line` (:175), `element_text` (:226), `element_polygon` (:270), `element_point` (:290), `element_geom` (:314); shared property prototypes in `element_props` (:106).

- `theme()` constructor `R/theme.R:341`; `class_theme` `R/all-classes.R:225`.
- Inheritance declared by `.element_tree` (`R/theme-elements.R:825`, built with `el_def()` :796; e.g. `axis.text.x.bottom = el_def(element_text, "axis.text.x")`). `get_element_tree()` :740, `register_theme_elements()` :692, `reset_theme_settings()` :714 allow extension.
- `plot_theme()` (`R/theme.R:659`) merges plot theme + current theme + defaults; `complete_theme()` :647; `add_theme()` :700 uses S7 `merge_element()` :872 (`NULL` props inherit; `element_blank` short-circuits).
- `calc_element()` (:760) recursively resolves inheritance with `inherit.blank` and `Reduce(combine_elements, …)` (:948 handles `rel` units).
- Rendering: `element_render(theme, name, ...)` (`theme-elements.R:476`) = `calc_element` + `element_grob` (:499): `element_blank→zeroGrob`, `element_rect→grid::rectGrob`, `element_text→titleGrob` (`R/margins.R:88`), `element_line→polylineGrob` (arrows), `element_polygon→pathGrob`, `element_point→pointsGrob`. Unit conversion `gg_par()` (`R/utilities-grid.R:28`), `.pt = 72.27/25.4`, `.stroke = 96/25.4` (`R/geom-.R:512`).
- Complete themes in `R/theme-defaults.R` (grey, bw, linedraw, light, dark, minimal, classic, void, test); current theme state in `R/theme-current.R`.

---

## 10. Rendering layer

ggplot2 emits grid grobs arranged in a gtable; `grid.draw()` handles the device.

- Grobs: `pointsGrob` (`geom-point.R:18`), `polylineGrob`/`segmentsGrob` (`geom-path.R:35`), `pathGrob`, `polygonGrob`, `rectGrob`, `rasterGrob`, `titleGrob`, `gTree`, `gList`, `viewport(clip=)` (`coord-.R:497`), `zeroGrob()` (`grob-null.R:5`), `absoluteGrob`.
- gtable assembly: `Facet$init_gtable()` uses `gtable_matrix()` + `gtable_add_col_space/row_space`; `seam_table()` (`facet-grid-.R:436`), `weave_axes()` (`facet-wrap.R:526`); `table_add_legends()` / `table_add_tag()` / `gtable_add_padding` in `plot-build.R:340–532`.
- `element_grob()` methods build non-data grobs; legend keys via `draw_key_*()` in `R/legend-draw.R` (17 functions), set per geom via `Geom$draw_key` and `layer(key_glyph=)`.
- `ggsave()` in `R/save.R`; namespace setup in `R/ggplot2-package.R`, `R/zzz.R`.

---

## 11. Extension points (from `vignettes/extending-ggplot2.qmd`)

1. **New stat**: `ggproto("StatXxx", Stat, required_aes, default_aes, compute_group = function(data, scales, ...))` + constructor calling `layer(stat = StatXxx, geom = "point", position = "identity", params = list(...))`. Use `after_stat()`-compatible computed column names.
2. **New geom**: subclass `Geom`, define `default_aes` (often `from_theme()`), `draw_panel(data, panel_params, coord, ...)` (or `draw_group`), call `coord$transform`/`coord_munch`, return a grob via `ggname()`, plus `draw_key`.
3. **New scale**: `continuous_scale()/discrete_scale()/binned_scale(..., super = YourScale)` with a palette; optionally add a `scale_type()` method for new data types.
4. **New position/coord/facet/guide**: subclass base, override the small documented method set.
5. **New theme elements**: `register_theme_elements(...)` with `el_def()` in `.onLoad()`.
6. **Arbitrary additions**: define an S7 `update_ggplot` method (docs `plot-construction.R:109–138`).

---

## 12. DDPlot — Python architecture mapping

| R concept | Python abstraction |
|---|---|
| ggproto + `self` injection / `ggproto_parent` | Plain Python classes with explicit `self`; `super()` replaces `ggproto_parent`; class attributes for defaults. **Keep clone-before-train semantics** — scales/facets are mutated during build. |
| S7 `class_ggplot` | `@dataclass Plot` with `data, layers, scales, guides, mapping, theme, coordinates, facet, labels`; `+` returns a new `Plot` (deep-copy scale list, mirroring `plot_clone()`). |
| `class_ggplot_built` | `@dataclass BuiltPlot(data: list[DataFrame], layout, plot)` |
| `class_mapping` / quosures | `Mapping` storing `name -> expression (AST/string) or literal`; evaluate with a small safe evaluator over pandas columns (`.data[...]`). Explicit `stage(kind)` markers in the AST for `after_stat` / `after_scale`. |
| `Layer` + `LayerInstance` | `@dataclass Layer(geom, stat, position, data, mapping, aes_params, geom_params, stat_params, inherit_aes, show_legend)` with methods mirroring the 10 `Layer$*` stages. |
| `Scale` family | `Scale` base: `transform/train/map/rescale/get_breaks/get_labels`; `ContinuousScale` / `DiscreteScale` / `BinnedScale`; `ScalesList` manager; own transform registry (log/sqrt/date), no heavy R-equivalent dependency. |
| `Geom` / `Stat` / `Position` / `Coord` / `Facet` / `Guide` | ABCs / Protocols with the exact method names from §3 — clean third-party extension API. |
| `Layout` + `panel_params` / `ViewScale` | `Layout` with panel table (`PANEL, ROW, COL, SCALE_X, SCALE_Y`) and per-panel dict of view scales / ranges / guides. |
| grid grobs / gtable | Two strategies: **(a)** map grobs → matplotlib artists, gtable → `GridSpec` (fastest v1, weaker theming); **(b)** custom `RenderNode` tree with measurement + gtable-like solver, then emit to matplotlib (faithful legends/strips). Start with (a) behind an abstract `RenderNode` so (b) can replace it. |
| Theme elements / `calc_element` | `@dataclass Element` hierarchy (`ElementText/Rect/Line/Blank/Geom`), element-tree dict, recursive `calc_element(name, theme)` + `merge_element`; backend converts to matplotlib text/line/rect properties. |

## 13. Prioritised v1 implementation plan

1. **Core object model + `+` dispatch**: `Plot`, `aes`, `layer`, clone semantics — nothing composes without this.
2. **Build pipeline skeleton** with pandas: layer data resolution, mapping eval + `group`/`PANEL`, scale add/transform/train/map, stat dispatch, position, final scale map. Get `geom_point` + `geom_line` working with `StatIdentity` + `PositionIdentity`.
3. **Minimal scales**: `ScaleContinuousPosition`, `ScaleDiscretePosition`, `ScalesList`, dtype-based default scale inference, breaks/labels.
4. **Renderer**: `GeomPoint`/`GeomLine` → matplotlib artists, `CoordCartesian.transform`, `FacetNull`, axis rendering from breaks, `theme_grey` defaults + `calc_element`.
5. **Facets**: `FacetGrid` / `FacetWrap` with panel layout and shared/free scales.
6. **Guides**: legends (`Guides.build`/`assemble`, `GuideLegend`, `draw_key`).
7. **High-value stats & positions**: `StatBin` (histogram/bar), `StatCount`, `StatSmooth`; `stack`, `dodge`, `jitter`.
8. **Extended geoms**: boxplot, ribbon, errorbar, strips; non-linear coords (polar), secondary axes, full theme tree, export/save.

## 14. DDPlot differentiators (the "extra things")

Design these in from day one so DDPlot is not merely a port:

- **Pluggable backends**: `MatplotlibBackend`, `PlotlyBackend`/`BokehBackend` (interactive), maybe a pure-SVG/agg backend — the spec → renderer split is already in the architecture (`BuiltPlot` → `ggplot_gtable` equivalent).
- **Interactive-first option**: `ddplot.interactive()` flips the same spec to an HTML backend; ggplot2 needs bridges (`ggplotly`) to do this.
- **Performance path**: native polars/Arrow data frames and vectorised batching for large data; ggplot2's per-group R loops are slow.
- **Expression grammar**: make `aes()` hold real Python AST so `after_stat`/`after_scale` are first-class, not string hacks.
- **Composable themes as data**: serialisable theme objects that can be shared/versioned (JSON), plus theme inheritance tooling.
- **Animation/facets over time**: a facet dimension that animates rather than tiles — trivial if the render tree is abstract.
- **Type-safe extension API**: Protocols + `register_geom`/`register_stat` decorators with parameter introspection (the ggproto `parameters()` idea done with `inspect.signature`).
- **Save/export**: PNG/SVG/PDF/HTML from one `BuiltPlot`.

## 15. Critical design constraints

1. **Preserve the stage ordering in §2.3** — especially: scale transform → position → stat → after_stat → geom setup → position adjust → final scale train/map → non-position scale map → after_scale.
2. **Never share mutable scale objects between plots** — clone on `+` and on build, like `plot_clone()` / `ScalesList$clone()`.
3. **Separate spec from render tree** (`Plot` → `BuiltPlot` → `RenderNode` tree → backend), mirroring `ggplot_build` → `ggplot_gtable` → `grid.draw`. This is what makes extra backends possible.
4. **Facet/coord both participate in scale training** — panel layout (`PANEL`, `SCALE_X`, `SCALE_Y`) must exist *before* stats are computed.
5. **Coord transforms happen at draw time**, not build time (except panel param setup).
