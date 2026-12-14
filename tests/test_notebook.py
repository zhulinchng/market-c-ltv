"""Checks on notebooks/market_c_ltv_analysis.ipynb after execution.

Usage:
    uv run --no-sync python -m pytest tests/test_notebook.py -q
"""

import ast
import importlib.util
import unittest
from pathlib import Path

NOTEBOOK_PATH = Path(__file__).resolve().parents[1] / "notebooks" / "market_c_ltv_analysis.ipynb"
EXPORT_FILENAME = "market_c_recommended_curves.csv"


@unittest.skipUnless(importlib.util.find_spec("nbformat") is not None, "nbformat not installed")
class NotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import nbformat

        cls.nbformat = nbformat
        cls.nb = nbformat.read(NOTEBOOK_PATH, as_version=4)
        cls.code_cells = [c for c in cls.nb.cells if c.cell_type == "code"]

    def test_notebook_validates(self):
        self.nbformat.validate(self.nb)

    def test_no_error_outputs(self):
        errors = [
            (i, o.get("ename"))
            for i, c in enumerate(self.nb.cells)
            if c.cell_type == "code"
            for o in c.get("outputs", [])
            if o.get("output_type") == "error"
        ]
        self.assertEqual(errors, [])

    def test_every_code_cell_executed(self):
        unexecuted = [
            i
            for i, c in enumerate(self.nb.cells)
            if c.cell_type == "code" and c.get("execution_count") is None
        ]
        self.assertEqual(unexecuted, [])

    def test_source_has_no_sandbox_paths(self):
        for i, c in enumerate(self.nb.cells):
            self.assertNotIn("/working_dir", c.source, f"sandbox path in cell {i}")

    def test_export_targets_out_dir(self):
        export_cells = [c for c in self.code_cells if "to_csv(" in c.source]
        self.assertEqual(len(export_cells), 1)
        tree = ast.parse(export_cells[0].source)

        # out_csv must be OUT_DIR / "market_c_recommended_curves.csv". The check runs on the
        # syntax tree, so the quote style chosen by ruff format does not matter.
        assigned = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and [t.id for t in node.targets if isinstance(t, ast.Name)] == ["out_csv"]
        ]
        self.assertEqual(len(assigned), 1)
        target = assigned[0]
        assert isinstance(target, ast.BinOp)
        assert isinstance(target.op, ast.Div)
        self.assertEqual(ast.unparse(target.left), "OUT_DIR")
        self.assertEqual(ast.literal_eval(target.right), EXPORT_FILENAME)

        # The CSV is written from df_rec through out_csv, without a row index.
        writes = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "to_csv"
        ]
        self.assertEqual(len(writes), 1)
        func = writes[0].func
        assert isinstance(func, ast.Attribute)
        self.assertEqual(ast.unparse(func.value), "df_rec")
        self.assertEqual(ast.unparse(writes[0].args[0]), "out_csv")
        self.assertEqual(
            {k.arg: ast.literal_eval(k.value) for k in writes[0].keywords}, {"index": False}
        )


if __name__ == "__main__":
    unittest.main()
