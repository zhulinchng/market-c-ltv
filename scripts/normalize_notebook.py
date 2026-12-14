"""Make executed notebooks byte-reproducible.

Jupyter may split one printed stream into several consecutive stdout messages
depending on timing. The text is identical, but the JSON differs. This script merges
consecutive stream outputs with the same name in every code cell, so two executions
of the same notebook produce the same bytes.

Usage: uv run --no-sync python scripts/normalize_notebook.py notebooks/market_c_ltv_analysis.ipynb
"""

import sys

import nbformat


def merge_streams(outputs):
    merged = []
    for out in outputs:
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and out.get("output_type") == "stream"
            and prev.get("output_type") == "stream"
            and prev.get("name") == out.get("name")
        ):
            prev["text"] = prev["text"] + out["text"]
        else:
            merged.append(out)
    return merged


def normalize(path):
    nb = nbformat.read(path, as_version=4)
    for cell in nb.cells:
        if cell.cell_type == "code" and cell.get("outputs"):
            cell.outputs = merge_streams(cell.outputs)
    nbformat.validate(nb)
    nbformat.write(nb, path)


if __name__ == "__main__":
    normalize(sys.argv[1])
    print("normalized", sys.argv[1])
