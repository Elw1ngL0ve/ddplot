"""Generate compare_distributions in PNG and SVG with synthetic data."""

from pathlib import Path

import numpy as np

import ddplot as dp

rng = np.random.default_rng(42)
# Equal medians can hide very different spreads. Compare the boxes and whiskers.
group = np.repeat(["Line A", "Line B"], 120)
weights = np.concatenate([rng.normal(50, sd, 120) for sd in (1, 4)])
plot = (
    dp.chart({"line": group, "weight": weights}, x="line", y="weight")
    .box()
    .title("Variation in package weight")
    .xlabel("Packing line")
    .ylabel("Weight (g)")
)

out = Path(__file__).resolve().parent / "output"
out.mkdir(exist_ok=True)
plot = plot.size(6, 4)
plot.save(str(out / "compare_distributions.png"), dpi=144)
plot.save(str(out / "compare_distributions.svg"))
