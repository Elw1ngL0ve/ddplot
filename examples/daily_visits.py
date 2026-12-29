"""Generate daily_visits in PNG and SVG with synthetic data."""

from pathlib import Path

import numpy as np

import ddplot as dp

rng = np.random.default_rng(42)
days = np.arange("2026-04-01", "2026-04-29", dtype="datetime64[D]")
# Keep the dates as dates so the axis can format them automatically.
visits = rng.poisson(90 + 20 * np.sin(2 * np.pi * np.arange(len(days)) / 7))
plot = (
    dp.chart({"date": days, "visits": visits}, x="date", y="visits")
    .line()
    .points(size=1.6)
    .title("Daily visits in April")
    .xlabel("Date")
    .ylabel("Visits")
)

out = Path(__file__).resolve().parent / "output"
out.mkdir(exist_ok=True)
plot = plot.size(6, 4)
plot.save(str(out / "daily_visits.png"), dpi=144)
plot.save(str(out / "daily_visits.svg"))
