# DDPlot — Renderer & Backend Blueprint

Companion to [`ARCHITECTURE.md`](ARCHITECTURE.md) (what ggplot2 does internally)
and [`ANALYSIS.md`](ANALYSIS.md) (why it is slow, and what users complain
about).

This document describes **what DDPlot actually implements**: the
spec → build → scene → device contract, the layout solver, the rasteriser,
text handling, the PNG encoder, and how to add a backend.

Everything here is pure Python + `numpy` + `fontTools`.  There is no
matplotlib, no Agg, no Cairo, no Skia, no browser engine.

---

## 0. Design rules

1. **Never draw per row.**  A million points are one `Markers` node, not a
   million Python objects.  Bars and tiles are one `Rects` node.
2. **Immutable spec.**  `Plot + layer` returns a new `Plot`.  Only scale state
   is mutable during a build.
3. **No dataframe copies per stage.**  Data is a `dict[str, np.ndarray]`;
   stages add or replace columns.
4. **The scene is backend-agnostic.**  `core`, `stats`, `scales`, `layout`,
   `theme`, `scene` and `text` import nothing from a backend.
5. **Measure once.**  Text metrics and glyph outlines are cached with
   `functools.lru_cache`.
6. **Batch, then rasterise.**  The rasteriser receives batches and does the
   per-pixel work with vectorised numpy, never a Python loop over marks.
7. **Text is geometry.**  Glyphs become outlines, so output is independent of
   installed fonts.

---

## 1. The four-object contract

```
Plot                 user spec: data + mappings + layers + facets + theme
  │ build()
  ▼
BuiltPlot            resolved data, trained scales, panels, legends
  │ emit_scene()
  ▼
Scene                flat list of batched primitives in inches
  │ backend.render()
  ▼
bytes / array        SVG string, RGB array, PNG bytes
```

```python
@dataclass(frozen=True)
class Plot:
    data: Any
    mapping: Aes
    layers: tuple[Layer, ...]
    defaults: dict[str, Any]
    facet: Facet
    coord: Coord
    theme: Theme
    labels: dict[str, str]
    width: float          # inches
    height: float

@dataclass
class BuiltPlot:
    panels: list[PanelInfo]
    layers: list[ResolvedLayer]
    x_scale: Scale
    y_scale: Scale
    x_breaks: np.ndarray
    y_breaks: np.ndarray
    x_labels: list[str]
    y_labels: list[str]
    theme: dict[str, Any]
    legends: list[LegendGroup]
    width: float
    height: float

@dataclass
class Scene:
    width: float          # inches
    height: float
    background: RGB
    elements: list[Rect | Rects | Markers | Polylines | Polygons | Texts]
```

`ResolvedLayer` holds arrays in **normalised panel space** `[0, 1]`
(`x`, `y`, `xmin`, `xmax`, `ymin`, `ymax`), plus resolved colour, fill, size,
alpha, shape, text and per-row panel/group ids.

The scene uses **inches** with a top-left origin and y growing downwards.
Every backend applies exactly one transform from inches to device units.

---

## 2. The build pipeline

`core/build.py` runs the stages in ggplot2's order.  This order is what makes
`after_stat("count")` and `after_scale()` behave correctly, and it is covered
by `tests/test_pipeline_order.py`.

```
1.  normalise data               dict of numpy columns
2.  evaluate aesthetics          column / constant / after_stat / after_scale
3.  group                        colour, fill, shape, linetype (sorted)
4.  statistic                    identity | count | bin | smooth | density | box | violin
5.  after_stat                   read columns produced by the stat
6.  position                     identity | stack | dodge | jitter
7.  train x/y scales             including stat outputs and 0-baselines
8.  train colour/fill/size/alpha scales
9.  finish scales                expansion, sorting, palettes
10. map x/y                      data → [0, 1]
11. map non-position scales
12. resolve geom extents         bars, tiles, boxes, violins, segments, ribbons
13. after_scale                  literal colour/fill expressions
14. flip coordinates             swap x/y if requested
15. panel assignment             facet ids per row
16. legend keys                  one group per discrete colour/fill scale
17. labels                       title, subtitle, caption, axis titles
18. theme resolution             element lookup with fallbacks
19. return BuiltPlot
```

Two details that are easy to get wrong:

* **Scale training happens after the statistic.**  A histogram's y-axis is
  trained on counts, not on the raw `x` values.
* **Stacked bars train on the stack totals**, not on each segment, or the top
  of the stack is clipped.

### Groups

A group is inferred from every discrete colour/fill/shape/linetype mapping.
Codes are assigned in **sorted category order**, so the stacking order, the
dodge order and the legend order agree.

### Positions

* `stack`: cumulative `y` within each x, in group order.
* `dodge`: bars are split into `k` slots inside the category band.
* `jitter`: deterministic per-row offsets derived from the row index, so the
  same plot always looks the same.

---

## 3. Layout: measure → solve → place

`layout/__init__.py` is a tiny table-layout engine, the replacement for
ggplot2's gtable.

```
measure   text sizes → title height, axis-label height, legend width, strip height
solve     subtract fixed chrome from figure size → panel rectangle(s)
place     assign panel rects, strips, axis ticks, legend box, title/subtitle/caption
```

Layout is recomputed per plot.  It has no global state, so charts are
thread-safe and can be rendered concurrently.

The layout output is a dictionary:

```python
layout.panels   {panel_id: (x0, y0, x1, y1)}     # inches
layout.strips   {panel_id: (x0, y0, x1, y1)}
layout.legend   (x0, y0, x1, y1) | None
layout.title_pos / subtitle_pos / caption_pos
layout.width / height
```

---

## 4. Scene primitives

| node | payload | used by |
|---|---|---|
| `Rect` | one axis-aligned rectangle + optional stroke | background, panel, grid, strips, legend keys |
| `Rects` | arrays of rectangles + fills + alphas | bars, tiles, heat maps |
| `Markers` | arrays of x/y/diameter/colour/alpha/shape | points, pointrange, hex fallback |
| `Polylines` | list of polylines + one colour/width | lines, steps, segments, rules, box outlines |
| `Polygons` | list of polygons + fill | areas, ribbons, violins |
| `Texts` | arrays of x/y/strings + one size/colour | titles, labels, strips, legend text |

Every node may carry a `Clip(x0, y0, x1, y1)` rectangle.  Clipping is applied
by the backend, not by the emitter.

The emitter (`scene/emit.py`) walks panels, draws grid → panel border → data
layers → strips, then axes, titles and legend.  It never touches pixels.

---

## 5. The raster backend

`raster/canvas.py` is DDPlot's own anti-aliased rasteriser.  The canvas is an
`(H, W, 3)` `float32` array; every draw operation composites coverage into it.

### 5.1 Path filling

`fill_path(contours, colour, alpha)`:

1. Compute the bounding box; clip to the node's clip rectangle.
2. Turn polygon edges into horizontal crossings at `SY = 4` sub-scanlines per
   pixel row.
3. Distribute each crossing analytically across the two pixels it touches
   (`x = floor`, `frac`), accumulate a signed delta with `np.bincount`.
4. `cumsum` the deltas along each row to get the winding number.
5. `abs(winding)` clipped to `[0, 1]` is the coverage; average the 4
   sub-scanlines.
6. Composite: `rgb = rgb * (1 - a) + colour * a`.

This is a scanline rasteriser with an analytic horizontal pass and 4×
vertical supersampling.  It handles holes and self-intersections through the
nonzero winding rule, which is what TrueType glyphs need.

### 5.2 Axis-aligned rectangles

`fill_rect` is a fast path for the most common shape.  Coverage is separable:

```
covx[j] = overlap([x0, x1], [j, j+1])
covy[i] = overlap([y0, y1], [i, i+1])
cov     = covy[:, None] * covx[None, :]
```

For opaque fills the fully covered interior is written in one slice
assignment and only the one-pixel border is blended.  This makes panels,
grid lines, strips and legend keys essentially free.

`draw_rects` handles batches (bars, tiles):

* up to 5000 rectangles: accumulate **premultiplied** coverage for the whole
  batch and blend once.  Summing coverage keeps adjacent bars and heat-map
  tiles seamless, even when their colours differ.
* above 5000: rasterise one colour group at a time through the winding union,
  with a 0.35 px outward nudge so shared edges overlap instead of cancelling.

### 5.3 Markers

`draw_markers` builds a small coverage kernel per `(radius, shape)` and stamps
it with `np.bincount`:

```
for each chunk of markers:
    X, Y   = pixel centre + kernel offsets
    valid  = inside canvas and clip
    flat   = Y * width + X
    acc   += bincount(flat, weights=kernel * alpha)
```

Markers are grouped by colour when there are at most 64 distinct colours
(the usual discrete case), so one coverage pass per colour replaces three
full-canvas passes.  The coverage bounding box is blended, not the whole
canvas.  Shapes: circle, square, diamond, triangle, cross/plus, x.

### 5.4 Strokes

`draw_polylines` expands each segment into a quad and adds a small polygon at
each vertex for round joins.  The union is filled with the path rasteriser.
This is deliberately simple and robust; it is not a full stroke-to-fill
converter, but it is fast and looks right at normal widths.

### 5.5 Text

Text is not a special case in the rasteriser.  `text/__init__.py` uses
`fontTools` to flatten TrueType quadratic/cubic curves into polylines, scales
them to the requested point size, positions each glyph by its advance width,
and hands the contours to `fill_path`.  The same contours are emitted as SVG
paths by the SVG backend.

Caching:

* the `TTFont` object is loaded once per weight;
* glyph outlines are cached by `(character, size, bold, dpi)`;
* text metrics are cached by `(size, bold)`.

### 5.6 PNG encoding

`io/png.py` writes a valid PNG with `struct` + `zlib`:

```
signature | IHDR | IDAT (zlib-compressed filter-0 scanlines) | IEND
```

8-bit RGB, no external dependency.

---

## 6. The SVG backend

`backends/svg.py` maps scene nodes to SVG elements:

* rectangles → `<rect>` (or a stroked `<line>` when the rectangle is
  degenerate, which is how grid lines are drawn);
* markers → `<circle>`, `<rect>`, `<polygon>`;
* polylines → `<polyline>` with round joins and caps;
* polygons → `<polygon>`;
* text → `<path>` with glyph outlines (never `<text>`);
* clipping → one `<clipPath>` per distinct rectangle, reused.

Coordinates are inches × 72 (points), so the SVG has a real physical size.

---

## 7. Adding a backend

A backend is one object with a `render(scene)` method:

```python
class PdfBackend:
    name = "pdf"

    def render(self, scene):
        ...
```

Register it:

```python
from ddplot.backends import register_backend
register_backend("pdf", PdfBackend)
```

The scene contract is intentionally small.  A PDF backend needs:

* rectangle fill/stroke,
* polygon fill,
* polyline stroke,
* marker shapes (or polygonise them),
* glyph outlines (already available from `text.glyph_contours`),
* clip paths.

No grammar, scale, statistic or layout code changes.

Planned backends:

| backend | approach |
|---|---|
| **PDF** | own writer, glyph outlines as Type-3 or path fills |
| **interactive HTML** | scene → JSON + a small JS canvas renderer |
| **GPU** | scene → vertex buffers (points, quads, glyph atlases) |

---

## 8. Performance model

Measured on a 2-vCPU development machine, Python 3.13, 96 dpi, 6.4 × 4 in:

| points | build | scene | raster | total |
|---:|---:|---:|---:|---:|
| 1 000 | 0.4 ms | 0.4 ms | 50 ms | 51 ms |
| 10 000 | 0.7 ms | 0.8 ms | 89 ms | 91 ms |
| 100 000 | 8 ms | 9 ms | 428 ms | 445 ms |
| 1 000 000 | 64 ms | 46 ms | 2.9 s | 3.0 s |

Where the time goes at 100k points:

* **build** is dominated by grouping and scale training — both vectorised.
* **scene** is dominated by panel/axis/legend construction, not by the data.
* **raster** is dominated by marker stamping and the final canvas blend.  It
  scales linearly because each chunk is a fixed number of numpy passes.

Rules of thumb:

* drawing cost is proportional to **pixels touched**, not rows;
* text cost is proportional to **glyph count**, and glyphs are cached;
* bars/tiles are much cheaper than points because they use the rectangle fast
  path.

`dp.benchplot(chart)` returns the four phase timings (`construct`, `build`,
`render_tree`, `draw`, `total`) as medians over repeated runs.

### Memory

* data columns are views where possible;
* no per-row Python objects;
* scene nodes hold arrays, not lists of dataclasses;
* the raster canvas is `H × W × 3` `float32` (≈ 4.4 MB at 768 × 480);
* marker stamping uses one canvas-sized accumulator per colour group, not per
  marker.

---

## 9. Known gaps and roadmap

Functional:

- [ ] `geom_smooth` confidence ribbon (the fit line is implemented);
- [ ] hexagonal binning (currently falls back to points);
- [ ] free scales in facets;
- [ ] colour bars / continuous legends;
- [ ] `coord_polar`, `coord_fixed`, `coord_sf`;
- [ ] PDF, interactive HTML and GPU backends;
- [ ] image/raster annotation geoms.

Performance:

- [ ] tile the rasteriser for very large canvases (avoid full-canvas
      accumulators above ~4 megapixels);
- [ ] adaptive downsampling for scatter plots above ~1e6 points;
- [ ] glyph atlas shared between text nodes;
- [ ] optional multi-threading for independent panels (the scene is already
      immutable, so panels can render in parallel).

API:

- [ ] `scale_*` constructors as first-class objects on `Plot`;
- [ ] guide/legend positioning options;
- [ ] `ggsave`-style size/units helpers;
- [ ] a `Plot |> save()` pipeline helper.

---

## 10. Testing strategy

* `tests/test_grammar.py` — immutability, verb chaining, mapping-vs-constant
  rule, grammar API, pandas input.
* `tests/test_pipeline_order.py` — `after_stat`, scale-training order,
  grouping, discrete bands, stacking.
* `tests/test_scales.py` — round-trips, expansion, sorted categories, nice
  ticks.
* `tests/test_render.py` — valid SVG structure, valid PNG header, non-blank
  pixels, backend parity.
* `tests/test_bench.py` — 100k points under a generous time bound, memory
  sanity, `benchplot` phases.

The performance tests are deliberately loose so they catch algorithmic
regressions (accidental per-row loops) without flaking on slow CI.
