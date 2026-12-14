# Market C LTV Runbook

This runbook explains how to set up the project, regenerate every deliverable, and verify the results. Commands run from the repository root unless stated otherwise. Each command shows its exit code and a key output line from the run recorded in section 8.

## 1. Purpose and deliverables

The project recommends cumulative Value to Date (VTD) curves for the eight segments of newly launched Market C, using user-level Market C history and the mature Market A and B reference curves.

| Deliverable | Location | Produced by |
| --- | --- | --- |
| Analysis notebook (executed) | `notebooks/market_c_ltv_analysis.ipynb` | `make notebook` (section 6.4) |
| Executive summary | `docs/executive_summary.md` | Hand-maintained; no command generates it |
| AI prompt record, JSONL | `docs/ai_prompt_log/ai_prompts_log.jsonl` | `market_c_ltv.prompt_log` (section 6.3) |
| AI prompt record, HTML viewer | `docs/ai_prompt_log/ai_prompts_log.html` | `market_c_ltv.prompt_log` (section 6.3) |
| AI prompt record, Markdown source | `docs/ai_prompt_log/ai_prompts_log.md` | Hand-maintained source for the two files above |
| Recommended curves CSV (136 rows) | `outputs/market_c_recommended_curves.csv` | `market_c_ltv.pipeline` (section 6.1) and the notebook |
| Segment summary CSV (8 rows) | `outputs/segment_summary.csv` | `market_c_ltv.pipeline` (section 6.1) |
| Charts (3 PNG files) | `outputs/charts/fig1_sample_support.png`, `fig2_outlier_impact.png`, `fig3_recommended_curves.png` | `market_c_ltv.charts` (section 6.2) |

## 2. Prerequisites

- macOS or Linux.
- uv 0.13.15 or newer. Verified with `uv 0.13.15`.
- No system Python is required. `.python-version` pins `3.12`, and uv provides a matching interpreter. Verified interpreter: CPython 3.12.10.
- Node and npm, for the Markdown and Mermaid checks only. Verified with Node `v26.15.0` and npm `11.21.3`. The repository does not pin a Node version.

```bash
uv --version
node --version
npm --version
```

Exit code `0` for each. Key output: `uv 0.13.15 (Homebrew 2026-12-12 aarch64-apple-darwin)`, `v26.15.0`, `11.21.3`.

## 3. Setup

```bash
uv sync --all-groups
```

Exit code `0`. Key output: `Installed 63 packages`.

`uv sync --all-groups` installs the project dependencies and every dependency group:

| Group | Packages added | Used for |
| --- | --- | --- |
| (default) | numpy, pandas, pyarrow, matplotlib | Pipeline, charts, prompt log |
| `dev` | pytest, ruff | Tests (section 7) and lint (section 7) |
| `notebook` | ipykernel, nbclient, nbconvert, nbformat | Notebook execution (section 6.4) and notebook tests |

```bash
npm ci
```

Exit code `0`. Installs the exact `package-lock.json` tree into `node_modules/` for `markdownlint-cli2` and `mermaid`. Run it once after cloning, and again after `package-lock.json` changes.

Run `uv sync --all-groups` once after cloning, and again after `uv.lock` changes.

## 4. Data and checksums

The inputs live in `input/` and are read-only:

- `input/market_c_user_level.parquet`: 15,338 Market C users across 8 segments; no duplicate `user_id` values and no nulls.
- `input/markets_ab_reference_curves.parquet`: 272 rows (136 per market) of Market A and B reference curves, 17 horizons, 8 segments per market.
- `input/DATA_DICTIONARY.md`: source documentation. The assignment brief is kept out of the repository (git-ignored) and is not in the manifest.

`input/SHA256SUMS` records the SHA-256 digest of the three files above. Verify them from inside `input/`, because the file names in the manifest are relative to that folder:

```bash
cd input && shasum -a 256 -c SHA256SUMS && cd ..
```

Exit code `0`. Key output: three `OK` lines, one per file (`market_c_user_level.parquet: OK` through `DATA_DICTIONARY.md: OK`).

Both parquet files must be present for the pipeline and charts. The pipeline locates them in this order (first match wins):

1. `--data-dir DIR`, if given on the command line.
2. The `MARKET_C_DATA_DIR` environment variable, if set and non-empty.
3. `./input` relative to the current directory.
4. `input/` in the project root (the folder that holds `pyproject.toml`).
5. `.` (the current directory).

When a path is given explicitly (step 1 or step 2), the path is strict. If it does not contain both parquet files, the command fails with `FileNotFoundError`. There is no fallback to later steps. Steps 3 to 5 are searched only when neither option is set, and a folder counts only if it holds both files.

Step 5 is code-only verified. It is not reached in the normal layout because `input/` exists at step 4.

## 5. Make targets

From `make help`, run in the fresh copy (section 8). Exit code `0`:

```text
  help           List available targets
  sync           Install all dependency groups (uv sync --all-groups)
  pipeline       Write recommended curves and segment summary CSVs to outputs/
  charts         Write the three figures to outputs/charts/
  prompt-log     Regenerate the prompt log JSONL and HTML from the Markdown source
  notebook       Re-execute the analysis notebook in place and normalize stream chunks
  reproduce      Regenerate every output in order: pipeline, charts, prompt log, notebook
  verify-repro   Run the reproducibility tests (byte-identical outputs and inputs)
  test           Run the full test suite
  lint           Check code with ruff (no fixes)
  format         Format code with ruff
  all            Pipeline, charts, prompt log, then tests
```

`make reproduce` runs the four regeneration steps in order. `make verify-repro` runs `tests/test_reproducibility.py` only. `make all` runs `pipeline`, `charts`, `prompt-log` and `test`; it does not run `notebook`.

The Makefile calls `uv run` without `--no-sync`, so a make target can trigger an environment sync. The commands in sections 6 and 7 use `--no-sync` to avoid this.

## 6. Commands for each step

Run each command from the repository root. The exit codes and key lines below come from the fresh-copy run in section 8.

### 6.1 Pipeline (recommendations and segment summary)

```bash
uv run --no-sync python -m market_c_ltv.pipeline
```

Writes `outputs/market_c_recommended_curves.csv` and `outputs/segment_summary.csv`. Use `--output-dir DIR` to write elsewhere, and `--data-dir DIR` to read another input folder.

Exit code `0`. Key output:

```text
Exported 136 rows to .../outputs/market_c_recommended_curves.csv
Exported 8 segment rows to .../outputs/segment_summary.csv
```

Scratch run (does not touch `outputs/`):

```bash
uv run --no-sync python -m market_c_ltv.pipeline --output-dir /tmp/mcltv_runbook/pipeline_out
```

Exit code `0`. Key output: `Exported 136 rows` and `Exported 8 segment rows`.

### 6.2 Charts

```bash
uv run --no-sync python -m market_c_ltv.charts
```

Writes three PNG files to `outputs/charts/`. The module sets the Agg backend itself, so no display is needed.

Exit code `0`. Key output: `Saved 3 charts to .../outputs/charts`.

### 6.3 Prompt log (JSONL and HTML)

```bash
uv run --no-sync python -m market_c_ltv.prompt_log
```

Reads `docs/ai_prompt_log/ai_prompts_log.md` and writes `ai_prompts_log.jsonl` and `ai_prompts_log.html` into the same folder. Use `--input FILE` and `--output-dir DIR` to override.

Exit code `0`. Key output: `Parsed 4 prompt records with 12 validation items`. Scratch run with `--output-dir /tmp/mcltv_runbook/prompt_out` also exits `0`.

If the Markdown is malformed, the command prints `error: ...` to stderr, writes no output, and exits `1`. Verified with a one-line file containing `no title here`: stderr `error: document has no H1 title`, exit `1`, and no output folder created.

### 6.4 Notebook execution

```bash
make notebook
```

The target runs two commands in sequence:

```bash
uv run jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.record_timing=False notebooks/market_c_ltv_analysis.ipynb
uv run --no-sync python scripts/normalize_notebook.py notebooks/market_c_ltv_analysis.ipynb
```

Why each part is there:

- `--ExecutePreprocessor.record_timing=False` keeps the cell timing metadata as stored. With the default setting, nbclient rewrites the timestamps in all 10 code cells on every run. Measured in a scratch copy: the default run changed only those timestamp fields (80 changed lines, all timestamps). With `record_timing=False` the timestamps stayed as stored.
- `scripts/normalize_notebook.py` merges consecutive stdout messages with the same stream name in each code cell. Jupyter may split one printed stream into several messages depending on timing. The text is identical, but the JSON bytes differ. The normalizer makes the output bytes deterministic.

Warning: `make notebook` overwrites the stored outputs of the notebook in place. It also rewrites `outputs/market_c_recommended_curves.csv`. Run it in a copy of the repository (section 8) unless you intend to replace the committed notebook.

Verified in the clean copy (section 8.3): `make reproduce` (its notebook step) and a second `make notebook` both exit `0`, and both produce `4d4fc4de85aef40c251e5b5196189baaecb8682c220c32529dd6a28d0b06c2dd` after normalization. The byte count that nbconvert prints before normalization is not stable: `1289341` in the first clean-copy run, `1289244` in the second clean-copy run and in the repository run. The normalizer merges the stream chunks, so the final file is the same. Key output: `[NbConvertApp] Writing <raw count> bytes to notebooks/market_c_ltv_analysis.ipynb`, then `normalized notebooks/market_c_ltv_analysis.ipynb`.

The notebook also prints `=== Recommended Market C VTD Summary by Segment ===` and the segment table. It exports the recommended curves CSV, which matches `outputs/market_c_recommended_curves.csv` byte for byte.

Kernel check (used by nbconvert):

```bash
uv run --no-sync jupyter kernelspec list
```

Exit code `0`. Key output: `python3    .../.venv/share/jupyter/kernels/python3`.

### 6.5 Full regeneration

```bash
make reproduce
```

Runs `pipeline`, `charts`, `prompt-log` and `notebook` in order. Exit code `0` in the fresh copy. Its last line is `normalized notebooks/market_c_ltv_analysis.ipynb`.

## 7. Lint and tests

### 7.1 Tests

```bash
uv run --no-sync python -m pytest -q
```

Exit code `0`. Key output: `98 passed, 488 subtests passed` in the fresh copy.

The 98 tests are spread across seven files:

| File | Tests | Checks |
| --- | ---: | --- |
| `tests/test_pipeline.py` | 41 | Data discovery, schema, maturity, framework, A/B reproduction, outlier diagnostics, tiers, golden CSV, CLI |
| `tests/test_docs_consistency.py` | 22 | Executive summary and prompt log numbers match the data and the outputs |
| `tests/test_prompt_log.py` | 17 | Prompt log parser, JSONL, HTML, CLI |
| `tests/test_charts.py` | 4 | Three figures are valid, not blank, and the CLI writes them |
| `tests/test_notebook.py` | 5 | Notebook validates, no error outputs, every code cell executed, no sandbox paths, export targets `outputs/` |
| `tests/test_reproducibility.py` | 5 | Regenerated pipeline, charts, prompt log and notebook match the committed outputs byte for byte; `input/SHA256SUMS` hashes match |
| `tests/test_normalize_notebook.py` | 4 | Stream-chunk merging and idempotence of `scripts/normalize_notebook.py` |

Run one file with `uv run --no-sync python -m pytest tests/test_prompt_log.py -q`. Run the reproducibility tests alone with `make verify-repro`, which exits `0` and reports `5 passed, 10 subtests passed`.

### 7.2 Lint

```bash
npm run lint:md
```

Exit code `0`. Key output: `Summary: 0 issues in 0 files`. Lints all Markdown files with `markdownlint-cli2` and the rules in `.markdownlint-cli2.jsonc`.

```bash
npm run check:mermaid
```

Exit code `0`. Key output: `6/6 mermaid blocks parsed`. Parses every Mermaid block in the Markdown files with the `mermaid` package from `package.json` (`scripts/check_mermaid.mjs`).

```bash
uv run --no-sync ruff check src tests
```

Exit code `0`. Key output: `All checks passed!`.

```bash
uv run --no-sync ruff check .
```

Exit code `0`. Key output: `All checks passed!`. The check covers `src/`, `tests/`, `scripts/` and the committed notebook. Every `zip()` in the notebook passes `strict=True`, so inputs of unequal length fail the notebook run instead of being truncated silently.

```bash
uv run --no-sync ruff format --check .
```

Exit code `0`. Key output: `20 files already formatted`. Do not run `ruff check --fix` or `ruff format` for verification; both rewrite files.

## 8. Reproducibility contract

### 8.1 What is verified

A fresh copy of the repository (section 8.2) was regenerated on this machine. These files are byte-identical to the committed files (sha256 match):

- `outputs/market_c_recommended_curves.csv`
- `outputs/segment_summary.csv`
- `outputs/charts/fig1_sample_support.png`, `fig2_outlier_impact.png`, `fig3_recommended_curves.png`
- `docs/ai_prompt_log/ai_prompts_log.jsonl`, `docs/ai_prompt_log/ai_prompts_log.html`
- `notebooks/market_c_ltv_analysis.ipynb` (after normalization, section 6.4)

The environment was uv 0.13.15 with Python 3.12.10 on macOS arm64. The exact package versions come from `uv.lock` (section 8.4).

### 8.2 What is not verified

- Other operating systems (Linux and other macOS versions were not run).
- Other Python builds and other uv versions.
- Other Node and npm versions.

`uv.lock`, `package-lock.json` and `.python-version` define the environment. Reproduction on another machine should use those files without changes.

### 8.3 Fresh-copy result

The clean copy holds only the files git would track. It was built from `git ls-files -co --exclude-standard` (38 entries; `.gitignore` excludes `.venv`, `node_modules`, `.pi`, the caches and `.DS_Store`), copied with `tar` into an empty directory. The commands ran in this order inside the clean copy:

| Command | Exit | Key output |
| --- | ---: | --- |
| `uv sync --all-groups` | 0 | `Installed 63 packages` |
| `npm ci` | 0 | installs from `package-lock.json` |
| `make reproduce` | 0 | `Exported 136 rows`, `Exported 8 segment rows`, `Saved 3 charts`, `Parsed 4 prompt records with 12 validation items`, last line `normalized notebooks/market_c_ltv_analysis.ipynb` |
| `make verify-repro` | 0 | `5 passed, 10 subtests passed` |
| `make notebook` (second run) | 0 | same notebook digest as after `make reproduce` |
| `shasum -a 256 -c SHA256SUMS` (inside `input/`) | 0 | three `OK` lines |
| `uv run --no-sync python -m pytest -q` | 0 | `98 passed, 488 subtests passed` |
| `uv run --no-sync ruff check .` | 0 | `All checks passed!` |
| `uv run --no-sync ruff format --check .` | 0 | `20 files already formatted` |
| `npm run lint:md` | 0 | `Summary: 0 issues in 0 files` |
| `npm run check:mermaid` | 0 | `6/6 mermaid blocks parsed` |

sha256 comparison, clean copy against the repository:

| File | sha256 match |
| --- | --- |
| `outputs/market_c_recommended_curves.csv` | yes |
| `outputs/segment_summary.csv` | yes |
| `outputs/charts/fig1_sample_support.png` | yes |
| `outputs/charts/fig2_outlier_impact.png` | yes |
| `outputs/charts/fig3_recommended_curves.png` | yes |
| `docs/ai_prompt_log/ai_prompts_log.jsonl` | yes |
| `docs/ai_prompt_log/ai_prompts_log.html` | yes |
| `notebooks/market_c_ltv_analysis.ipynb` | yes (`4d4fc4de85aef40c251e5b5196189baaecb8682c220c32529dd6a28d0b06c2dd`) |

All eight files match. The notebook digest is the same in the clean copy, in the repository, and across both clean-copy runs.

### 8.4 Pinned environment

Verified versions (from `uv sync --all-groups`, Python 3.12.10):

| Component | Version |
| --- | --- |
| Python | 3.12.10 (`.python-version` pins `3.12`) |
| uv | 0.13.15 |
| pandas | 3.1.2 |
| numpy | 2.5.5 |
| pyarrow | 26.0.1 |
| matplotlib | 3.11.2 |
| pytest | 9.2.0 |
| ruff | 0.17.7 |
| nbconvert | 7.18.0 |
| nbformat | 5.11.1 |
| nbclient | 0.11.0 |
| ipykernel | 7.4.0 |

`uv.lock` is the source of truth. The lock contains more than one version of some packages (for example numpy 2.2.6, 2.4.6, and 2.5.5), because it resolves per Python version marker. The verified environment uses the versions in the table. Do not run `uv lock` or `uv add` to reproduce; use the committed `uv.lock` through `uv sync --all-groups`.

## 9. Verification checklist

Run these after any regeneration. Each check was run in the fresh copy or in the repository, as stated.

- [ ] **Recommended CSV has 136 rows, 8 segments.** Command: `uv run --no-sync python -c "import pandas as pd; r=pd.read_csv('outputs/market_c_recommended_curves.csv'); print(len(r), r['segment'].nunique())"`. Expected: `136 8`.
- [ ] **CSV digest.** `shasum -a 256 outputs/market_c_recommended_curves.csv` → `9fb37c6065d8abd734415a4b30db060537d5cca5c5468b10be7d6cff54607a9f`.
- [ ] **Segment summary has 8 rows.** Command: `uv run --no-sync python -c "import pandas as pd; print(len(pd.read_csv('outputs/segment_summary.csv')))"`. Expected: `8`.
- [ ] **Segment summary digest.** `shasum -a 256 outputs/segment_summary.csv` → `b6d9adf4a090fa794c06d555eca0f71e00b4b42c79b0a00eddf8fda45a6b4223`.
- [ ] **D360 values.** Command: `uv run --no-sync python -c "import pandas as pd; s=pd.read_csv('outputs/segment_summary.csv'); print(s[['segment','D30','D60','D180','D360']].to_string(index=False))"`. Expected output:

  ```text
            segment   D30   D60  D180   D360
    segment_aurora  7.15 15.50 31.90  74.41
  segment_borealis  4.47  7.49 19.25  46.54
    segment_cobalt  9.29 12.06 16.82  26.65
      segment_dune 21.37 25.66 34.76  58.09
     segment_ember  4.26  6.85 17.44  27.26
     segment_fjord 12.10 12.10 67.96 147.19
     segment_grove   NaN   NaN   NaN    NaN
    segment_harbor 12.87 20.52 69.09 132.40
  ```

- [ ] **Three PNG charts with pixel sizes.** Command: `uv run --no-sync python -c "import matplotlib.image as m; [print(f, m.imread(f'outputs/charts/{f}.png').shape[1], 'x', m.imread(f'outputs/charts/{f}.png').shape[0]) for f in ['fig1_sample_support','fig2_outlier_impact','fig3_recommended_curves']]"`. Expected: `fig1_sample_support 2459 x 761`, `fig2_outlier_impact 2008 x 1249`, `fig3_recommended_curves 2235 x 2494`.
- [ ] **Chart digests.** fig1 `d25b2ad36a0a067b7d1b0820c7184cca3939addbb8373057afd145627fe70e84`, fig2 `0683ef71489a8ed53d9650a39bb5642c23d2df2876e45b2f138d026bce973e46`, fig3 `5868e7fb705deba2f12c06bf91f7f9c4f43b772ab6998b473f08534e2482710c`.
- [ ] **JSONL has 4 lines, each valid JSON; 12 validation items.** Command: `uv run --no-sync python -c "import json; L=open('docs/ai_prompt_log/ai_prompts_log.jsonl').read().splitlines(); print(len(L), sum(len(json.loads(x)['validation']) for x in L))"`. Expected: `4 12`.
- [ ] **Prompt log digests.** `shasum -a 256 docs/ai_prompt_log/*`: JSONL `27433f1b5254e78311dba61961094e23bad29539ba3ce67030b5907caa5a6c5e`, HTML `a05551c5a122594ad9cdd9ca981ebda674c3c7a5d3f4cc53e56c707d3d14d6eb`, Markdown `207ba842699026ccff13a3616f1d73278fb3cd56d2d489a8eb70529f7de1f607`.
- [ ] **Notebook digest.** `shasum -a 256 notebooks/market_c_ltv_analysis.ipynb` → `4d4fc4de85aef40c251e5b5196189baaecb8682c220c32529dd6a28d0b06c2dd`.
- [ ] **Notebook has zero error outputs and every code cell executed.** Command: `uv run --no-sync python -c "import nbformat; nb=nbformat.read('notebooks/market_c_ltv_analysis.ipynb', as_version=4); code=[c for c in nb.cells if c.cell_type=='code']; print(len(code), sum(1 for c in code if any(o.get('output_type')=='error' for o in c.get('outputs',[]))), sum(1 for c in code if c.execution_count is None))"`. Run in the fresh copy after `make reproduce`. Expected: `10 0 0` (10 code cells, 0 error outputs, 0 unexecuted).
- [ ] **Tests pass.** `uv run --no-sync python -m pytest -q` → `98 passed, 488 subtests passed`.
- [ ] **Lint.** `npm run lint:md` and `npm run check:mermaid` exit `0`. `uv run --no-sync ruff check .` and `uv run --no-sync ruff format --check .` exit `0`.

## 10. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `FileNotFoundError: --data-dir <path> is missing required input file(s): ...` | The `--data-dir` folder does not contain both parquet files. The path is strict and there is no fallback. Verified: `--data-dir /tmp/mcltv_runbook/nope` exits `1`. | Point `--data-dir` at the folder containing `market_c_user_level.parquet` and `markets_ab_reference_curves.parquet`, or omit it. |
| `FileNotFoundError: MARKET_C_DATA_DIR= <path> is missing required input file(s): ...` | `MARKET_C_DATA_DIR` is set but the folder is incomplete. The variable is strict. The message has a cosmetic space after `=`. Verified: exit `1`. | Unset the variable or correct it. |
| `FileNotFoundError: Could not locate ...` | None of the discovery candidates holds both files. Not reproduced. | Put the files in `./input`, set `MARKET_C_DATA_DIR`, or pass `--data-dir`. |
| `ModuleNotFoundError` for the project package or a dependency, or a missing notebook library such as `nbconvert` | The environment was not synced, or was synced without the `notebook` group. Verified: `uv run --no-sync python -m market_c_ltv.pipeline` run from `/tmp` without `--project` exits `1` with `No module named 'market_c_ltv'` (uv picked Python 3.14). The missing-library case was not reproduced. | Run `uv sync --all-groups` from the repository root. For runs from elsewhere, add `--project /path/to/repo` (next row). |
| `No such kernel named python3` (not reproduced) | The notebook kernel is not installed in the active environment. | Run `uv sync --all-groups`. `uv run --no-sync jupyter kernelspec list` should list `python3` under `.venv` (verified, exit `0`). |
| Matplotlib backend or display error (not reproduced) | The notebook uses the default matplotlib backend; it ran headless during verification. The chart module forces Agg itself. | Set `MPLBACKEND=Agg` before running the notebook on a headless machine. |
| `make notebook` overwrites outputs | The target rewrites the notebook's stored outputs and `outputs/market_c_recommended_curves.csv` in place. | Run it in a copy of the repository (section 8.3). The output bytes are reproducible after the normalizer step. |
| Running from another directory | `uv run` finds the project from the current directory. Outside the repository it uses a Python without the package. Input discovery uses the current directory first. | Use `uv run --no-sync --project /path/to/repo ...` from anywhere, or `cd` to the repository root. Verified: from `/tmp` with `--project`, the pipeline exits `0`. |
| `ruff check .` or `ruff format --check .` fails | A lint or format finding in `src/`, `tests/`, `scripts/` or the notebook. | Run `uv run --no-sync ruff check .` to list it and fix the source. A notebook source change needs `make notebook`, then `make verify-repro`, because the committed notebook bytes change. |
| `npm run lint:md` or `npm run check:mermaid` fails | `node_modules/` is missing or does not match `package-lock.json`. | Run `npm ci` from the repository root. |
| `shasum -a 256 -c SHA256SUMS` fails | An input file differs from the recorded digest, or the command ran outside `input/`. | Run from inside `input/`. If the file is correct, the digest in `SHA256SUMS` is stale. Do not change the input files. |

## 11. Output file map

```text
input/                                   read-only inputs (2 parquet files, 1 documentation file, SHA256SUMS)
src/market_c_ltv/pipeline.py             data loading, production framework, recommendations, CSVs
src/market_c_ltv/charts.py               three PNG diagnostic charts
src/market_c_ltv/prompt_log.py           prompt log Markdown to JSONL and HTML
scripts/normalize_notebook.py            merges split stdout messages in the executed notebook
scripts/check_mermaid.mjs                parses the Mermaid blocks in the Markdown files
tests/test_pipeline.py                   pipeline checks (41 tests)
tests/test_charts.py                     chart checks (4 tests)
tests/test_docs_consistency.py           document number checks (22 tests)
tests/test_notebook.py                   notebook checks (5 tests)
tests/test_prompt_log.py                 prompt log checks (17 tests)
tests/test_reproducibility.py            byte-identity checks for outputs and input digests (5 tests)
tests/test_normalize_notebook.py         normalizer checks (4 tests)
notebooks/market_c_ltv_analysis.ipynb    analysis notebook
outputs/market_c_recommended_curves.csv  recommended curves (136 rows)
outputs/segment_summary.csv              segment summary (8 rows)
outputs/charts/                          three PNG charts
docs/executive_summary.md                executive summary (hand-maintained)
docs/ai_prompt_log/                      prompt record: .md source, .jsonl, .html
pyproject.toml, uv.lock, .python-version dependencies, pinned lock, Python pin
package.json, package-lock.json          Markdown lint and Mermaid tooling, pinned for npm ci
.markdownlint-cli2.jsonc                 Markdown lint configuration
Makefile                                 convenience targets (section 5)
```
