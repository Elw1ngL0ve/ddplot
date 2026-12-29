# Contributing to DDPlot

Thanks for helping! DDPlot is a from-scratch grammar-of-graphics library —
no matplotlib, just `numpy` + `fontTools` at runtime. Please keep it that way:
new runtime dependencies need a very good reason discussed in an issue first.

## Before you contribute: star the repo ⭐

Please [star Zul-Qarnain/ddplot](https://github.com/Zul-Qarnain/ddplot) before opening a pull request. The **Star Requirement** check on every PR verifies that the PR author has starred the repository; if you have not, the check fails with a comment explaining what to do. Star the repo, then push a new commit (or close and reopen the PR) and the check will pass. The repository owner, collaborators and bots are exempt.

## Setup

```bash
git clone https://github.com/Zul-Qarnain/ddplot.git
cd ddplot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"
python -m pytest tests -q
python examples/gallery.py   # writes examples/output/*.png
```

Python 3.11+ is required. CI runs the full suite (including the pandas,
Pillow and PDF-parity tests) on 3.11, 3.12 and 3.13, plus a build check.

## Where things live

- `src/ddplot/_api.py` — friendly `chart()` verbs and entry points
- `src/ddplot/core/` — immutable `Plot`, aesthetics, data handling, build pipeline
- `src/ddplot/geoms/`, `stats/`, `positions/`, `scales/`, `facets/`, `coords/`, `theme/`
- `src/ddplot/scene/` — batched drawing primitives; backends only consume the scene
- `src/ddplot/backends/` — SVG, PNG (raster), PDF and HTML renderers
- `ARCHITECTURE.md` and `BACKEND_BLUEPRINT.md` explain the design in depth.

## Making a change

1. Pick an issue (look for `good first issue` / `help wanted`) or open one
   describing the chart you want to make.
2. Keep the two APIs in sync: a new geom/stat/scale should work from both
   `chart(...)` verbs and the grammar API (`ggplot() + geom_*()`), and be
   exported from `ddplot/__init__.py` (`__all__` included).
3. Add a test. Rendering changes should assert on output structure
   (SVG/PDF content, PNG validity), not just "does not crash".
4. If you change the public API, update `README.md` — every Python snippet
   in the README is expected to run as written, in order.
5. Run `python -m pytest tests -q` and `python examples/gallery.py`.

## Reporting bugs

A minimal reproduction (small dict of columns + chart code + format) is gold.
Say which backend (SVG/PNG/PDF/HTML) and Python version you used.
