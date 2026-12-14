# Market C Cumulative VTD (LTV) Curves

This project builds cumulative Value to Date (VTD) curves over 17 horizons (D7 to D360) for the eight acquisition segments of the newly launched Market C. It uses 15,338 user-level Market C records and the aggregated Market A and B reference curves. Each horizon is included only when enough users have matured to it (`days_observed >= n`, at least 500 FTDs). Where Market C lacks support, a documented tier rule substitutes mature Market A or B references, or marks the segment unavailable. The output is a recommended curve per segment and a segment summary, with the tier and confidence for each segment.

## Deliverables

| Deliverable | Location |
| :--- | :--- |
| Analysis notebook | [notebooks/market_c_ltv_analysis.ipynb](notebooks/market_c_ltv_analysis.ipynb) |
| Executive summary | [docs/executive_summary.md](docs/executive_summary.md) |
| AI prompt log (HTML viewer) | [docs/ai_prompt_log/ai_prompts_log.html](docs/ai_prompt_log/ai_prompts_log.html) |
| AI prompt log (JSONL) | [docs/ai_prompt_log/ai_prompts_log.jsonl](docs/ai_prompt_log/ai_prompts_log.jsonl) |
| AI prompt log (Markdown source) | [docs/ai_prompt_log/ai_prompts_log.md](docs/ai_prompt_log/ai_prompts_log.md) |
| Recommended curves (17 horizons x 8 segments) | [outputs/market_c_recommended_curves.csv](outputs/market_c_recommended_curves.csv) |
| Segment summary | [outputs/segment_summary.csv](outputs/segment_summary.csv) |
| Figure 1: sample support | [outputs/charts/fig1_sample_support.png](outputs/charts/fig1_sample_support.png) |
| Figure 2: outlier impact | [outputs/charts/fig2_outlier_impact.png](outputs/charts/fig2_outlier_impact.png) |
| Figure 3: recommended curves | [outputs/charts/fig3_recommended_curves.png](outputs/charts/fig3_recommended_curves.png) |

## Quick start

Requires `uv`. The Markdown and Mermaid checks also need Node and npm: run `npm ci` once, then `npm run lint:md` and `npm run check:mermaid`. Run all commands from the repository root.

```bash
make sync                                                   # uv sync --all-groups
uv run --no-sync python -m market_c_ltv.pipeline            # curves, segment summary, A/B check
uv run --no-sync python -m market_c_ltv.charts              # figures in outputs/charts
uv run --no-sync python -m market_c_ltv.prompt_log          # prompt log JSONL and HTML
uv run --no-sync pytest                                     # tests
make reproduce                                              # regenerate every output, including the notebook
make verify-repro                                           # check outputs are byte-identical to the committed files
make all                                                    # pipeline, charts, prompt-log, test
```

The pipeline reads `./input` by default. Use `--data-dir` or `MARKET_C_DATA_DIR` to point elsewhere.

## Headline D360 results

| Segment | D360 (VTD) | Tier | Confidence |
| :--- | ---: | :--- | :--- |
| aurora | 74.41 | Tier 1: Market C production | Medium-High |
| dune | 58.09 | Tier 1: Market C production | Medium-High |
| borealis | 46.54 | Tier 2: hybrid (C early + Market A) | Medium |
| cobalt | 26.65 | Tier 2: winsorised Market C production | Low-Medium |
| ember | 27.26 | Tier 3: A/B midpoint | Medium-High |
| fjord | 147.19 | Tier 3: Market B provisional | Low-Medium |
| harbor | 132.40 | Tier 3: Market B provisional | Low (Provisional) |
| grove | unavailable | Tier 4: unavailable | Unavailable |

Figures are from `outputs/segment_summary.csv`. The D30, D60, and D180 values are in the same file. The fjord D360 value (147.19) sits after a plateau at 67.96 from D180 to D330; the executive summary recommends 67.96 for planning until that jump is audited.

## Data flow

```mermaid
flowchart LR
  C["input/market_c_user_level.parquet"] --> P["pipeline.py: maturity, support, framework, tiers"]
  AB["input/markets_ab_reference_curves.parquet"] --> P
  P --> RC["outputs/market_c_recommended_curves.csv"]
  P --> SS["outputs/segment_summary.csv"]
  P --> CH["charts.py: 3 figures"]
  CH --> FIG["outputs/charts/*.png"]
  PL["docs/ai_prompt_log/ai_prompts_log.md"] --> PLG["prompt_log.py"]
  PLG --> PJ["ai_prompts_log.jsonl and .html"]
```

## Segment tier decision

```mermaid
flowchart TD
  Q1{"Market C N at least 500 through D180?"}
  Q2{"Market C N at least 500 through D150?"}
  Q3{"Market B has a value at D360?"}
  Q4{"Market A N at least 500 through D360?"}
  T1["Tier 1: production framework on Market C raw means"]
  T2["Tier 2: hybrid or winsorised Market C"]
  T3A["Tier 3: equal-weighted A/B midpoint"]
  T3B["Tier 3: Market B provisional"]
  T4["Tier 4: unavailable"]
  Q1 -->|"yes"| T1
  Q1 -->|"no"| Q2
  Q2 -->|"yes"| T2
  Q2 -->|"no"| Q3
  Q3 -->|"yes"| Q4
  Q3 -->|"no"| T4
  Q4 -->|"yes"| T3A
  Q4 -->|"no"| T3B
```

## Repository tree

```text
.
├── README.md
├── RUNBOOK.md
├── Makefile
├── pyproject.toml
├── input/                     read-only source parquet files
├── src/market_c_ltv/
│   ├── pipeline.py            loading, maturity, framework, tiers, CSV output
│   ├── charts.py              diagnostic and recommendation figures
│   └── prompt_log.py          prompt log Markdown to JSONL and HTML
├── notebooks/market_c_ltv_analysis.ipynb
├── scripts/                   notebook normalizer and Mermaid checker
├── tests/                     pipeline, figure, docs-consistency, notebook, normalizer, prompt-log and reproducibility tests
├── docs/
│   ├── ARCHITECTURE.md
│   ├── executive_summary.md
│   └── ai_prompt_log/
└── outputs/
    ├── market_c_recommended_curves.csv
    ├── segment_summary.csv
    └── charts/
```

## Further reading

- [RUNBOOK.md](RUNBOOK.md): operating steps.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): data, method, validation, limitations, and file map.
- [docs/executive_summary.md](docs/executive_summary.md): recommendation, rationale, and risks.
