# Architecture: Market C Cumulative VTD Curves

## 1. Overview

**Problem.** Market C launched recently, so most of its users have too little history to observe cumulative VTD at long horizons. The task is to recommend cumulative VTD curves at 17 horizons (D7 to D360) for eight acquisition segments, using Market C user-level history and the mature Market A and B reference curves.

**Scope.** Eight Market C segments; horizons D7 to D360; two outputs (a per-segment, per-horizon curve and a segment summary with tier and confidence); the diagnostics that justify each choice; and reproducible figures and a prompt log.

**Decided.** For each segment, the recommended curve and its tier (1 to 4), method, and confidence, as recorded in `outputs/`. The 500-FTD reliability threshold and the maturity rule are applied throughout.

**Not decided.**

- Whether the linear extrapolation beyond the reliable window is correct (no source in the research supports one form over another; see section 8).
- The business use of the curves (bidding, budgets, or valuation caps). The executive summary recommends planning values for some segments, but that is a recommendation, not a pipeline output.
- The final tier choice for the Tier 2 segments and the fjord D360 jump. These are judgement calls recorded in the executive summary; the code dispatches by segment name and does not decide them.

## 2. Data

### Inputs (read-only, `input/`)

| File | Shape and keys | Notes |
| :--- | :--- | :--- |
| `market_c_user_level.parquet` | 15,338 rows, 20 columns: `user_id`, `segment`, `days_observed`, `vtd_d7` ... `vtd_d360` (17) | One row per user. Negative VTD values are valid observations. |
| `markets_ab_reference_curves.parquet` | 272 rows (136 per market A and B), long format: `market`, `segment`, `horizon_days`, `ftd_count`, `vtd`, `value_type` | Eight segments per market; 17 horizons. `value_type` is `observed` or `extrapolated`. |

The data dictionary states the rules the code depends on:

- A user is eligible for horizon `n` only when `days_observed >= n`. Later-horizon columns carry values for immature users, and those values are not observed outcomes.
- `ftd_count` gives the sample behind each reference value; the 500-FTD threshold is applied to it.
- A missing `vtd` and `value_type` means that no historical value was available and the segment could not be fitted.

### Maturity rule

Horizon `n` for segment `s` uses only Market C users with `days_observed >= n`. Without this filter the Market C mean is biased downward. Across all Market C users:

| Horizon | Eligible users | Immature users (non-zero) | Eligible mean | Naive mean (all users) | Bias if unfiltered |
| :--- | ---: | ---: | ---: | ---: | ---: |
| D180 | 2,193 | 13,145 (12,184) | 13.87 | 8.19 | -5.68 |
| D360 | 121 | 15,217 (14,247) | 66.01 | 8.68 | -57.33 |

### Verified invariants

- 15,338 users, no duplicate `user_id`, no nulls.
- Segment counts: aurora 6,227; borealis 5,599; cobalt 1,755; dune 913; ember 393; fjord 361; grove 71; harbor 19.
- `days_observed` ranges from 0 to 788 (median 89).
- Reference file: 272 rows, 136 per market, 17 horizons, 8 segments per market. Segments `iris` and `juniper` appear in the reference file but have no Market C counterpart.
- Observed reference rows with `ftd_count` below 500 occur only for B borealis (max 117), A grove (max 113), and A harbor (max 154).
- The production framework reproduces five supplied extrapolated curves (aurora A and B, borealis A, cobalt A, harbor B) with a maximum absolute difference of 0.0074.

## 3. Architecture

```mermaid
flowchart LR
  IN["input/ read-only parquet files"]
  subgraph PKG["src/market_c_ltv package"]
    PL["pipeline.py: framework, tiers, CSV output"]
    CH["charts.py: three figures"]
    PR["prompt_log.py: Markdown to JSONL and HTML"]
  end
  NB["notebooks/market_c_ltv_analysis.ipynb"]
  TS["tests/"]
  DOCS["docs/ and README"]
  OUT["outputs/ CSV and charts"]
  IN --> PL
  IN --> NB
  CH -->|"imports build_recommendations and HORIZONS"| PL
  PL --> OUT
  CH --> OUT
  NB -->|"exports recommended CSV"| OUT
  PR -->|"writes JSONL and HTML"| DOCS
  TS -.->|"checks notebook"| NB
  TS -.->|"checks prompt log"| PR
```

Dependency direction: `charts.py` depends on `pipeline.py`; `pipeline.py` depends on no other project module. `prompt_log.py` and the notebook are standalone. Tests depend on the notebook and `prompt_log.py`, and do not import `pipeline.py`. The notebook does not import the package; it repeats the pipeline logic.

## 4. Pipeline

```mermaid
flowchart TD
  A["1 Load and validate: required columns in both parquet files"]
  B["2 Maturity and eligibility: days_observed at least n per horizon, immature-user leakage check"]
  C["3 500-FTD support audit per segment and horizon"]
  D["4 Outlier diagnostics: top-2 users, ex-top-1, ex-top-2, winsorised means"]
  E["5 A/B verification: rerun framework on supplied observed points"]
  F["6 Tiering: per-segment method and confidence"]
  G["7 Integrity checks: non-decreasing and non-negative curves"]
  H["8 Outputs: recommended curves CSV and segment summary CSV"]
  A --> B --> C --> D --> E --> F --> G --> H
```

`main()` in `pipeline.py` runs stages 1 to 2 and 5 as printed reports, then `build_recommendations()` runs stages 3, 4, 6, and 7. Stage 7 raises `AssertionError` before any CSV is written, so a failed curve leaves no output.

## 5. Method

### S1: maturity filter

For each horizon `n`, a Market C user enters the sample only when `days_observed >= n`. The eligible sample size is `N`, and the raw mean is the eligible mean of `vtd_dn`.

### S2: reliability threshold

A Market C value is used only when `N >= 500` (`FTD_THRESHOLD`). This is a project convention. The research found no sourced minimum-sample-size rule for cumulative revenue curves (section 8).

### S3: five-step production framework

The framework is `apply_production_framework()`. Inputs are the reliable horizon values; the OLS fit is `y = a + b h`, where `h` is the horizon in days.

```mermaid
flowchart TD
  S1["Step 1: keep reliable observed points with N at least 500"]
  S2["Step 2: running maximum over reliable points (monotone pass)"]
  Q{"At least 4 reliable horizons?"}
  S3["Step 3: OLS fit y = a + b h on reliable points"]
  S4["Step 4: unsupported horizons take max of 0 and a + b h (zero floor)"]
  S5["Step 5: running maximum over all 17 horizons (monotone pass)"]
  NO["Fewer than 4 points: return reliable points only, NaN elsewhere"]
  S1 --> S2 --> Q
  Q -->|"yes"| S3 --> S4 --> S5
  Q -->|"no"| NO
```

- The **zero floor** is applied in step 4: extrapolated values below zero are set to zero.
- The **monotone passes** are steps 2 and 5. Step 2 enforces cumulative monotonicity on the reliable points; step 5 makes the full 17-horizon curve non-decreasing.
- The framework is applied directly to Market C raw means (aurora, dune), to winsorised means (cobalt), and to supplied A/B observed points for the verification in stage 5.

### S4: outlier diagnostics

`compute_outlier_diagnostics()` ranks each segment's users by the largest absolute VTD over their eligible horizons. It records:

- the top-2 users (`top2`);
- the eligible mean excluding the top-1 user (ex-top-1) and excluding the top-2 users (ex-top-2);
- a symmetric winsorised mean, with each horizon clipped at the 0.5 and 99.5 percentiles of that horizon's eligible values.

The diagnostics show leverage; only cobalt's curve uses the winsorised means. Winsorisation reduces variance but biases point estimates (section 8).

### S5: tier rules

Tiers are assigned in `build_recommendations()` by segment name. The rules below describe the code and the executive summary.

```mermaid
flowchart TD
  Q1{"Market C N at least 500 through D180?"}
  Q2{"Market C N at least 500 through D150?"}
  Q3{"Market B has a value at D360?"}
  Q4{"Market A N at least 500 through D360?"}
  T1["Tier 1: production framework on Market C raw means (aurora, dune)"]
  T2["Tier 2: hybrid or winsorised Market C (borealis, cobalt)"]
  T3A["Tier 3: equal-weighted A/B midpoint (ember)"]
  T3B["Tier 3: Market B provisional (fjord, harbor)"]
  T4["Tier 4: unavailable (grove)"]
  Q1 -->|"yes"| T1
  Q1 -->|"no"| Q2
  Q2 -->|"yes"| T2
  Q2 -->|"no"| Q3
  Q3 -->|"yes"| Q4
  Q3 -->|"no"| T4
  Q4 -->|"yes"| T3A
  Q4 -->|"no"| T3B
```

- **Tier 1 (aurora, dune):** Market C reliable through D180. Production framework on raw means. Confidence Medium-High.
- **Tier 2 (borealis):** Market C reliable through D150 but single users distort the late means. Market C observed means for D7 to D50 (cumulative maximum), then Market A values from D60, then a cumulative maximum over the whole curve. Confidence Medium.
- **Tier 2 (cobalt):** the same reliability, but the two extreme users pull D150 negative. Production framework on winsorised means for the reliable horizons (D7 to D150). Confidence Low-Medium.
- **Tier 3 (ember):** Market C never reaches N 500 (max 393); both A and B reliable through D360. Equal-weighted midpoint of A and B, then a cumulative maximum. Confidence Medium-High.
- **Tier 3 (fjord, harbor):** Market C below N 500; Market B supplies the curve as provisional. Harbor's Market A is not reliable (max N 154), so Market B is used alone. Confidence Low-Medium (fjord) and Low (harbor).
- **Tier 4 (grove):** no Market C support; Market A is observed only to D120 and Market B is absent. All horizons are NaN.

The choice between hybrid and winsorised for Tier 2 is a judgement recorded in the executive summary, not a rule in the code.

### S6: integrity checks

- **Monotone and non-negative.** Each segment's non-NaN recommended curve must be non-decreasing (tolerance 1e-9) and non-negative. Violations raise `AssertionError` before any CSV is written.
- **A/B verification.** `verify_ab_extrapolations()` reruns the framework on each supplied observed A/B series with at least four points at N 500 or more and compares it with the supplied extrapolated values. The maximum absolute difference is printed (0.0074 for aurora A).
- **Leakage report.** `check_immature_leakage()` prints the bias from unfiltered averages (section 2).
- **Output rounding.** Curves are rounded to two decimals with numpy.round, which rounds exact ties to even on the binary value. The ember D360 midpoint of 23.15 and 31.38 (27.265) is therefore written as 27.26. The notebook summary uses the same rounding. The notebook repeats the monotone and non-negative assertions on the exported curve.

## 6. Per-segment decision

| Segment | Tier and method | Confidence | Key evidence |
| :--- | :--- | :--- | :--- |
| aurora | 1: production framework on Market C raw; reliable D7 to D180, OLS extrapolation D210 to D360 | Medium-High | N 615 at D180. Two positive users (user_01782, user_04719) lift D120 by 15.36. Ex-top-2 D360 is 53.87 (sensitivity range 53.9 to 74.4). Recommended D360 74.41. |
| dune | 1: production framework on Market C raw; reliable D7 to D210, OLS extrapolation D240 to D360 | Medium-High | N 643 at D210. Raw D360 rests on N 116 and is not an input to the production curve; user_07420 contributes 60.44 of the raw 71.93 mean. Ex-top-1 production D360 is 47.80 (raw ex-top-1 D360 mean 11.59). Cohort drift: `days_observed >= 270` gives D180 14.62 (N 217) versus 43.81 for 180 to 269 (N 483). Recommended D360 58.09. |
| borealis | 2: Market C observed D7 to D50, Market A from D60 | Medium | Market C reliable to D150 (D180 N 496). Raw D150 is -3.73 because of user_04812; ex-top-1 22.35, ex-top-2 13.18, winsorised 11.38; Market A D150 14.79. Recommended D360 46.54. |
| cobalt | 2: production framework on winsorised Market C, D7 to D150 reliable | Low-Medium | Reliable to D150 (N 643; D180 N 373). Raw D150 -37.85 pulled down by user_06403 and user_12686; ex-top-2 D150 19.71. Production D360: raw 26.43, winsorised 26.65 (recommended), ex-top-2 38.23. Market A is reliable only to D60 (N 379 at D90). |
| ember | 3: equal-weighted A/B midpoint | Medium-High | Market C max N 393. Market A and B both reliable through D360 (N 1,423 and 4,217). A D360 23.15, B D360 31.38. Recommended D360 27.26. |
| fjord | 3: Market B provisional | Low-Medium | Market C max N 350. Market A absent. Market B N 549 at D360; flat at 67.96 from D180 to D330, then 147.19 at D360. Recommended D360 147.19; executive summary suggests 67.96 for planning. |
| harbor | 3: Market B provisional, low confidence | Low (Provisional) | Market C max N 19, dominated by user_15090 (raw D360 -71.17). Market A max N 154, not reliable. Market B N 1,322 at D7, 514 at D270; no local Market C validation. Recommended D360 132.40. |
| grove | 4: unavailable | Unavailable | Market C max N 70. Market A observed to D120 only (max N 113). Market B absent. All horizons NaN. |

## 7. Validation

**Automated tests** (`tests/`, run with `uv run --no-sync python -m pytest -q`): 98 tests and 488 subtests, all passing at the time of writing.

- `test_pipeline.py` (41 tests): data discovery and strict paths; schema validation; maturity boundaries; the 500-FTD flag; observed statistics; the immature-leakage calculation on a hand-computed example; the five framework steps on hand-computed inputs; the A/B reproduction; outlier diagnostics; recommendations (tiers, Market A and B pass-through, monotone and non-negative curves, the D360 regression values); the golden CSV; dataset invariants; the command-line entry point.
- `test_charts.py`: the three figures are written, are valid PNG files of reasonable size, are not blank, and the command-line entry point writes them.
- `test_docs_consistency.py`: the executive-summary segment table matches `outputs/segment_summary.csv`; the leakage and prompt-log figures match the data.
- `test_notebook.py`: the notebook validates against nbformat, has no error outputs, every code cell executed, contains no sandbox paths, and its export writes to `outputs/`.
- `test_prompt_log.py`: the parser on a fixture (nested bullets, special characters, missing and unknown fields raise); the real log record counts and titles; JSONL round trip; HTML escaping and structure; `main()` writes both outputs.
- `test_normalize_notebook.py` (4 tests): merging of consecutive stream outputs, unrelated outputs left alone, and idempotence of `scripts/normalize_notebook.py`.
- `test_reproducibility.py` (5 tests): the input files match `input/SHA256SUMS`; the pipeline, charts, prompt log and notebook export are regenerated and compared byte for byte with the committed outputs.

**Reproducibility checks** (in the repository): `test_reproducibility.py` regenerates the pipeline, charts, prompt log and notebook export and compares them byte for byte with the committed outputs, and `test_docs_consistency.py` guards the numbers quoted in the documents.

## 8. Limitations and assumptions

- **Linear extrapolation.** Beyond the reliable window, the production framework assumes constant daily VTD accrual, so the value is an OLS line through the reliable points. If retention decays faster than linear, aurora (74.41) and dune (58.09) overestimate D360 value. The research found no sourced comparison of linear versus power-law extrapolation, and no evidence that either is accurate. Practitioner sources describe power-law fits (RocketShip HQ, BillDog) and note that a power curve "never levels off" (RocketShip HQ). These sources are practitioner (secondary) and give no accuracy data.
- **No minimum-sample rule.** The 500-FTD threshold is a project convention. The research found no reliable minimum sample-size rule for cumulative revenue curves; the 385-user figure seen in one search summary is unsourced and is not used. Practitioner (secondary): the PMC review of survival-study methods (PMC7941573) contains no at-risk or minimum-n guidance.
- **Winsorisation bias.** Capping or winsorising reduces variance but biases point estimates. A GrowthBook simulation (practitioner, secondary) reports about -13% bias for a proportional effect when capping at the top 1%; the simulation was not reproduced. Optimizely's outlier documentation (practitioner, secondary) gives 99th percentile defaults and does not discuss bias. The GrowthBook post recommends capping for shipping decisions but not for forecasts or business cases (practitioner, secondary). Cobalt's recommended figure (26.65) is a winsorised planning value between 26.43 raw and 38.23 ex-top-2; the sensitivity range should be reported with it.
- **Cross-market transfer.** Market A and B differ by 2.5 to 5.3 times at D360 for the same alias (aurora B/A 5.3; dune B/A 2.5). Single-market transfers (borealis, fjord, harbor) assume Market C will behave like the borrowed market. A Tenjin ratio-transfer example (practitioner, secondary) uses one worked case with no error evaluation.
- **Single-user leverage.** Removing the most influential user changes a reliable (N 500 or more) segment mean by up to 30 percent (aurora, D120), 26 percent (dune), 180 percent (cobalt, D120) and 699 percent (borealis, D150, where the raw mean is near zero). Standard errors are large (aurora D120 SE 11.8 at N 2,016; cobalt D150 SE 47.2 at N 643).
- **Cohort composition.** Dune's older launch cohorts (`days_observed >= 270`) have much lower D180 value than the 180 to 269 cohort, so early traffic may not represent steady-state quality.
- **Segment-name dispatch.** Tier rules are hard-coded by segment name in `build_recommendations()`. A new segment fails with `ValueError` rather than receiving a rule.
- **Unaudited fjord jump.** Market B's D330 to D360 jump (67.96 to 147.19) is unexplained in the data.

Sources cited in this section (all practitioner, secondary):

- RocketShip HQ, "Calculate app LTV without a lifetime of data" (2019): <https://www.rocketshiphq.com/how-to-calculate-ltv-for-mobile-user-acquisition-without-a-lifetime-of-data/>
- BillDog, "Predicted LTV" docs: <https://billdog.io/docs/predictions>
- Tenjin, "LTV 201: A Simple Method for Forecasting" (2016): <https://tenjin.com/blog/ltv-201-a-simple-method-for-forecasting/>
- Optimizely, "Outlier management" docs: <https://docs.optimizely.com/feature-experimentation/docs/outlier-management>
- GrowthBook, "Should You Cap Outliers?" (2026): <https://www.growthbook.io/blog/cap-outliers-winsorization-ab-testing>
- PMC7941573, "Statistical issues and methods in designing and analyzing survival studies": <https://pmc.ncbi.nlm.nih.gov/articles/PMC7941573/>

## 9. File map

| Path | Role |
| :--- | :--- |
| `src/market_c_ltv/pipeline.py` | Loading, maturity, 500-FTD audit, production framework, A/B verification, outlier diagnostics, tiers, CSV output |
| `src/market_c_ltv/charts.py` | Three figures: sample support, outlier impact, recommended curves |
| `src/market_c_ltv/prompt_log.py` | Converts `docs/ai_prompt_log/ai_prompts_log.md` to JSONL and HTML |
| `notebooks/market_c_ltv_analysis.ipynb` | Standalone analysis notebook; exports the recommended CSV |
| `tests/test_notebook.py` | Notebook validity and export checks |
| `tests/test_prompt_log.py` | Prompt log parser, JSONL, HTML, and CLI tests |
| `tests/test_docs_consistency.py` | Document number checks against `outputs/` and the data |
| `tests/test_reproducibility.py` | Byte-identity checks for regenerated outputs and input digests |
| `tests/test_normalize_notebook.py` | Stream merging and idempotence of the notebook normalizer |
| `scripts/normalize_notebook.py` | Merges split stdout messages in the executed notebook so its bytes are reproducible |
| `scripts/check_mermaid.mjs` | Parses the Mermaid blocks in the Markdown files |
| `package.json`, `package-lock.json` | Markdown lint and Mermaid tooling, pinned for `npm ci` |
| `.markdownlint-cli2.jsonc` | Markdown lint configuration |
| `input/` | Read-only source files and data dictionary |
| `input/SHA256SUMS` | SHA-256 digests of the three input files (verify from inside `input/`) |
| `outputs/market_c_recommended_curves.csv` | 136 rows (8 segments x 17 horizons): recommended VTD, tier, confidence, Market C N and raw mean |
| `outputs/segment_summary.csv` | Eight rows: D30, D60, D180, D360, tier, confidence |
| `outputs/charts/fig1_sample_support.png` | Sample support heatmap |
| `outputs/charts/fig2_outlier_impact.png` | Outlier impact |
| `outputs/charts/fig3_recommended_curves.png` | Recommended curves |
| `docs/executive_summary.md` | Recommendation, rationale, risks, next steps |
| `docs/ai_prompt_log/` | Prompt log: Markdown source, JSONL, HTML viewer |
| `docs/ARCHITECTURE.md` | This document |
| `README.md` | Overview, deliverables, quick start, headline results |
| `Makefile`, `pyproject.toml` | Commands and project configuration |
