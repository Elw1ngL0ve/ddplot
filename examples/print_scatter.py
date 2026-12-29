"""Generate print_scatter in PNG and SVG with synthetic data."""

from pathlib import Path

import numpy as np

import ddplot as dp

rng = np.random.default_rng(42)
hours = rng.uniform(1, 8, 80)
output = 12 * hours + rng.normal(0, 6, len(hours))
plot = (
    dp.chart({"hours": hours, "output": output}, x="hours", y="output")
    .points(size=2)
    .title("Production by shift length")
    .xlabel("Hours")
    .ylabel("Units produced")
)
# The PNG uses 300 dots per inch. The SVG stays scalable.

out = Path(__file__).resolve().parent / "output"
out.mkdir(exist_ok=True)
plot = plot.size(6, 4)
plot.save(str(out / "print_scatter.png"), dpi=300)
plot.save(str(out / "print_scatter.svg"))
