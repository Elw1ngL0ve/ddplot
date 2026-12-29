"""Exercise each cookbook script in isolation without writing to the checkout."""

import runpy
import shutil
from pathlib import Path
from xml.etree import ElementTree

import pytest


@pytest.mark.parametrize("name", ["daily_visits", "compare_distributions", "print_scatter"])
def test_cookbook_exports(name, tmp_path):
    source = Path(__file__).resolve().parents[1] / "examples" / f"{name}.py"
    script = shutil.copy(source, tmp_path)
    runpy.run_path(str(script), run_name="__main__")

    output = tmp_path / "output"
    png = (output / f"{name}.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert png[12:16] == b"IHDR"
    assert b"IDAT" in png and png[-8:-4] == b"IEND"

    svg = ElementTree.parse(output / f"{name}.svg").getroot()
    assert svg.tag.split("}")[-1] == "svg"
    assert len(svg) > 0
