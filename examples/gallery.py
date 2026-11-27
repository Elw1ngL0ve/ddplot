"""DDPlot gallery — run me to make a folder of example charts.

    python examples/gallery.py

Only numpy is required.  Output goes to ``examples/output/``.
"""

from __future__ import annotations

import os

import numpy as np

import ddplot as dp

OUT = os.path.join(os.path.dirname(__file__), "output")


def make_data(seed: int = 7, n: int = 240) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    groups = np.array(["alpha", "beta", "gamma", "delta"])
    x = np.linspace(0.0, 10.0, n)
    return {
        "x": x,
        "y": np.sin(x) + 0.15 * x + rng.normal(0.0, 0.25, n),
        "group": rng.choice(groups, n),
        "category": rng.choice(["A", "B", "C", "D"], n),
        "value": rng.normal(5.0, 2.0, n),
        "size": rng.uniform(1.0, 5.0, n),
        "row": rng.choice(["one", "two"], n),
        "col": rng.choice(["left", "right"], n),
    }


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    df = make_data()

    charts = {
        "scatter": (
            dp.chart(df, x="x", y="y", color="group")
            .points()
            .title("Scatter plot")
            .subtitle("colour maps a column automatically")
        ),
        "scatter_fixed_colour": (
            dp.chart(df, x="x", y="y", color="tomato")
            .points(size=2.4)
            .title("Fixed colour and size")
        ),
        "line_smooth": (
            dp.chart(df, x="x", y="y", color="group")
            .line()
            .smooth()
            .title("Lines + linear fits")
        ),
        "histogram": (
            dp.chart(df, x="value").hist(bins=24).title("Histogram")
        ),
        "density": (
            dp.chart(df, x="value", color="group")
            .density()
            .title("Density curves")
        ),
        "bars": (
            dp.chart(df, x="category").bars().title("Counts per category")
        ),
        "stacked_bars": (
            dp.chart(df, x="category", fill="group")
            .bars()
            .title("Stacked bars")
        ),
        "dodged_bars": (
            dp.chart(df, x="category", fill="group")
            .bars(position="dodge")
            .title("Dodged bars")
        ),
        "box": (
            dp.chart(df, x="category", y="value")
            .box()
            .title("Box plots")
            .ylabel("value")
        ),
        "violin": (
            dp.chart(df, x="category", y="value")
            .violin()
            .title("Violin plots")
        ),
        "area": (
            dp.chart(df, x="x", y="y", color="group")
            .area()
            .title("Area chart")
        ),
        "facet_wrap": (
            dp.chart(df, x="x", y="y", color="group")
            .points()
            .facet_wrap("group")
            .title("facet_wrap")
        ),
        "facet_grid": (
            dp.chart(df, x="x", y="y")
            .points()
            .facet_grid(rows="row", cols="col")
            .title("facet_grid")
        ),
        "flipped": (
            dp.chart(df, x="category", y="value")
            .box()
            .flip()
            .title("coord flip")
        ),
        "minimal": (
            dp.chart(df, x="x", y="y", color="group")
            .points()
            .smooth()
            .theme_minimal()
            .title("theme_minimal")
        ),
        "void": (
            dp.chart(df, x="x", y="y")
            .points(size=2.0)
            .theme_void()
            .title("theme_void")
        ),
        "rug": (
            dp.chart(df, x="x", y="y", color="group")
            .points(size=2.2, alpha=0.7)
            .rug(sides="tblr", length=0.035)
            .title("Rug marks")
        ),
        "percent_bars": (
            dp.chart(df, x="category", fill="group")
            .bars(position="fill")
            .title("100% stacked bars")
        ),
        "hex": (
            dp.chart(df, x="x", y="y")
            .hex(bins=18)
            .title("Hexagonal binning")
        ),
    }

    for name, chart in charts.items():
        chart.size(7.0, 4.5).save(os.path.join(OUT, f"{name}.png"), dpi=144)
        print(f"wrote {name}.png")

    # The grammar API produces the same kind of chart.
    grammar = (
        dp.ggplot(df, dp.aes(x="x", y="y", colour="group"))
        + dp.geom_point()
        + dp.geom_smooth()
        + dp.facet_wrap("group")
        + dp.theme_bw()
    )
    dp.save(grammar, os.path.join(OUT, "grammar_api.svg"))
    print("wrote grammar_api.svg")

    # A date axis is picked up automatically from datetime data.
    rng = np.random.default_rng(11)
    days = np.arange("2024-01-01", "2024-01-31", dtype="datetime64[D]")
    date_df = {
        "day": days,
        "visits": 120 + 18 * np.sin(np.arange(days.size) / 3.0) + rng.normal(0, 8, days.size),
    }
    dp.chart(date_df, x="day", y="visits").line().points(size=1.6) \
        .title("Date axis").xlabel("day").ylabel("visits") \
        .save(os.path.join(OUT, "date_axis.png"), dpi=144)
    print("wrote date_axis.png")

    # A one-liner.
    dp.scatter(df, "x", "y", color="group").title("dp.scatter(...)").save(
        os.path.join(OUT, "one_liner.png"), dpi=144
    )
    print("wrote one_liner.png")


if __name__ == "__main__":
    main()
