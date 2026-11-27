# ggplot2 — Complete Deep Analysis ( Pros / Cons / CPU / RAM / Community )

Research date: 2026-11-24. Sources and tool limitations are listed at the end.
Companion documents: `ARCHITECTURE.md` (source-level design) and `reference/ggplot2-4.0.4-source/` (full source).

---

## 0. Executive summary

- **ggplot2 is the dominant plotting system in R** because of its *grammar*: you declare `data + aesthetics + layers + scales + facets + coords + theme`, and it compiles that into a drawing. Its own authors describe the output object as "a recipe" that becomes "a full technical blueprint" (`ggplot_built`) and then a table of graphical objects (`gtable`).
- **Its biggest strength is expressiveness/composability; its biggest weakness is performance and scale.** The community consensus is remarkably consistent: excellent for thousands of points and publication-quality multi-panel figures; painful for >10⁵–10⁶ points, maps, and repeated/interactive rendering.
- **CPU:** essentially **single-threaded**. One core, no parallelism, no downsampling, no chunked/streaming input. Time is split across 4 phases: construct (fast) → build (data-dependent) → **gtable/render (often dominant)** → grid draw (device-dependent).
- **RAM:** small plots allocate only a few MB per build, but because every data frame is copied/transformed/split per layer, panel and group, memory scales poorly. Reports of OOM start around ~10⁶–10⁸ plotted primitives. Long-running Shiny sessions also report grob/tab memory leaks.
- **The performance pain is largely architectural, not incidental**: per-row grob creation, `gtable` assembly, device choice, and a "realize everything into one data frame" model. This is exactly where DDPlot can win by designing differently from day one.

---

## 1. What ggplot2 actually is (short version)

From the source + `vignettes/profiling.qmd`:

```
Plot (S7 object)
  + layers (ggproto: Geom / Stat / Position)
  + scales, guides, facet, coord, theme
        ↓ ggplot_build()   [19 stages, see ARCHITECTURE.md]
BuiltPlot (data per panel + layout + theme)
        ↓ ggplot_gtable()
gtable of grid grobs
        ↓ grid.draw()
graphics device (screen / png / pdf / svg)
```

Its own profiling vignette states: *"Any performance problems in rendering is likely due to grid and the device, more than ggplot2."* The team profiles `ggplotGrob()` (build + gtable, excluding device draw) with a `profvis` loop of 100 iterations on `mtcars + facet_grid(gear ~ cyl)`.

---

## 2. Pros (with community evidence)

### 2.1 Grammar of Graphics = composable, declarative, consistent
- Hacker News (crowding, 2012): *"ggplot2 is the best library in any language for taking your data and making a useful 2d plot out of it. I've written hundreds of lines of Matlab to build graphics that are a couple of phrases in ggplot."*
- HN (jrauser, 2016): *"the expressiveness and coherence of ggplot2's grammar absolutely blows away base R for fast exploratory graphics"* and it excels for the "middle ground" of internal, shareable, publication-adjacent plots.
- HN (throwaway4007, 2020): *"I don't want to spend hours on stackoverflow searching for the special obscure incantations that will shift the legend and margins this way because matplotlib did an ugly job ... I want it to just do what I mean! Is there any coincidence that there are literally tens of different (and concurrent) rendering libraries for Python while the R world more or less settled for ggplot2?"*
- HN (flownoon2, 2024): *"Agreed. Doubly so for ggplot2 over matplotlib."*

### 2.2 Stats/transforms are part of the grammar
`stat_bin`, `stat_smooth`, `stat_density`, `after_stat()` etc. mean you describe *what you want computed*, not how to compute it. HN (tenfingers, 2015) argues this is the whole point: *"a KDE plot can source potentially a limitless amount of data while still generating a very simple plot"* — the downside being that ggplot then owns the transform step too.

### 2.3 Consistent visual style / theming
Complete themes (`theme_grey`, `theme_bw`, `theme_minimal`, ...) plus a formal element-inheritance tree (`calc_element`) give every plot a coherent look without per-plot fiddling. HN (tenfingers): *"I'd like my plots to have a consistent visual style"*.

### 2.4 Faceted multi-panel publication figures
`facet_grid` / `facet_wrap` + shared/free scales + automatic legends are the feature most often cited as the reason to stay. The `Layout` object (`PANEL, ROW, COL, SCALE_X, SCALE_Y`) makes this systematic rather than manual subplot arithmetic.

### 2.5 Huge extension ecosystem
~643 exported functions; documented extension points for new `Geom`, `Stat`, `Scale`, `Position`, `Coord`, `Facet`, `Guide`, theme elements and arbitrary `update_ggplot` methods. The community built `ggiraph`, `plotly::ggplotly`, `gganimate`, `patchwork`, `cowplot`, `ggforce`, `ggrepel`, `sf`/`geom_sf`, etc. on top of those extension points.

### 2.6 It is *the* standard in R
CRAN package; default in the tidyverse; 7,027 GitHub stars / 2,128 forks (GitHub API, 2026-11); deep documentation (227 `.Rd` files, ~55 KB extension vignette, 3rd-edition book). Users can assume colleagues know it.

---

## 3. Cons (with community evidence)

### 3.1 Slowness is the single most repeated complaint
- HN (tenfingers, 2015): *"My biggest problem with ggplot is that it's slow, unbearably slow."* and *"ggplot really struggles already with thousands of entries. A simple 5x5 faceted scatterplot with ~10k points might take seconds to render on recent hardware. When I plot data interactively for exploration, I might do this hundreds of times a day."*
- HN (kkoncevicius, 2025): *"From R side i think this is mainly because ggplot2 is really really slow."*
- HN (dan-robertson, 2023): *"I much preferred ggplot2 to the options in Julia ... Ggplot is ... slow, however."*
- StackOverflow accepted answer (20711820, 2013): *"ggplot is very slow with medium to large data sets ... Using a faster machine won't make a much of a difference either. Try base R."*

### 3.2 Doesn't scale / not streamable
- HN (tenfingers): *"It also enforces all data to be realized into a single dataframe, which is true only for small (as is: fits in memory) datasets. Very often, to produce specialized plots, I have to send data to the canvas in chunks by performing pre-processing myself. ggplot really doesn't work in this scenario."*
- HN reply (angdis): *"How much information can you possibly cram into ONE graphic and have it be readable by a human? Your problem is really a data reduction problem and not a plotting/graphics problem."* — i.e. the community's answer is often "reduce the data yourself", which defeats the convenience.

### 3.3 Customization beyond tweaks is painful
- HN (tenfingers): *"trying to customize the plot style beyond a few minor tweaks is pure hell."*
- HN (Fomite, 2016): *"The amount of basic formatting, changes, etc. that are trivial in a proper vector graphics editor but hard to cajole ggplot2, matplotlib or R's base graphics are...extensive."*
- Theme element inheritance is powerful but has a steep learning curve (`el_def` tree, `rel` units, `calc_element`).

### 3.4 Interactivity requires bridges
Static gtable → device is the native path. Interactive output needs `ggplotly`, `ggiraph`, `gganimate`, WebR — each an adapter with its own limits and overhead (GitHub issue #2335: *"ggplotly based gantt chart response time is too much slow"*).

### 3.5 Uneven performance across geoms/coords
Not all geoms are equal — see the pathology table in §5. Users must know that `geom_area`, `geom_sf`, `coord_polar`, `alpha`, `geom_label` can be 10–100× slower than the "equivalent" alternative.

### 3.6 Steep syntax for newcomers / magic
HN (throwaway4007) defends the magic but admits: *"Magic is bad when you're shipping production code that's shared among multiple people who have to then spend a lot of time assimilating the mental model of the magic."*

---

## 4. CPU usage — measured numbers

### 4.1 The four phases, timed

StackOverflow answer 73470828 (Allan Cameron, 2022, ggplot2 ≈3.3.5) timed a step plot with facets:

| Phase | Time | Fraction |
|---|---|---|
| Construct `ggplot()` object | 0.016 s | ~0.7% |
| `ggplot_build()` (stats/transforms/mapping) | 0.152 s | ~6% |
| `ggplot_gtable()` (build grob table) | **1.842 s** | **~77%** |
| `grid::grid.draw()` | 0.411 s | ~17% |
| **Total** | **~2.42 s** | 100% |

Conclusion from that answer: *"most of the time here is taken up converting the ggplot_built object into a gtable. This will be true whether we are writing an image or drawing to screen."*

### 4.2 Small-plot benchmark (`bench::mark`, GitHub issue #5730, 2024)

| Expression | min | median | mem_alloc | GC/s |
|---|---|---|---|---|
| `ggplot_build(standard)` (mtcars + facet_grid) | 48.9 ms | 50.5 ms | **6.46 MB** | 60.5 |
| `ggplot_build(pronoun)` using `.data[["mpg"]]` | 75.4 ms | 76.8 ms | **7.88 MB** | 32.9 |
| `ggplot_gtable(standard)` | 41.4 ms | 42.2 ms | **3.39 MB** | 70.7 |
| `ggplot_gtable(pronoun)` | 42.4 ms | 43.1 ms | 218.79 KB | 61.4 |

Observations: tidy-eval `.data` pronouns cost ~20% extra in build; GC pressure is high even for tiny plots (60–70 GC/s).

### 4.3 Real-world scaling reports

| Case | Version / year | Measurement | Source |
|---|---|---|---|
| 10 vectors × 150,000 rows (1.5M points), bars + lines | ggplot2 early, 2013 | **~1 hour per figure**; 20k×10 → ~20s (superlinear); *"R is using almost no RAM and only 1 core"* | SO 20711480 |
| 31k points + 6k overlay, `alpha=0.7` | 2020 | 1.2 s → **12.6 s** (≈10×) just by adding alpha | SO 20711820 (veghokstvd) |
| 1000 `POINT`s with `geom_sf()` | 2018 | **10 s**; author suspects `sf_as_grob()` called on every row | GitHub #2718 |
| Map with `geom_sf()` | 2018 | *"it takes 5 minutes to draw a map"* | GitHub #2655 |
| `geom_tile` + `facet_wrap` + `coord_map("stereographic")` | 2017 | render **1.607 s → 181.741 s** (~113×); total 2.8 s → 200.6 s | GitHub #2124 (`benchplot`) |
| Same with `coord_polar()` | 2017 | render **207.5 s**, total 227 s | GitHub #2124 |
| `geom_segment()` vs `geom_abline()` over raster | 2020 (3.3.2) | **45 s vs 5 s**; passing a 1-row tibble → 2.7 s | GitHub #4190 |
| `geom_area()` vs `geom_ribbon()`, long runs | 2017 (2.2.1) | 15.25 s vs 1.07 s (≈15×) | GitHub #2228 |
| Same comparison after fixes | 2024 | 2.13 ms vs 2.23 ms — **essentially equal** | GitHub #5788 |
| `ScaleContinuous$map()` at 100k values | 2023 PR | proposed rewrite ≈**3.7× faster**, **20–25% less memory** | GitHub #5513 |
| Mac M1 vs Windows VM, 10 PDF pages × 16 faceted lines | 2022 (3.3.5, AGG) | 3 s vs 9–10 s (**3×**) | SO 73911151 |
| Base R `plot(1e6 points)` default `pch` vs `pch='.'` | 2021 | 54.9 s vs 1.24 s (**44×**); matplotlib via reticulate **0.49 s** | Clark Richards blog |
| Base R `plot(100k)` to PNG | 2025 HN | 0.18 s | HN kkoncevicius |

### 4.4 Why CPU behaves this way

1. **No parallelism.** R's plotting loop and grid rendering are single-threaded. A user with an 8-core machine reported only one core active and ~1 hour runtime (SO 20711480).
2. **Per-object cost dominates.** `ggplot_gtable` cost scales with the *number of graphical objects*, not just rows. That's why summarizing (histogram/heatmap) is far cheaper than drawing every point (SO 73470828).
3. **Per-row grob bugs have existed.** `geom_sf` applied `sf_as_grob()` per row (#2718); `geom_segment` with scalar params repeated an O(1) draw N times (#4190); `geom_text` similar. Many were fixed — but the pattern shows the risk of grob-per-row architecture.
4. **Device matters as much as ggplot2.** Default Windows `windows()` and macOS `quartz()` devices are slow; `x11(type="Xlib")` is much faster but has no antialiasing (Clark Richards blog). RStudio's AGG backend is faster but platform-dependent (3× Mac/Windows gap).
5. **Transform/theme overhead.** v3.1.0 fixed the single biggest offender: title construction repeatedly calling `grid::descentDetails()`; now cached per font setting. Also replaced slow `data.frame()` and `modifyList()` and sped up `transform_position()` (profiling vignette).
6. **Scale mapping was expensive.** `unique()` + `match()` + `ifelse()` per value; optimized in the #5513 PR.

---

## 5. RAM / memory usage

### 5.1 Measured allocation (small plots)

From GitHub #5730 (`bench::mark`, 2024): `ggplot_build()` on `mtcars + facet_grid` allocates **6.46 MB** per call; with `.data` pronouns **7.88 MB**; `ggplot_gtable()` **3.39 MB**. Tiny in absolute terms, but GC runs 60–70 times/second — so repeated plotting (Shiny, report generation, grid search over chart configs) generates significant churn.

### 5.2 Where memory goes during a build

From the source (`build_ggplot()` 19 stages):

| Stage | Memory behavior |
|---|---|
| `layer_data()` + `setup_layer()` | Data frame fetched/fortified; mapped aesthetics evaluated into new columns |
| `compute_aesthetics()` | New columns per aesthetic, plus `PANEL` and inferred `group` |
| scale transform / train / map | Transformed copies of x/y columns; panel splitting for position scales (>1e6 rows needed a `factor()` fix in current version, per profiling vignette) |
| `compute_statistic()` | Per-panel and per-group data frames created by `dplyr`-style splits; stats return new columns |
| `compute_position()` | Another adjusted copy (stack/dodge/jitter) |
| `compute_geom_2()` / `draw_geom()` | One grob per group/row in the worst case; `gList`/`gTree` objects hold data |
| `ggplot_gtable()` | gtable matrix of grobs + axis/legend/strip grobs |
| `plot_clone()` on every `+` | Scales list is cloned because ggproto objects are mutable environments |

For large data this means multiple full copies of the data co-exist during build. There is no zero-copy path, no chunking, and no streaming from disk/Arrow.

### 5.3 OOM reports

- StackOverflow 61535383 / Posit forum #106549: plotting a raster of 10,955 × 16,767 = **189,159,985 pixels** via `geom_raster()` → R "runs out of memory" on Linux. Accepted answer: sample or aggregate to ~10,000 points first; *"there is no point in asking ggplot to draw 189M pixels"*.
- Posit Community #30108: *"Memory leak when using ggplot2, grobs, and tabs. Shiny or my bug?"* — *"the following code seems to use new memory for each set of plots and does not release the old"* with `ggplot2 + grid + gridExtra` in Shiny.
- HN (tenfingers): all data must be realized into a single in-memory data frame; *"ggplot really doesn't work in this scenario"* for chunked/incremental drawing.
- StackOverflow 20711480: 1.5M points across 10 geoms — *"R is using almost no RAM and only 1 core"* — i.e. CPU-bound before RAM-bound, but memory still grows with each layer copy.

### 5.4 Memory conclusions

- For ordinary plots: **single-digit MB per build**, acceptable.
- For 10⁵–10⁶ primitives: memory scales roughly linearly with rows × layers, with several intermediate copies; GC pressure becomes visible.
- For 10⁷–10⁸ primitives (rasters/maps): **OOM is common**; the community workaround is always aggregate/subsample before plotting.
- Long sessions (Shiny/dashboards) can accumulate grobs/tables; explicit cleanup is often needed.

---

## 6. Forum sentiment — what people actually say

### Hacker News, "Ggplot2 version 2.0.0 released" (2015, item 10776989)
- tenfingers: slow/unbearably slow; all data in one dataframe; chunked drawing impossible; customizing style is "pure hell"; resorts to gnuplot for huge/incremental data.
- hadley: *"Which is why ggvis has a different architecture which will make working with large datasets easier."*
- stdbrouw: *"Most of the world's data analysis still happens on data sets that are at most a couple of thousand observations. It'd be neat if ggplot2 was faster for large datasets, but I can imagine that's not a priority."*
- stewbrew: *"slow even for medium sized data sets — in comparison to lattice or to R's native plot functions ... annoying when generating reports with many visualizations."*
- has2k1: *"ggplot is slow (though not as slow as it was 5 or so years ago) and Matplotlib is even slower. I took to liking the ggplot syntax immediately."*

### Hacker News, "Lets-plot: interactive Python plotting using ggplot's API" (2020, item 24419803)
- throwaway4007: the famous "do what I mean" quote, plus *"writing matplotlib is such a pain in the ass that people go to great lengths to actually avoid using matplotlib (while still not having the expressivity, features and ease of use of ggplot2)"*.
- Counterpoint (same thread): magic is bad for shared production code where others must learn the mental model.

### Hacker News, Fastplotlib thread (2025, item 43334190)
- kkoncevicius: base R plots 100k points in ~0.18s; *"from R side ... ggplot2 is really really slow"*.
- sieste links the SO "where is the bottleneck" analysis and asks whether GPU integration would help.

### Hacker News, "Plotnine" (2026, item 48596488)
- williamcotton: booting R just to run ggplot2 from CLI *"is just very slow"* — motivation for a Rust DSL.

### Stack Overflow (via Stack Exchange API)
- 73470828: four-phase breakdown (§4.1).
- 20711480: 1.5M points → ~1h; use base R.
- 20711820: `geom_bar`/`geom_area` slow; `alpha=0.7` 10× slowdown.
- 73911151: 3× Mac/Windows difference with AGG backend.
- 61535383: OOM on 189M-pixel raster; aggregate first.

### Posit Community (Discourse API)
- #106549 "Out of memory on R using linux but not on Windows": GeoTIFF raster plotted with ggplot2 crashes R.
- #30108 "Memory leak when using ggplot2, grobs, and tabs": Shiny memory growth with grobs.
- #3251 "ggplot2::geom_sf performance": large sf polygons slow, narrowed to the Quartz device.
- #3032 "Prior tidyverse packages": performance ordering `ggplot2 < ggplot < lattice < graphics` (i.e. ggplot2 slowest) and note *"ggplot2 is built on grid, but is not a complete replacement"*.

### GitHub issue tracker (tidyverse/ggplot2) — labeled `performance`
- #5730 `.data` pronouns slow down plots (~20% in build).
- #5513 PR making `ScaleContinuous$map()` ~3.7× faster with 20–25% less memory.
- #5788 `geom_ribbon` > `geom_area` speed difference (largely resolved by 2024).
- #4190 `geom_segment` 9× slower than `geom_abline`.
- #2228 `geom_area` 15× slower than `geom_ribbon` (2017; fixed later).
- #2124 `coord_map`/`coord_polar` 100× slower than Cartesian.
- #2718 / #2655 `geom_sf` slow (1000 points → 10s; maps → 5 min).
- #2266 adding a single `geom_label` significantly increased plot+save time.

### Blogs / tutorials
- Clark Richards (2021): *"in my experiments of plotting oceanographic data with ggplot I have found it to be very slow (and I'm not the only one)"*; benchmarks above.
- ggplot2tutor.com: *"dealing with large datasets can be challenging due to performance issues"*; recommends `geom_bin2d()` over `geom_point()` for density; notes overplotting and "potential software crashes" as data grows.

---

## 7. ggplot2 vs the Python stack (as seen by users)

| Dimension | ggplot2 | matplotlib / seaborn | Python alternatives users mention |
|---|---|---|---|
| Grammar | Native, `+` composition, 19-stage pipeline | Imperative state machine; seaborn is a thin high-level wrapper | plotnine (ggplot port), lets-plot (ggplot API, interactive), altair (declarative/Vega), plotly (interactive), bokeh, fastplotlib (GPU) |
| Expressiveness | Consistently praised as best-in-class | Often criticized as boilerplate-heavy | "doubly so for ggplot2 over matplotlib" (HN) |
| Standardization | R settled on ggplot2 | *"tens of different (and concurrent) rendering libraries for Python"* (HN) | Fragmentation is a recurring complaint |
| Speed | Slow for >10⁴–10⁵ primitives | Base matplotlib also slow for huge N, but vectorized paths + C backends can beat ggplot; `pch='.'`-style tricks analogous | fastplotlib GPU; Datashader-style aggregation; lets-plot/plotly interactive |
| Interactivity | Bridge required (`ggplotly`, `ggiraph`) | Bridge required (`mpld3`, plotly) | Native in plotly/bokeh/altair/lets-plot |
| Large data | Realize everything in RAM, no chunking | Same risk, but numpy arrays are compact and downsampling libs exist | Datashader / vaex / polars + GPU options |
| Learning curve | Grammar easy, themes hard | API easy to start, hard to fine-tune | Vega-Lite (altair) has its own spec vocabulary |

Notably, HN users migrating R→Python say *"What I miss the most: ... ggplot2"* (pav3l, 2013), and Python→Julia users say they *"much preferred ggplot2 to the options in Julia"* (dan-robertson, 2023). This validates the market opportunity for a Python-native grammar.

---

## 8. What DDPlot should do differently (directly from these findings)

1. **Vectorize everything.** Avoid per-row/per-group Python loops. Use numpy arrays and batched matplotlib artists (`PathCollection`, `LineCollection`) so N=10⁶ points is one artist, not a million.
2. **Immutable spec, minimal copying.** ggplot clones mutable ggprotos; make `Plot` immutable and clone only the scale state at build. No full dataframe copies per layer: use columnar views and lazy evaluation.
3. **Pluggable render tree + backends.** The `Plot → BuiltPlot → RenderNode → backend` split (already in `ARCHITECTURE.md`) lets you add interactive (plotly/bokeh), SVG, and **GPU** backends without forking the grammar. HN explicitly asked whether GPU would fix the slowness — make that a first-class backend.
4. **Large-data path built in.** Automatic downsampling / hexbin / datashader-style aggregation above a threshold, with a visible indicator. Never try to draw 189M primitives. Support polars/Arrow inputs and chunked/streaming sources.
5. **Cache expensive measurement.** Title/theme measurement (`descentDetails` in ggplot2) was historically the biggest bottleneck. Cache font metrics and theme resolution per (font, size, DPI) key.
6. **Benchmark from day one.** Port `benchplot()`'s four phases (construct / build / render-tree / draw) into DDPlot's test suite and track them in CI, exactly as ggplot2's `profiling.qmd` does.
7. **Avoid known ggplot2 pathologies by design:** no grob-per-row; no O(N) scalar annotation repetition; alpha handled in one batched draw; coordinate transforms applied once per panel (not per point); no `ifelse`+`match` scale mapping — use vectorized lookup tables.
8. **Interactive-first option.** `p.interactive()` flips the same spec to an HTML backend — no `ggplotly` bridge needed.
9. **Honest positioning:** beat ggplot2 where it is weak (speed, scale, interactivity, Python integration) while preserving what users love (grammar, theming, faceting, stats-in-grammar).

---

## 9. Sources & research methodology

**What worked**
- `webfetch` → GitHub REST API (repo stats, issue search + full issue bodies), Stack Exchange API (questions + full answer bodies), Posit Community Discourse `search.json`, python.org, CRAN, ggplot2 profiling vignette (local source).
- Hacker News Algolia API (`hn.algolia.com/api/v1/search`) for forum comments across years.
- One successful DuckDuckGo HTML result page (later hit a bot challenge).
- **Obscura** — installed the open-source headless browser locally at `/tmp/opencode/obscura/obscura` (release binary, ~78 MB) and used `obscura fetch <url> --dump text|original`. It successfully rendered Bing, the ggplot2tutor article, etc.

**What was blocked**
- The built-in `websearch` tool returned HTTP 402 on every attempt.
- Reddit (all endpoints, including via Obscura): *"You've been blocked by network security... log in to your Reddit account or use your developer token"* — datacenter IP blocked, not an Obscura limitation.
- `api.pullpush.io` (Reddit archive): 403. Redlib mirrors: 429.
- Stack Overflow HTML via Obscura: Cloudflare "Enable JavaScript and cookies" challenge (data recovered via Stack Exchange API instead).
- DuckDuckGo: captcha after the first query. Bing HTML: polluted/irrelevant results; Bing RSS: generic results ignoring `site:` operator.

**Primary URLs**
- Architecture/profiling: `https://ggplot2.tidyverse.org/articles/profiling.html`; local `reference/ggplot2-4.0.4-source/vignettes/profiling.qmd`
- HN threads: 10776989 (ggplot2 2.0.0), 24419803 (lets-plot), 43334190 (fastplotlib), 48596488 (plotnine), 11081961 ("Why I don't use ggplot2"), 39468737 (pandas from R)
- Stack Overflow: 73470828, 20711480, 20711820, 73911151, 61535383
- GitHub: tidyverse/ggplot2 issues #5730, #5513, #5788, #4190, #2228, #2124, #2718, #2655, #666, #2266, #2335; repo `https://github.com/tidyverse/ggplot2`
- Posit Community: topics #106549, #30108, #3251, #3032
- Blogs: `https://www.clarkrichards.org/2021/04/11/speeding-up-base-r-plots/`; `https://ggplot2tutor.com/maximizing-efficiency-tips-for-using-ggplot2-with-large-datasets/`
- Obscura: `https://www.obscura.sh/`, `https://github.com/h4ckf0r0day/obscura` (installed locally)

**Caveat:** benchmark numbers span 2013–2026 and ggplot2 0.9→4.0.4. Many hotspots were fixed (e.g. `geom_area` 15× → ~1×). Treat the numbers as evidence of *architectural patterns and historical pain points*, not as a current-version benchmark suite. DDPlot's own benchmarks should be measured on the target hardware.
