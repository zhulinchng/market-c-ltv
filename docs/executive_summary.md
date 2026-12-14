# Market C Cumulative VTD (LTV) Curves — Executive Summary

## Objective & Guiding Approach

This recommendation establishes cumulative Value to Date (VTD) curves across 17 horizons (`D7`–`D360`) for all eight acquisition segments in newly launched **Market C**, using user-level Market C history (`15,338` users) and aggregated production curves from mature **Markets A and B**.

To stay practical, auditable, and aligned with existing operations, we keep the **5-step production framework** (`N >= 500` FTDs, cumulative monotonicity, OLS linear extrapolation with `>= 4` reliable points, zero lower bound, final non-decreasing pass) as our default baseline and deviate only where data diagnostics prove insufficient sample support or severe single-user distortion.

Two foundational data checks govern every decision below:

1. **Strict horizon maturity (`days_observed >= n`):** Immature users carry populated values in later-horizon columns. Ignoring maturity filtering shifts the aggregate Market C mean by `-5.68` at D180 (`8.19` naive vs. `13.87` eligible) and `-57.33` at D360 (`8.68` vs. `66.01`).
2. **Consistent 500-FTD audit across Markets A & B:** Three mature-market curves labeled `observed` never meet the 500-FTD reliability bar (`segment_borealis` Market B max `N=117`, `segment_grove` Market A max `N=113`, `segment_harbor` Market A max `N=154`). Excluding them prevents borrowing noisy reference curves.

---

## Recommended Approach & Key Results by Segment

| Segment | Tier & Recommended Method | Reliable Market C Horizon | Rec D30 | Rec D60 | Rec D180 | Rec D360 | Confidence |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| **aurora** | **Tier 1:** Market C production framework (D7–D180 obs + OLS D210–D360) | D180 (`N=615`) | 7.15 | 15.50 | 31.90 | **74.41** | Medium–High |
| **dune** | **Tier 1:** Market C production framework (D7–D210 obs + OLS D240–D360) | D210 (`N=643`) | 21.37 | 25.66 | 34.76 | **58.09** | Medium–High |
| **borealis** | **Tier 2:** Hybrid — Market C observed D7–D50 + Market A reference D60–D360 | D150 (`N=1,080`)* | 4.47 | 7.49 | 19.25 | **46.54** | Medium |
| **cobalt** | **Tier 2:** Symmetric 0.5%/99.5% winsorized Market C (D7–D150) + OLS D180–D360 | D150 (`N=643`)* | 9.29 | 12.06 | 16.82 | **26.65** | Low–Medium |
| **ember** | **Tier 3:** Equal-weighted midpoint of Markets A & B (both `N>=1,423` through D360) | None (max `N=393`) | 4.26 | 6.85 | 17.44 | **27.26** | Medium–High |
| **fjord** | **Tier 3:** Market B reference curve (provisional proxy; flag D360 jump) | None (max `N=350`) | 12.10 | 12.10 | 67.96 | **147.19**† | Low–Medium |
| **harbor** | **Tier 3:** Market B reference curve (low-confidence provisional prior; excludes A) | None (max `N=19`) | 12.87 | 20.52 | 69.09 | **132.40** | Low (Provisional) |
| **grove** | **Tier 4:** **Unavailable (`NaN`)** across all horizons D7–D360 | None (max `N=70`) | — | — | — | **—** | Unavailable |

*\*`borealis` and `cobalt` meet `N>=500` through D150, but extreme users corrupt naive production extrapolation (`borealis`: one extreme negative user, `user_04812`, and one extreme positive user, `user_02377`; `cobalt`: two extreme negative users).*  
*†`fjord` Market B sits on a flat plateau of `67.96` from D180–D330 before jumping to `147.19` at D360 (`N=549`). Use `67.96` for conservative media bidding until audited.*

### Segment-Level Rationale & Extreme-Value Quantification

- **`segment_aurora` (Tier 1 — D360 = 74.41):** Strong local support through D180 (`N=615`). Markets A (`32.24`) and B (`171.63`) diverge by 5x in level so direct transfer is invalid, yet scaling Market C's D180 anchor (`31.90`) by the D180-to-D360 growth multipliers of Market A (`2.44`) and Market B (`2.02`) gives `77.97` and `64.42`, which bracket our `74.41` estimate. Both endpoints are supplied extrapolations (Market A from D270, Market B from D240). Two positive whales (`user_01782` at `+19,519`, `user_04719` at `+11,475`) lift D120 by `+15.36`; because positive whales are genuine revenue drivers, we retain them and report `[53.9, 74.4]` as the ex-top-2 sensitivity range.
- **`segment_dune` (Tier 1 — D360 = 58.09):** Strongest maturity in Market C (`N>=500` through D210). Market C sits neatly between Market A (`33.67`) and Market B (`82.67`), and scaling D210 by A (`45.00`) and B (`59.07`) growth shapes validates `58.09`. Stopping at D210 avoids both an unsupported cohort-composition drop at D270–D330 (`days_observed >= 270` averaged `D180=14.62` vs. `43.81` for `[180–269]`) and a single-user spike at D360 (`user_07420`, `+7,011`, contributes `+60.44` of the raw `71.93` mean at `N=116`). Removing `user_07420` before the production fit gives a D360 of `47.80`; the raw ex-top-1 D360 mean is `11.59`.
- **`segment_borealis` (Tier 2 — D360 = 46.54):** From D7–D50 (`N>=3,387`), Market C tracks Market A closely (median `C/A = 1.02x`; per-horizon ratios range from `0.69x` to `1.86x`). At D60, a single user (`user_04812`, `-27,657` to `-28,213`) flips D60–D150 negative (including `user_04812` lowers the D150 mean by `26.08`), collapsing naive production D360 to `7.11`. Deleting *only* `user_04812` while keeping positive whale `user_02377` (`+11,052`) creates upward selection bias (`D150=22.35`), whereas removing both (`13.18`) or symmetric winsorization (`11.38`) aligns with Market A (`14.79`). Transitioning from Market C observed (D7–D50) to Market A (D60–D270, `N=28.5k->1.2k`; D300–D360 are Market A extrapolations) avoids arbitrary user deletion while preserving full Market C early history. Its D360 value (`46.54`) is Market A's supplied extrapolation.
- **`segment_cobalt` (Tier 2 — D360 = 26.65):** Market C grows cleanly through D60 (`5.13 -> 14.08`; ~`1.9x` Market A at D60, median `2.1x` across D7–D60), then two users (`user_06403` at `-29,014` and `user_12686` at `-7,954` on D150, `-9,324` on D120) pull D150 down by `-57.55` to `-37.85`. Crucially, Market A itself only has `N>=500` through D60 (`N=379` at D90) and is linearly extrapolated from D90–D360 (`37.04`), so Market A cannot supply empirical long-term shape. Symmetric 0.5%/99.5% winsorization across all 10 reliable horizons (D7–D150) treats both tails equally without cherry-picking users, yielding a conservative `D360 = 26.65` (with upside sensitivity `38.23` excluding the two negative users).
- **`segment_ember` (Tier 3 — D360 = 27.26):** Market C never hits 500 FTDs (max `N=393`), while Markets A (`23.15`) and B (`31.38`) are both fully observed (`N>=1,423`) through D360 and closely aligned. Early Market C observations (D14 and D20) sit inside the A/B corridor, but from D30 to D120 they sit below both markets, and D150 (`N=48`) is above both. The equal-weighted midpoint is therefore a judgement rather than a validated proxy.
- **`segment_fjord` (Tier 3 — D360 = 147.19, D330 = 67.96):** Market C has `N<=350` and Market A is absent. Market B is observed through D360 (`N=549`), but more than doubles (`2.17x`) from a 6-horizon plateau (`67.96` at D180–D330) to `147.19` at D360. We supply Market B provisionally while flagging `67.96` as the prudent planning cap.
- **`segment_harbor` (Tier 3 — D360 = 132.40):** Market C (`N<=19`, dominated by `user_15090` at `-397.54`) and Market A (`N<=154`, noisy `310.08`) both fail the 500-FTD threshold. Market B (`N=1,322` down to `514` at D270) is the only valid prior, but carries zero local Market C validation — treat as provisional or hold bids until local scale grows. Market B's D300–D360 values (`110.80` to `132.40`) are supplied extrapolations (`N=427` down to `226`), so the `132.40` D360 figure is extrapolated, not observed.
- **`segment_grove` (Tier 4 — Unavailable):** Neither Market C (`N<=70`) nor Market A (`N<=113`, `NaN` past D120) reaches 500 FTDs, and Market B is absent. Leaving all horizons unavailable avoids manufacturing false precision.

---

## Most Important Risks, Assumptions & Recommended Next Steps

1. **Heavy-tailed user variance:** Removing the most influential user changes a reliable (`N>=500`) segment mean by up to `30%` (`aurora`), `26%` (`dune`), `180%` (`cobalt`, D120) and `699%` (`borealis`, D150, where the raw mean is near zero). Standard errors remain large even at `N=2,016` (`SE=11.8`, `aurora` D120) and `N=643` (`SE=47.2`, `cobalt` D150). Business decisions (especially CPA bidding) should incorporate the reported sensitivity ranges, not just point estimates.
2. **Linear extrapolation bias past D180:** The production framework assumes constant daily VTD accrual from the observed window through D360. If retention decays faster in Market C than linear trends imply, `aurora` (`74.41`) and `dune` (`58.09`) could overestimate true D360 LTV.
3. **Cross-market transferability:** Mature markets can differ by `2.5x` to `5.3x` at D360 for the same segment alias (`aurora` B/A `5.3x`; `dune` B/A `2.5x`). Single-market transfers (`borealis`, `fjord`, `harbor`) assume Market C will behave like the borrowed market and must be re-anchored as soon as Market C reaches `N>=500` at D90–D180.
4. **Cohort composition drift:** In `segment_dune`, older launch cohorts (`days_observed >= 270`) show materially lower D30/D180 VTD than newer cohorts (`[180–269]`), indicating that early launch traffic may not represent steady-state acquisition quality.
5. **Operational next steps:** (a) Audit Market B's `segment_fjord` D360 jump (`67.96 -> 147.19`); (b) set automated refresh triggers to migrate `ember` (`N=393`) and `fjord` (`N=350`) to Market C data once they pass `N>=500`; and (c) review `borealis` and `cobalt` quarterly as larger samples dilute single-user tail events.
