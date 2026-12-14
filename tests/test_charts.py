"""Tests for market_c_ltv.charts: PNG validity, non-blank output, and the CLI.

Usage:
    uv run --no-sync python -m pytest tests/test_charts.py -q
"""

from __future__ import annotations

import contextlib
import io
import os
import struct
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import matplotlib.image as mpimg

from market_c_ltv.charts import FIGURE_NAMES, main, save_all_charts
from market_c_ltv.pipeline import DATA_DIR_ENV_VAR, load_datasets

REPO_ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = REPO_ROOT / "input"
PNG_SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])


@contextlib.contextmanager
def isolated_discovery(cwd: Path) -> Iterator[None]:
    """Run from ``cwd`` with the data-dir environment variable unset."""
    previous = os.getcwd()
    with patch.dict(os.environ):
        os.environ.pop(DATA_DIR_ENV_VAR, None)
        os.chdir(cwd)
        try:
            yield
        finally:
            os.chdir(previous)


class SavedChartTests(unittest.TestCase):
    """Renders the three figures once into a tempdir and checks each output."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out_dir = Path(cls._tmp.name)
        df_c, df_ab = load_datasets(INPUT_DIR)
        cls.paths = save_all_charts(df_c, df_ab, cls.out_dir)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_writes_three_figures_with_expected_names(self):
        self.assertEqual([p.name for p in self.paths], list(FIGURE_NAMES))
        self.assertEqual(len(self.paths), 3)
        for path in self.paths:
            self.assertTrue(path.is_file(), f"{path.name} was not written")
            self.assertEqual(path.parent.resolve(), self.out_dir.resolve())

    def test_each_figure_is_a_valid_png_of_useful_size(self):
        for path in self.paths:
            with self.subTest(figure=path.name):
                data = path.read_bytes()
                self.assertEqual(data[:8], PNG_SIGNATURE)
                self.assertEqual(data[12:16], b"IHDR")
                width, height = struct.unpack(">II", data[16:24])
                self.assertGreaterEqual(width, 1000)
                self.assertGreaterEqual(height, 500)

    def test_each_figure_is_not_blank(self):
        for path in self.paths:
            with self.subTest(figure=path.name):
                pixels = mpimg.imread(path)[..., :3]
                self.assertGreater(float(pixels.std()), 0.01)


class ChartsCliTests(unittest.TestCase):
    def test_main_writes_fig1_into_output_dir(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as cwd:
            with isolated_discovery(Path(cwd)), contextlib.redirect_stdout(io.StringIO()):
                code = main(["--output-dir", out])
            self.assertEqual(code, 0)
            self.assertTrue((Path(out) / "fig1_sample_support.png").is_file())


if __name__ == "__main__":
    unittest.main()
