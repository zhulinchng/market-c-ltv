"""Market C cumulative VTD (LTV) curve pipeline.

Implements strict horizon maturity filtering (days_observed >= n), 500-FTD
reliability auditing across Markets C, A, and B, exact reproduction of the
5-step production extrapolation framework, extreme-value leverage diagnostics,
and the 4-tier Market C curve recommendation engine.

Usage:
    python -m market_c_ltv.pipeline [--data-dir DIR] [--output-dir DIR]
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

HORIZONS: list[int] = [
    7,
    14,
    20,
    30,
    40,
    50,
    60,
    90,
    120,
    150,
    180,
    210,
    240,
    270,
    300,
    330,
    360,
]
FTD_THRESHOLD: int = 500

DATA_DIR_ENV_VAR = "MARKET_C_DATA_DIR"
C_FILENAME = "market_c_user_level.parquet"
AB_FILENAME = "markets_ab_reference_curves.parquet"
RECOMMENDED_CSV = "market_c_recommended_curves.csv"
SEGMENT_SUMMARY_CSV = "segment_summary.csv"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "outputs"

_INPUT_FILENAMES: tuple[str, str] = (C_FILENAME, AB_FILENAME)


def _missing_input_files(path: Path) -> list[str]:
    """Return the names of required input parquet files absent from ``path``."""
    return [name for name in _INPUT_FILENAMES if not (path / name).exists()]


def _require_input_files(path: Path, source: str) -> Path:
    """Return ``path`` if it holds both input files, otherwise raise FileNotFoundError."""
    missing = _missing_input_files(path)
    if missing:
        raise FileNotFoundError(
            f"{source} {path} is missing required input file(s): {', '.join(missing)}"
        )
    return path


def resolve_data_dir(data_dir: Path | None = None) -> Path:
    """Locate the directory containing the two input parquet files.

    Resolution order:
        1. ``data_dir`` argument; must contain both files or FileNotFoundError is raised.
        2. ``MARKET_C_DATA_DIR`` environment variable when set and non-empty; strict.
        3. ``./input``, then ``PROJECT_ROOT/input``, then ``.``; first directory
           containing both files wins.
    """
    if data_dir is not None:
        return _require_input_files(Path(data_dir), "--data-dir")

    env_value = os.environ.get(DATA_DIR_ENV_VAR)
    if env_value:
        return _require_input_files(Path(env_value), f"{DATA_DIR_ENV_VAR}=")

    for candidate in (Path("input"), PROJECT_ROOT / "input", Path(".")):
        if not _missing_input_files(candidate):
            return candidate

    raise FileNotFoundError(
        f"Could not locate {C_FILENAME} and {AB_FILENAME}. "
        f"Pass --data-dir, set {DATA_DIR_ENV_VAR}, or place the files in ./input."
    )


def load_datasets(data_dir: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load and validate Market C user-level data and Markets A/B reference curves."""
    root = resolve_data_dir(data_dir)
    df_c = pd.read_parquet(root / C_FILENAME)
    df_ab = pd.read_parquet(root / AB_FILENAME)

    required_c = {"user_id", "segment", "days_observed"} | {f"vtd_d{h}" for h in HORIZONS}
    missing_c = required_c - set(df_c.columns)
    if missing_c:
        raise ValueError(f"Market C dataset missing columns: {sorted(missing_c)}")

    required_ab = {"market", "segment", "horizon_days", "ftd_count", "vtd", "value_type"}
    missing_ab = required_ab - set(df_ab.columns)
    if missing_ab:
        raise ValueError(f"Markets A/B dataset missing columns: {sorted(missing_ab)}")

    return df_c, df_ab


def check_immature_leakage(
    df_c: pd.DataFrame, horizons: tuple[int, ...] = (7, 30, 60, 120, 180, 360)
) -> pd.DataFrame:
    """Quantify bias if immature users (days_observed < n) were not excluded."""
    rows = []
    for h in horizons:
        col = f"vtd_d{h}"
        elig = df_c.loc[df_c["days_observed"] >= h, col]
        imm = df_c.loc[df_c["days_observed"] < h, col]
        rows.append(
            {
                "horizon": f"D{h}",
                "eligible_ftds": len(elig),
                "immature_users": len(imm),
                "immature_nonzero": int((imm != 0).sum()),
                "eligible_mean_vtd": float(elig.mean()),
                "naive_all_users_mean": float(df_c[col].mean()),
                "bias_if_unfiltered": float(df_c[col].mean() - elig.mean()),
            }
        )
    return pd.DataFrame(rows)


def compute_market_c_observed(
    df_c: pd.DataFrame, ftd_threshold: int = FTD_THRESHOLD
) -> pd.DataFrame:
    """Compute Market C eligible FTD counts and observed VTD stats per segment/horizon."""
    records = []
    for seg in sorted(df_c["segment"].unique()):
        sub = df_c[df_c["segment"] == seg]
        for h in HORIZONS:
            elig = sub.loc[sub["days_observed"] >= h, f"vtd_d{h}"]
            n = len(elig)
            records.append(
                {
                    "segment": seg,
                    "horizon_days": h,
                    "ftd_count": n,
                    "reliable_500": n >= ftd_threshold,
                    "vtd_raw": float(elig.mean()) if n > 0 else np.nan,
                    "vtd_se": float(elig.std(ddof=1) / np.sqrt(n)) if n > 1 else np.nan,
                    "vtd_median": float(elig.median()) if n > 0 else np.nan,
                }
            )
    return pd.DataFrame(records)


def apply_production_framework(
    horizons: list[int],
    vtd_dict: dict[int, float],
    min_points: int = 4,
) -> tuple[dict[int, float], tuple[float, float]]:
    """Apply the 5-step production VTD curve methodology.

    Steps:
        1. Restrict to reliable observed {horizon: vtd} pairs.
        2. Enforce cumulative monotonicity on reliable historical points.
        3. Fit OLS linear trend when >= min_points reliable horizons exist.
        4. Extrapolate unsupported horizons with lower bound at 0.0.
        5. Enforce final non-decreasing constraint across all horizons.
    """
    rel_h = sorted(h for h, v in vtd_dict.items() if pd.notna(v))
    if not rel_h:
        return {h: np.nan for h in horizons}, (np.nan, np.nan)

    rel_v_mono = np.maximum.accumulate([vtd_dict[h] for h in rel_h])
    rel_map = dict(zip(rel_h, rel_v_mono, strict=True))

    if len(rel_h) < min_points:
        return {h: float(rel_map[h]) if h in rel_map else np.nan for h in horizons}, (
            np.nan,
            np.nan,
        )

    slope, intercept = np.polyfit(rel_h, rel_v_mono, 1)
    combined = [
        rel_map[h] if h in rel_map else max(0.0, float(intercept + slope * h)) for h in horizons
    ]
    combined_mono = np.maximum.accumulate(combined)
    return {h: float(v) for h, v in zip(horizons, combined_mono, strict=True)}, (
        float(slope),
        float(intercept),
    )


def verify_ab_extrapolations(
    df_ab: pd.DataFrame, ftd_threshold: int = FTD_THRESHOLD
) -> pd.DataFrame:
    """Verify our production implementation reproduces supplied A/B extrapolated curves."""
    rows = []
    for key, grp in df_ab.groupby(["segment", "market"]):
        seg, mkt = cast(tuple[str, str], key)
        grp = grp.sort_values("horizon_days")
        ext = grp[grp["value_type"] == "extrapolated"]
        obs = grp[(grp["value_type"] == "observed") & (grp["ftd_count"] >= ftd_threshold)]
        if len(ext) > 0 and len(obs) >= 4:
            pred_map, (slope, _) = apply_production_framework(
                HORIZONS, dict(zip(obs["horizon_days"], obs["vtd"], strict=True))
            )
            diffs = [
                abs(pred_map[h] - v) for h, v in zip(ext["horizon_days"], ext["vtd"], strict=True)
            ]
            rows.append(
                {
                    "segment": seg,
                    "market": mkt,
                    "reliable_obs_pts": len(obs),
                    "extrapolated_pts": len(ext),
                    "slope_per_day": slope,
                    "max_abs_diff": float(max(diffs)),
                }
            )
    return pd.DataFrame(rows)


def compute_outlier_diagnostics(
    df_c: pd.DataFrame,
) -> dict[str, tuple[pd.DataFrame, list[str]]]:
    """Quantify top-1/top-2 absolute-VTD user leverage and symmetric 0.5%/99.5% winsorization."""
    results: dict[str, tuple[pd.DataFrame, list[str]]] = {}
    for seg in sorted(df_c["segment"].unique()):
        sub = df_c[df_c["segment"] == seg].copy()
        max_abs = []
        for _, row in sub.iterrows():
            d = row["days_observed"]
            elig_cols = [f"vtd_d{h}" for h in HORIZONS if d >= h]
            max_abs.append(max(abs(row[c]) for c in elig_cols) if elig_cols else 0.0)
        sub["max_abs_elig"] = max_abs
        top2 = sub.nlargest(2, "max_abs_elig")["user_id"].tolist()

        rows = []
        for h in HORIZONS:
            elig = sub[sub["days_observed"] >= h]
            if len(elig) == 0:
                continue
            vals = elig[f"vtd_d{h}"]
            lo, hi = np.percentile(vals, [0.5, 99.5])
            rows.append(
                {
                    "horizon_days": h,
                    "N": len(elig),
                    "raw_mean": float(vals.mean()),
                    "ex_top1": float(elig[elig["user_id"] != top2[0]][f"vtd_d{h}"].mean())
                    if len(elig) > 1
                    else np.nan,
                    "ex_top2": float(elig[~elig["user_id"].isin(top2)][f"vtd_d{h}"].mean())
                    if len(elig) > 2
                    else np.nan,
                    "winsor_99": float(np.clip(vals, lo, hi).mean()),
                }
            )
        results[seg] = (pd.DataFrame(rows), top2)
    return results


def build_recommendations(
    df_c: pd.DataFrame,
    df_ab: pd.DataFrame,
    ftd_threshold: int = FTD_THRESHOLD,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate final 17-horizon Market C recommendations and a segment summary table.

    Raises:
        AssertionError: If a recommended curve is decreasing or negative.
        ValueError: If a Market C segment has no recommendation rule.
    """
    diag_cache = compute_outlier_diagnostics(df_c)
    c_segs = sorted(df_c["segment"].unique())

    def get_ab_dict(seg: str, mkt: str) -> dict[int, float]:
        sub = df_ab[(df_ab["segment"] == seg) & (df_ab["market"] == mkt)]
        return dict(zip(sub["horizon_days"], sub["vtd"], strict=True))

    rec_rows = []
    meta_rows = []

    for seg in c_segs:
        ddf, _ = diag_cache[seg]
        c_raw_map = dict(zip(ddf["horizon_days"], ddf["raw_mean"], strict=True))
        c_n_map = dict(zip(ddf["horizon_days"], ddf["N"], strict=True))
        c_w99_map = dict(zip(ddf["horizon_days"], ddf["winsor_99"], strict=True))
        a_map = get_ab_dict(seg, "A")
        b_map = get_ab_dict(seg, "B")

        if seg in ("segment_aurora", "segment_dune"):
            rel_dict = {h: c_raw_map[h] for h in HORIZONS if c_n_map.get(h, 0) >= ftd_threshold}
            rec_map, _ = apply_production_framework(HORIZONS, rel_dict)
            tier = "Tier 1: Market C Production"
            conf = "Medium-High"
        elif seg == "segment_borealis":
            early_h = [h for h in HORIZONS if h <= 50]
            early_mono = dict(
                zip(early_h, np.maximum.accumulate([c_raw_map[h] for h in early_h]), strict=True)
            )
            hybrid = [early_mono[h] if h <= 50 else a_map[h] for h in HORIZONS]
            rec_map = {
                h: float(v) for h, v in zip(HORIZONS, np.maximum.accumulate(hybrid), strict=True)
            }
            tier = "Tier 2: Hybrid (C Early + Market A)"
            conf = "Medium"
        elif seg == "segment_cobalt":
            rel_w99 = {h: c_w99_map[h] for h in HORIZONS if c_n_map.get(h, 0) >= ftd_threshold}
            rec_map, _ = apply_production_framework(HORIZONS, rel_w99)
            tier = "Tier 2: Winsorized Market C Production"
            conf = "Low-Medium"
        elif seg == "segment_ember":
            mid = np.maximum.accumulate([0.5 * (a_map[h] + b_map[h]) for h in HORIZONS])
            rec_map = dict(zip(HORIZONS, mid, strict=True))
            tier = "Tier 3: Mature Reference (A/B Midpoint)"
            conf = "Medium-High"
        elif seg == "segment_fjord":
            rec_map = {h: float(b_map[h]) for h in HORIZONS}
            tier = "Tier 3: Mature Reference (Market B Provisional)"
            conf = "Low-Medium"
        elif seg == "segment_harbor":
            rec_map = {h: float(b_map[h]) for h in HORIZONS}
            tier = "Tier 3: Mature Reference (Market B Provisional)"
            conf = "Low (Provisional)"
        elif seg == "segment_grove":
            rec_map = {h: np.nan for h in HORIZONS}
            tier = "Tier 4: Unavailable"
            conf = "Unavailable"
        else:
            raise ValueError(f"Unhandled segment: {seg}")

        # Integrity checks: non-decreasing and non-negative for all non-NaN curves
        valid_vals = [rec_map[h] for h in HORIZONS if pd.notna(rec_map[h])]
        if valid_vals:
            if not np.all(np.diff(valid_vals) >= -1e-9):
                raise AssertionError(f"Monotonicity violated for {seg}")
            if not np.all(np.array(valid_vals) >= 0.0):
                raise AssertionError(f"Negative VTD for {seg}")

        for h in HORIZONS:
            rec_rows.append(
                {
                    "segment": seg,
                    "horizon_days": h,
                    "recommended_vtd": round(rec_map[h], 2) if pd.notna(rec_map[h]) else np.nan,
                    "method_tier": tier,
                    "confidence": conf,
                    "market_c_ftd_count": int(c_n_map.get(h, 0)),
                    "market_c_raw_vtd": round(c_raw_map[h], 2)
                    if h in c_raw_map and pd.notna(c_raw_map[h])
                    else np.nan,
                }
            )

        meta_rows.append(
            {
                "segment": seg,
                "method_tier": tier,
                "D30": round(rec_map[30], 2) if pd.notna(rec_map[30]) else np.nan,
                "D60": round(rec_map[60], 2) if pd.notna(rec_map[60]) else np.nan,
                "D180": round(rec_map[180], 2) if pd.notna(rec_map[180]) else np.nan,
                "D360": round(rec_map[360], 2) if pd.notna(rec_map[360]) else np.nan,
                "confidence": conf,
            }
        )

    return pd.DataFrame(rec_rows), pd.DataFrame(meta_rows)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the report and write the recommended curves and segment summary CSVs."""
    parser = argparse.ArgumentParser(description="Generate Market C recommended VTD curves.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=f"Directory with parquet files (default: resolved from {DATA_DIR_ENV_VAR}, ./input).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for CSV output.",
    )
    args = parser.parse_args(argv)

    df_c, df_ab = load_datasets(args.data_dir)
    print(f"Loaded Market C ({len(df_c):,} users) and Markets A/B ({len(df_ab):,} rows).")

    print("\n=== Immature-User Leakage Check ===")
    print(check_immature_leakage(df_c).round(2).to_string(index=False))

    print("\n=== Production Framework Verification on A/B Extrapolations ===")
    print(verify_ab_extrapolations(df_ab).round(4).to_string(index=False))

    df_rec, df_meta = build_recommendations(df_c, df_ab)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    out_csv = args.output_dir / RECOMMENDED_CSV
    df_rec.to_csv(out_csv, index=False)
    segment_csv = args.output_dir / SEGMENT_SUMMARY_CSV
    df_meta.to_csv(segment_csv, index=False)

    print("\n=== Recommended Market C VTD Summary ===")
    print(df_meta.to_string(index=False))
    print(f"\nExported {len(df_rec)} rows to {out_csv.resolve()}")
    print(f"Exported {len(df_meta)} segment rows to {segment_csv.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
