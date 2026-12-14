# Record of AI Prompts & Validation Log

This log documents how AI assistance was used during the Market C LTV curve assignment, including the prompts issued, the analytical outputs obtained, and the independent verification and judgement applied to validate every result.

---

## Prompt 1 — Initial Data Audit & Schema Exploration

- **Prompt used:** *"Inspect `market_c_user_level.parquet` and `markets_ab_reference_curves.parquet`. Check shapes, nulls, segment overlap across markets A, B, and C, `days_observed` distributions, and compute Market C's eligible FTD counts and raw mean VTD across all 17 horizons using strict `days_observed >= n` filtering."*
- **AI output:** Generated an exploratory Python script returning user counts (`15,338` users across 8 segments), segment overlap matrix (identifying `segment_iris` and `segment_juniper` as A/B-only), and the full 8×17 FTD count and raw VTD tables.
- **Independent validation & judgement:**
  - Verified zero duplicate `user_id` rows and zero nulls in Market C.
  - Added an explicit **immature-user leakage check** comparing naive unfiltered means against `days_observed >= n` eligible means, confirming that 12,184 immature users at D180 carry non-zero values and would bias the overall mean from `13.87` down to `8.19`.
  - Audited `ftd_count` in Markets A and B and caught that three `value_type == 'observed'` curves (`borealis` B, `grove` A, `harbor` A) never reach the 500-FTD threshold.

## Prompt 2 — Extreme-Value Diagnostics & Cohort Consistency

- **Prompt used:** *"For each Market C segment, identify the top 5 users by absolute eligible VTD and quantify how removing the top 1 user, top 2 users, or applying symmetric 0.5%/99.5% winsorization changes the segment mean at every horizon. Also check `segment_dune` for cohort-composition drift between `[180, 269]` and `[270+]` cohorts."*
- **AI output:** Produced per-segment top-user tables and horizon-by-horizon comparisons of raw mean, standard error, ex-top-1, ex-top-2, and winsorized means.
- **Independent validation & judgement:**
  - Confirmed that `segment_borealis`'s negative plunge at D60–D150 is driven by a single user (`user_04812`, `-27.7k` to `-28.2k`), and `segment_cobalt`'s plunge at D120–D150 is driven by two users (`user_06403`, `-29.0k`; `user_12686`, `-9.3k`).
  - Rejected naive single-user deletion for `borealis` after verifying that removing *only* `-28.2k` (`user_04812`) while leaving `+11.1k` (`user_02377`) creates asymmetric upward bias (`D150 = 22.35` vs. `13.18` ex-top-2 and `14.79` in Market A).
  - Verified cohort drift in `segment_dune`: the `270d+` cohort (`N=217`) averaged `D180 = 14.62` vs. `43.81` for the `[180, 269]` cohort (`N=483`), reinforcing the decision to anchor `dune` at D210 (`N=643`).

## Prompt 3 — Production Framework Verification & Cross-Market Comparison

- **Prompt used:** *"Implement the 5-step production monotonicity + OLS linear extrapolation framework from `ASSIGNMENT_BRIEF.md` and verify it against the supplied `extrapolated` rows in `markets_ab_reference_curves.parquet`. Then compare Market C against Markets A and B on both level ratios (`C/A`, `C/B`) and D360 growth multipliers."*
- **AI output:** Implemented `apply_production_framework()`, validated it against Markets A/B, and computed scaling ratios and candidate D360 projections across all 8 segments.
- **Independent validation & judgement:**
  - Verified exact reproduction of all five extrapolated A/B curves with maximum absolute difference `<= 0.0074` (rounding precision), confirming zero implementation drift from production logic.
  - Checked `segment_cobalt` Market A `ftd_count` and caught that Market A is itself linearly extrapolated from D90–D360 (`N=379` at D90), ruling out Market A as an empirical long-term shape reference.
  - Checked `segment_fjord` Market B and flagged the abrupt jump from a 6-horizon plateau (`67.96` at D180–D330) to `147.19` at D360 (`N=549`) as an operational risk.
  - Finalized the 4-tier decision framework, explicitly leaving `segment_grove` unavailable (`NaN`) rather than forcing an unsupported estimate.

## Prompt 4 — Reproducible Notebook, Visualizations & Executive Summary

- **Prompt used:** *"Package the full analysis into a self-contained, reproducible Jupyter notebook (`market_c_ltv_analysis.ipynb`) with three clean diagnostic and recommendation charts, programmatic monotonicity/non-negativity assertions, a long-format CSV export (`market_c_recommended_curves.csv`), and a concise written summary."*
- **AI output:** Generated the notebook builder script, executed all cells end-to-end with embedded outputs and figures, exported the 136-row CSV, and drafted the executive summary.
- **Independent validation & judgement:**
  - Visually inspected every rendered figure to confirm legibility, clean legends, no overlapping annotations, and accurate callouts.
  - Ran automated assertions verifying non-negativity and cumulative monotonicity across all recommended curves and cross-checked every number in `executive_summary.md` against the executed notebook outputs and CSV.
