# LTV take-home dataset

The dataset represents two mature markets (`A` and `B`) and one recently launched market (`C`). Segment aliases are consistent across markets: for example, `segment_aurora` in markets A and C represents the same acquisition segment. An alias that appears in only one market has no selected counterpart in the other supplied markets.

All VTD amounts are cumulative and denominated in the same anonymised currency unit. Negative values are valid observations and should not be treated as missing values.

## `market_c_user_level.parquet`

User-level data for market C, restricted to eight selected acquisition segments.

- `user_id`: anonymised user identifier.
- `segment`: anonymised acquisition segment.
- `days_observed`: number of days between the user's FTD and the snapshot date.
- `vtd_dN`: cumulative user VTD at horizon Dn.

Important: a user is eligible for a Dn historical calculation only when `days_observed >= n`. The source extract carries a value in later-horizon columns for immature users; those values must not be interpreted as observed Dn outcomes.

## `markets_ab_reference_curves.parquet`

The production-style reference curves for mature markets A and B are combined in this one file. It contains eight selected segments per market and all 17 horizons.

- `market`: anonymised mature market (`A` or `B`).
- `segment`: anonymised acquisition segment.
- `horizon_days`: VTD horizon in days.
- `ftd_count`: FTD sample available at that horizon in the source snapshot.
- `vtd`: supplied production-style cumulative VTD value.
- `value_type`: how the supplied value was obtained.
  - `observed`: historical observation. Use `ftd_count` to determine whether it met the 500-FTD threshold.
  - `extrapolated`: reconstructed using the production monotonicity and linear extrapolation framework.
- A missing `vtd` and `value_type` means no historical value was available and the segment could not be fitted.

The 17 horizons are D7, D14, D20, D30, D40, D50, D60, D90, D120, D150, D180, D210, D240, D270, D300, D330, and D360.
