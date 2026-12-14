"""Unit tests for scripts/normalize_notebook.py: merging of split stream outputs."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import nbformat

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "normalize_notebook.py"


def _load_normalizer():
    spec = importlib.util.spec_from_file_location("normalize_notebook", SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


normalizer = _load_normalizer()


def _stream(name: str, text: str):
    return nbformat.v4.new_output("stream", name=name, text=text)


class MergeStreamsTests(unittest.TestCase):
    def test_consecutive_same_name_streams_merge_into_one(self):
        merged = normalizer.merge_streams([_stream("stdout", "a\n"), _stream("stdout", "b\n")])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["text"], "a\nb\n")

    def test_different_stream_names_stay_separate(self):
        merged = normalizer.merge_streams([_stream("stdout", "out\n"), _stream("stderr", "err\n")])
        self.assertEqual([o["name"] for o in merged], ["stdout", "stderr"])

    def test_non_stream_outputs_are_never_merged(self):
        result = nbformat.v4.new_output(
            "execute_result", data={"text/plain": "1"}, execution_count=1
        )
        merged = normalizer.merge_streams(
            [_stream("stdout", "x\n"), result, _stream("stdout", "y\n")]
        )
        self.assertEqual([o["output_type"] for o in merged], ["stream", "execute_result", "stream"])


class NormalizeFileTests(unittest.TestCase):
    def test_normalize_merges_in_file_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nb.ipynb"
            nb = nbformat.v4.new_notebook()
            cell = nbformat.v4.new_code_cell("print(1)")
            cell.outputs = [_stream("stdout", "a\n"), _stream("stdout", "b\n")]
            nb.cells.append(cell)
            nbformat.write(nb, path)

            normalizer.normalize(str(path))
            once = path.read_bytes()
            normalizer.normalize(str(path))

            self.assertEqual(path.read_bytes(), once)
            outputs = nbformat.read(path, as_version=4).cells[0].outputs
            self.assertEqual(len(outputs), 1)
            self.assertEqual(outputs[0]["text"], "a\nb\n")


if __name__ == "__main__":
    unittest.main()
