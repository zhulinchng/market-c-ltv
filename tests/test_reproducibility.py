"""Reproducibility checks: generated outputs are byte-identical across runs and match the committed files.

Usage:
    uv run --no-sync python -m pytest tests/test_reproducibility.py -q
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from market_c_ltv import charts, pipeline, prompt_log

REPO_ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = REPO_ROOT / "input"
SHA256SUMS = INPUT_DIR / "SHA256SUMS"
OUTPUT_DIR = REPO_ROOT / "outputs"
CHART_DIR = OUTPUT_DIR / "charts"
PROMPT_LOG_DIR = REPO_ROOT / "docs" / "ai_prompt_log"
NOTEBOOK_PATH = REPO_ROOT / "notebooks" / "market_c_ltv_analysis.ipynb"
PIPELINE_FILES = (pipeline.RECOMMENDED_CSV, pipeline.SEGMENT_SUMMARY_CSV)
PROMPT_LOG_FILES = (prompt_log.JSONL_NAME, prompt_log.HTML_NAME)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def assert_same_bytes(test: unittest.TestCase, actual: bytes, expected: bytes, label: str) -> None:
    test.assertEqual(
        sha256_hex(actual),
        sha256_hex(expected),
        f"{label}: sha256 differs (actual {len(actual)} bytes, expected {len(expected)} bytes)",
    )
    test.assertEqual(actual, expected, label)


def run_quietly(command, *args) -> int:
    """Run a CLI-style ``main`` while discarding its progress prints."""
    with contextlib.redirect_stdout(io.StringIO()):
        return command(*args)


class InputManifestTests(unittest.TestCase):
    def test_sha256sums_lists_three_inputs_that_hash_as_recorded(self):
        entries: dict[str, str] = {}
        for line in SHA256SUMS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                digest, name = line.split(None, 1)
                entries[name.strip()] = digest

        self.assertEqual(len(entries), 3, sorted(entries))
        for name, digest in entries.items():
            with self.subTest(file=name):
                self.assertEqual(sha256_hex((INPUT_DIR / name).read_bytes()), digest)


class PipelineReproducibilityTests(unittest.TestCase):
    def test_csvs_are_byte_identical_across_runs_and_match_committed(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for out_dir in (first, second):
                code = run_quietly(
                    pipeline.main,
                    ["--data-dir", str(INPUT_DIR), "--output-dir", out_dir],
                )
                self.assertEqual(code, 0)

            for name in PIPELINE_FILES:
                with self.subTest(file=name):
                    run_one = (Path(first) / name).read_bytes()
                    run_two = (Path(second) / name).read_bytes()
                    committed = (OUTPUT_DIR / name).read_bytes()
                    assert_same_bytes(self, run_two, run_one, f"{name} run-to-run")
                    assert_same_bytes(self, run_one, committed, f"{name} vs committed")


class ChartReproducibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df_c, cls.df_ab = pipeline.load_datasets(INPUT_DIR)

    def test_pngs_are_byte_identical_across_runs_and_match_committed(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for out_dir in (first, second):
                charts.save_all_charts(self.df_c, self.df_ab, Path(out_dir))

            for name in charts.FIGURE_NAMES:
                with self.subTest(file=name):
                    run_one = (Path(first) / name).read_bytes()
                    run_two = (Path(second) / name).read_bytes()
                    committed = (CHART_DIR / name).read_bytes()
                    assert_same_bytes(self, run_two, run_one, f"{name} run-to-run")
                    assert_same_bytes(self, run_one, committed, f"{name} vs committed")


class PromptLogReproducibilityTests(unittest.TestCase):
    def test_jsonl_and_html_are_byte_identical_across_runs_and_match_committed(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for out_dir in (first, second):
                code = run_quietly(prompt_log.main, ["--output-dir", out_dir])
                self.assertEqual(code, 0)

            for name in PROMPT_LOG_FILES:
                with self.subTest(file=name):
                    run_one = (Path(first) / name).read_bytes()
                    run_two = (Path(second) / name).read_bytes()
                    committed = (PROMPT_LOG_DIR / name).read_bytes()
                    assert_same_bytes(self, run_two, run_one, f"{name} run-to-run")
                    assert_same_bytes(self, run_one, committed, f"{name} vs committed")


@unittest.skipUnless(importlib.util.find_spec("nbclient") is not None, "nbclient not installed")
class NotebookReproducibilityTests(unittest.TestCase):
    def test_reexecuted_notebook_and_export_match_committed(self):
        import nbformat
        from nbclient import NotebookClient

        with tempfile.TemporaryDirectory() as tmp:
            # The notebook finds its project root by walking up from the kernel cwd to a
            # pyproject.toml, then reads ROOT/input and writes ROOT/outputs.
            root = Path(tmp)
            (root / "pyproject.toml").write_text('[project]\nname = "notebook-copy"\n')
            notebook_dir = root / "notebooks"
            notebook_dir.mkdir()
            data_dir = root / "input"
            data_dir.mkdir()
            for name in (pipeline.C_FILENAME, pipeline.AB_FILENAME):
                shutil.copyfile(INPUT_DIR / name, data_dir / name)

            notebook_copy = notebook_dir / NOTEBOOK_PATH.name
            shutil.copyfile(NOTEBOOK_PATH, notebook_copy)
            nb = nbformat.read(notebook_copy, as_version=4)
            client = NotebookClient(
                nb,
                record_timing=False,
                resources={"metadata": {"path": str(notebook_dir)}},
            )
            client.execute()

            # Apply the same normalization the Makefile applies, then compare the bytes.
            executed_path = notebook_dir / "executed.ipynb"
            nbformat.write(nb, executed_path)
            spec = importlib.util.spec_from_file_location(
                "normalize_notebook", pipeline.PROJECT_ROOT / "scripts" / "normalize_notebook.py"
            )
            if spec is None or spec.loader is None:
                raise ImportError("cannot load scripts/normalize_notebook.py")
            normalizer = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(normalizer)
            normalizer.normalize(str(executed_path))
            assert_same_bytes(
                self,
                executed_path.read_bytes(),
                NOTEBOOK_PATH.read_bytes(),
                "re-executed notebook (normalized) vs committed",
            )

            export = root / "outputs" / pipeline.RECOMMENDED_CSV
            assert_same_bytes(
                self,
                export.read_bytes(),
                (OUTPUT_DIR / pipeline.RECOMMENDED_CSV).read_bytes(),
                "notebook export vs committed",
            )


if __name__ == "__main__":
    unittest.main()
