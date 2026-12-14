"""Tests for market_c_ltv.pipeline: discovery, validation, maths, data invariants, and CLI.

Usage:
    uv run --no-sync python -m pytest tests/test_pipeline.py -q
"""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from market_c_ltv.pipeline import (
    AB_FILENAME,
    C_FILENAME,
    DATA_DIR_ENV_VAR,
    FTD_THRESHOLD,
    HORIZONS,
    RECOMMENDED_CSV,
    SEGMENT_SUMMARY_CSV,
    apply_production_framework,
    build_recommendations,
    check_immature_leakage,
    compute_market_c_observed,
    compute_outlier_diagnostics,
    load_datasets,
    main,
    resolve_data_dir,
    verify_ab_extrapolations,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = REPO_ROOT / "input"
GOLDEN_CSV = REPO_ROOT / "outputs" / "market_c_recommended_curves.csv"

EXPECTED_SEGMENTS = [
    "segment_aurora",
    "segment_borealis",
    "segment_cobalt",
    "segment_dune",
    "segment_ember",
    "segment_fjord",
    "segment_grove",
    "segment_harbor",
]
EXPECTED_TIERS = {
    "segment_aurora": "Tier 1: Market C Production",
    "segment_dune": "Tier 1: Market C Production",
    "segment_borealis": "Tier 2: Hybrid (C Early + Market A)",
    "segment_cobalt": "Tier 2: Winsorized Market C Production",
    "segment_ember": "Tier 3: Mature Reference (A/B Midpoint)",
    "segment_fjord": "Tier 3: Mature Reference (Market B Provisional)",
    "segment_harbor": "Tier 3: Mature Reference (Market B Provisional)",
    "segment_grove": "Tier 4: Unavailable",
}
EXPECTED_D360 = {
    "segment_aurora": 74.41,
    "segment_borealis": 46.54,
    "segment_cobalt": 26.65,
    "segment_dune": 58.09,
    "segment_ember": 27.26,
    "segment_fjord": 147.19,
    "segment_harbor": 132.40,
    "segment_grove": np.nan,
}
REC_COLUMNS = [
    "segment",
    "horizon_days",
    "recommended_vtd",
    "method_tier",
    "confidence",
    "market_c_ftd_count",
    "market_c_raw_vtd",
]
AB_PAIRS = {
    ("segment_aurora", "A"),
    ("segment_aurora", "B"),
    ("segment_borealis", "A"),
    ("segment_cobalt", "A"),
    ("segment_harbor", "B"),
}


def c_frame(records: list[tuple[str, str, int, dict[int, float]]]) -> pd.DataFrame:
    """Build a Market C user-level frame; unspecified horizon columns default to 0.0."""
    rows = []
    for user_id, segment, days, values in records:
        row: dict[str, object] = {"user_id": user_id, "segment": segment, "days_observed": days}
        row.update({f"vtd_d{h}": float(values.get(h, 0.0)) for h in HORIZONS})
        rows.append(row)
    return pd.DataFrame(rows)


def ab_frame(records: list[tuple[str, str, int, int | None, float, str]]) -> pd.DataFrame:
    """Build a Markets A/B reference frame from (market, segment, horizon, ftd, vtd, type)."""
    return pd.DataFrame(
        records,
        columns=["market", "segment", "horizon_days", "ftd_count", "vtd", "value_type"],
    ).astype({"ftd_count": "Int64"})


@contextlib.contextmanager
def isolated_discovery(cwd: Path) -> Iterator[None]:
    """Run from ``cwd`` with the data-dir environment variable unset."""
    previous = os.getcwd()
    with patch.dict(os.environ):
        os.environ.pop(DATA_DIR_ENV_VAR, None)
        os.chdir(cwd)
        try:
            yield
        finally:
            os.chdir(previous)


def write_inputs(directory: Path, df_c: pd.DataFrame, df_ab: pd.DataFrame) -> Path:
    df_c.to_parquet(directory / C_FILENAME, index=False)
    df_ab.to_parquet(directory / AB_FILENAME, index=False)
    return directory


class DataDiscoveryTests(unittest.TestCase):
    def test_explicit_dir_missing_ab_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            c_frame([("u1", "segment_x", 30, {})]).to_parquet(tmp_path / C_FILENAME)
            with self.assertRaisesRegex(FileNotFoundError, AB_FILENAME):
                resolve_data_dir(tmp_path)

    def test_explicit_dir_missing_c_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ab_frame([]).to_parquet(tmp_path / AB_FILENAME)
            with self.assertRaisesRegex(FileNotFoundError, C_FILENAME):
                resolve_data_dir(tmp_path)

    def test_explicit_dir_wins_over_env_var(self):
        with tempfile.TemporaryDirectory() as env_tmp, tempfile.TemporaryDirectory() as arg_tmp:
            write_inputs(Path(arg_tmp), c_frame([]), ab_frame([]))
            with patch.dict(os.environ, {DATA_DIR_ENV_VAR: env_tmp}):
                self.assertEqual(resolve_data_dir(Path(arg_tmp)), Path(arg_tmp))

    def test_env_var_is_honoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_inputs(Path(tmp), c_frame([]), ab_frame([]))
            with patch.dict(os.environ, {DATA_DIR_ENV_VAR: tmp}):
                self.assertEqual(resolve_data_dir(), Path(tmp))

    def test_env_var_is_strict(self):
        with tempfile.TemporaryDirectory() as empty, tempfile.TemporaryDirectory() as cwd:
            with isolated_discovery(Path(cwd)), patch.dict(os.environ, {DATA_DIR_ENV_VAR: empty}):
                # The repository input folder exists, but a bad env var must not fall back to it.
                with self.assertRaisesRegex(FileNotFoundError, DATA_DIR_ENV_VAR):
                    resolve_data_dir()

    def test_default_discovery_finds_repository_input(self):
        with tempfile.TemporaryDirectory() as cwd, isolated_discovery(Path(cwd)):
            self.assertEqual(resolve_data_dir().resolve(), INPUT_DIR.resolve())

    def test_empty_env_var_is_treated_as_unset(self):
        with tempfile.TemporaryDirectory() as cwd, isolated_discovery(Path(cwd)):
            os.environ[DATA_DIR_ENV_VAR] = ""
            self.assertEqual(resolve_data_dir().resolve(), INPUT_DIR.resolve())

    def test_no_candidate_directory_raises(self):
        with tempfile.TemporaryDirectory() as cwd, isolated_discovery(Path(cwd)):
            with patch("market_c_ltv.pipeline.PROJECT_ROOT", Path(cwd)):
                with self.assertRaisesRegex(FileNotFoundError, "Could not locate"):
                    resolve_data_dir()


class SchemaValidationTests(unittest.TestCase):
    def test_missing_market_c_column_is_named(self):
        df_c = c_frame([("u1", "segment_x", 30, {})]).drop(columns=["vtd_d30"])
        df_ab = ab_frame([("A", "segment_x", 7, 600, 1.0, "observed")])
        with tempfile.TemporaryDirectory() as tmp:
            write_inputs(Path(tmp), df_c, df_ab)
            with self.assertRaisesRegex(ValueError, "Market C.*vtd_d30"):
                load_datasets(Path(tmp))

    def test_missing_ab_column_is_named(self):
        df_c = c_frame([("u1", "segment_x", 30, {})])
        df_ab = ab_frame([("A", "segment_x", 7, 600, 1.0, "observed")]).drop(columns=["value_type"])
        with tempfile.TemporaryDirectory() as tmp:
            write_inputs(Path(tmp), df_c, df_ab)
            with self.assertRaisesRegex(ValueError, "Markets A/B.*value_type"):
                load_datasets(Path(tmp))


class MaturityTests(unittest.TestCase):
    def test_eligibility_boundary_is_inclusive_for_every_horizon(self):
        for h in HORIZONS:
            with self.subTest(horizon=h):
                df_c = c_frame(
                    [
                        ("at_boundary", "segment_x", h, {h: 10.0}),
                        ("one_day_short", "segment_x", h - 1, {h: 100.0}),
                    ]
                )
                observed = compute_market_c_observed(df_c)
                mask = (observed["segment"] == "segment_x") & (observed["horizon_days"] == h)
                row = observed[mask].iloc[0]
                self.assertEqual(int(row["ftd_count"]), 1)
                self.assertEqual(float(row["vtd_raw"]), 10.0)

    def test_leakage_boundary_at_30_days(self):
        df_c = c_frame(
            [
                ("at_boundary", "segment_x", 30, {30: 10.0}),
                ("one_day_short", "segment_x", 29, {30: 100.0}),
            ]
        )
        row = check_immature_leakage(df_c, horizons=(30,)).iloc[0]
        self.assertEqual(int(row["eligible_ftds"]), 1)
        self.assertEqual(int(row["immature_users"]), 1)
        self.assertEqual(float(row["eligible_mean_vtd"]), 10.0)


class ReliabilityFlagTests(unittest.TestCase):
    def test_500_ftd_flag_is_inclusive_at_500_and_false_at_499(self):
        records = [(f"full_{i}", "segment_full", 400, {7: 1.0}) for i in range(500)]
        records += [(f"short_{i}", "segment_short", 400, {7: 1.0}) for i in range(499)]
        observed = compute_market_c_observed(c_frame(records))
        d7 = observed[observed["horizon_days"] == 7].set_index("segment")
        self.assertEqual(int(d7.loc["segment_full", "ftd_count"]), 500)
        self.assertTrue(bool(d7.loc["segment_full", "reliable_500"]))
        self.assertEqual(int(d7.loc["segment_short", "ftd_count"]), 499)
        self.assertFalse(bool(d7.loc["segment_short", "reliable_500"]))
        self.assertEqual(FTD_THRESHOLD, 500)


class ObservedStatisticsTests(unittest.TestCase):
    def test_mean_median_and_standard_error_on_three_users(self):
        df_c = c_frame(
            [
                ("u1", "segment_x", 400, {7: 1.0}),
                ("u2", "segment_x", 400, {7: 2.0}),
                ("u3", "segment_x", 400, {7: 6.0}),
            ]
        )
        row = compute_market_c_observed(df_c)
        row = row[(row["segment"] == "segment_x") & (row["horizon_days"] == 7)].iloc[0]
        self.assertEqual(int(row["ftd_count"]), 3)
        self.assertAlmostEqual(float(row["vtd_raw"]), 3.0, places=12)
        self.assertAlmostEqual(float(row["vtd_median"]), 2.0, places=12)
        # sample SD (ddof 1) = sqrt(14 / 2) = sqrt(7); SE = sqrt(7) / sqrt(3)
        self.assertAlmostEqual(float(row["vtd_se"]), np.sqrt(7.0) / np.sqrt(3.0), places=12)


class ImmatureLeakageTests(unittest.TestCase):
    def test_hand_computed_four_user_example(self):
        df_c = c_frame(
            [
                ("u1", "segment_x", 30, {30: 20.0}),
                ("u2", "segment_x", 45, {30: 30.0}),
                ("u3", "segment_x", 60, {30: 40.0}),
                ("u4", "segment_x", 29, {30: -23.0}),
            ]
        )
        row = check_immature_leakage(df_c, horizons=(30,)).iloc[0]
        self.assertEqual(row["horizon"], "D30")
        self.assertEqual(int(row["eligible_ftds"]), 3)
        self.assertEqual(int(row["immature_users"]), 1)
        self.assertEqual(int(row["immature_nonzero"]), 1)
        self.assertAlmostEqual(float(row["eligible_mean_vtd"]), 30.0, places=12)
        self.assertAlmostEqual(float(row["naive_all_users_mean"]), 16.75, places=12)
        self.assertAlmostEqual(float(row["bias_if_unfiltered"]), -13.25, places=12)


class ProductionFrameworkTests(unittest.TestCase):
    def test_linear_trend_is_recovered_exactly(self):
        vtd = {h: 2.0 * h + 1.0 for h in (7, 30, 60, 90)}
        out, (slope, intercept) = apply_production_framework(HORIZONS, vtd)
        self.assertAlmostEqual(slope, 2.0, places=9)
        self.assertAlmostEqual(intercept, 1.0, places=9)
        self.assertAlmostEqual(out[150], 301.0, places=9)
        self.assertAlmostEqual(out[7], 15.0, places=9)

    def test_cumulative_max_repairs_reliable_points(self):
        out, _ = apply_production_framework(HORIZONS, {7: 5.0, 14: 3.0, 30: 10.0, 60: 8.0})
        self.assertEqual(out[7], 5.0)
        self.assertEqual(out[14], 5.0)
        self.assertEqual(out[30], 10.0)
        self.assertEqual(out[60], 10.0)

    def test_fewer_than_four_points_gives_no_extrapolation(self):
        out, (slope, intercept) = apply_production_framework(HORIZONS, {7: 5.0, 14: 3.0, 30: 9.0})
        self.assertTrue(np.isnan(slope))
        self.assertTrue(np.isnan(intercept))
        self.assertEqual(out[7], 5.0)
        self.assertEqual(out[14], 5.0)
        self.assertEqual(out[30], 9.0)
        for h in HORIZONS:
            if h not in (7, 14, 30):
                self.assertTrue(np.isnan(out[h]), f"horizon {h} should be NaN")

    def test_extrapolation_is_floored_at_zero(self):
        # OLS over (30,0), (60,0), (90,0), (120,100) gives slope 1 and intercept -50.
        vtd = {30: 0.0, 60: 0.0, 90: 0.0, 120: 100.0}
        out, (slope, intercept) = apply_production_framework(HORIZONS, vtd)
        self.assertAlmostEqual(slope, 1.0, places=9)
        self.assertAlmostEqual(intercept, -50.0, places=9)
        self.assertEqual(out[7], 0.0)
        self.assertEqual(out[14], 0.0)
        self.assertGreaterEqual(min(out.values()), 0.0)

    def test_nan_inputs_are_treated_as_missing(self):
        with_nan = {7: np.nan, 14: 1.0, 30: 2.0, 60: 3.0, 90: 4.0}
        without = {14: 1.0, 30: 2.0, 60: 3.0, 90: 4.0}
        out_nan, params_nan = apply_production_framework(HORIZONS, with_nan)
        out_missing, params_missing = apply_production_framework(HORIZONS, without)
        self.assertEqual(out_nan[14], 1.0)
        self.assertTrue(np.isfinite(out_nan[7]))
        np.testing.assert_allclose(
            [out_nan[h] for h in HORIZONS],
            [out_missing[h] for h in HORIZONS],
            equal_nan=True,
        )
        np.testing.assert_allclose(params_nan, params_missing)

    def test_empty_input_gives_all_nan(self):
        for vtd in ({}, {7: np.nan, 30: np.nan}):
            with self.subTest(vtd=vtd):
                out, (slope, intercept) = apply_production_framework(HORIZONS, vtd)
                self.assertEqual(set(out), set(HORIZONS))
                self.assertTrue(all(np.isnan(v) for v in out.values()))
                self.assertTrue(np.isnan(slope) and np.isnan(intercept))

    def test_non_nan_output_is_non_decreasing_for_random_inputs(self):
        rng = np.random.default_rng(20240517)
        for case in range(300):
            with self.subTest(case=case):
                k = int(rng.integers(0, len(HORIZONS) + 1))
                keys = rng.choice(HORIZONS, size=k, replace=False)
                values = rng.uniform(-50.0, 400.0, size=k)
                values[rng.random(k) < 0.2] = np.nan
                vtd = {int(h): float(v) for h, v in zip(keys, values, strict=True)}
                out, _ = apply_production_framework(HORIZONS, vtd)
                finite = [out[h] for h in HORIZONS if not np.isnan(out[h])]
                self.assertTrue(np.all(np.diff(finite) >= -1e-9))


class RealDataTestCase(unittest.TestCase):
    """Loads the repository input once for the class; tests read but never write it."""

    @classmethod
    def setUpClass(cls):
        cls.df_c, cls.df_ab = load_datasets(INPUT_DIR)


class AbVerificationTests(RealDataTestCase):
    def test_five_ab_extrapolations_are_reproduced(self):
        result = verify_ab_extrapolations(self.df_ab)
        self.assertEqual(len(result), 5)
        self.assertEqual(set(zip(result["segment"], result["market"], strict=True)), AB_PAIRS)
        max_abs_diff = result["max_abs_diff"].to_numpy(dtype=float).max()
        self.assertLess(float(max_abs_diff), 0.01)


class OutlierDiagnosticsTests(unittest.TestCase):
    def test_six_user_leverage_example(self):
        d7_values = {"u1": 1.0, "u2": 1.0, "u3": 1.0, "u4": 1.0, "u5": -50.0, "u6": 30.0}
        df_c = c_frame([(u, "segment_x", 400, {7: v}) for u, v in d7_values.items()])
        ddf, top2 = compute_outlier_diagnostics(df_c)["segment_x"]
        self.assertEqual(top2, ["u5", "u6"])

        d7 = ddf[ddf["horizon_days"] == 7].iloc[0]
        self.assertEqual(int(d7["N"]), 6)
        self.assertAlmostEqual(float(d7["raw_mean"]), -16.0 / 6.0, places=9)
        self.assertAlmostEqual(float(d7["ex_top1"]), 6.8, places=9)
        self.assertAlmostEqual(float(d7["ex_top2"]), 1.0, places=9)
        self.assertLess(float(d7["raw_mean"]), float(d7["winsor_99"]))
        self.assertLess(float(d7["winsor_99"]), float(d7["ex_top2"]))


class RecommendationTests(RealDataTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.df_rec, cls.df_meta = build_recommendations(cls.df_c, cls.df_ab)

    def segment_curve(self, segment: str) -> pd.DataFrame:
        sub = self.df_rec.loc[self.df_rec["segment"] == segment]
        return sub.iloc[np.argsort(sub["horizon_days"].to_numpy())]

    def ab_curve(self, market: str, segment: str) -> pd.Series:
        mask = (
            (self.df_ab["market"] == market)
            & (self.df_ab["segment"] == segment)
            & (self.df_ab["horizon_days"].isin(HORIZONS))
        )
        sub = self.df_ab.loc[mask]
        horizons = sub["horizon_days"].to_numpy()
        order = np.argsort(horizons)
        return pd.Series(sub["vtd"].to_numpy()[order], index=horizons[order])

    def test_shape_and_columns(self):
        self.assertEqual(len(self.df_rec), 136)
        self.assertEqual(list(self.df_rec.columns), REC_COLUMNS)
        self.assertEqual(sorted(self.df_rec["segment"].unique()), EXPECTED_SEGMENTS)
        self.assertEqual(sorted(self.df_rec["horizon_days"].unique()), sorted(HORIZONS))
        self.assertEqual(len(self.df_rec["horizon_days"].unique()), 17)
        self.assertTrue((self.df_rec.groupby("segment").size() == 17).all())

    def test_method_tiers_per_segment(self):
        for seg, tier in EXPECTED_TIERS.items():
            with self.subTest(segment=seg):
                tiers = self.df_rec.loc[self.df_rec["segment"] == seg, "method_tier"].unique()
                self.assertEqual(list(tiers), [tier])

    def test_grove_is_unavailable_at_every_horizon(self):
        grove = self.segment_curve("segment_grove")
        self.assertTrue(grove["recommended_vtd"].isna().all())
        self.assertEqual(set(grove["confidence"]), {"Unavailable"})

    def test_available_curves_are_non_decreasing_and_non_negative(self):
        for seg in EXPECTED_SEGMENTS:
            with self.subTest(segment=seg):
                vals = self.segment_curve(seg)["recommended_vtd"].dropna().to_numpy()
                if vals.size == 0:
                    continue
                self.assertTrue(np.all(np.diff(vals) >= -1e-9))
                self.assertTrue(np.all(vals >= 0.0))

    def test_borealis_d60_to_d360_equals_market_a(self):
        rec = self.segment_curve("segment_borealis").set_index("horizon_days")["recommended_vtd"]
        ref = self.ab_curve("A", "segment_borealis")
        for h in [h for h in HORIZONS if h >= 60]:
            with self.subTest(horizon=h):
                self.assertLessEqual(abs(rec[h] - ref[h]), 0.005 + 1e-9)

    def test_ember_equals_ab_midpoint(self):
        rec = self.segment_curve("segment_ember").set_index("horizon_days")["recommended_vtd"]
        ref_a = self.ab_curve("A", "segment_ember")
        ref_b = self.ab_curve("B", "segment_ember")
        for h in HORIZONS:
            with self.subTest(horizon=h):
                midpoint = 0.5 * (ref_a[h] + ref_b[h])
                self.assertLessEqual(abs(rec[h] - midpoint), 0.006)

    def test_fjord_and_harbor_equal_market_b(self):
        for seg in ("segment_fjord", "segment_harbor"):
            rec = self.segment_curve(seg).set_index("horizon_days")["recommended_vtd"]
            ref = self.ab_curve("B", seg)
            for h in HORIZONS:
                with self.subTest(segment=seg, horizon=h):
                    self.assertLessEqual(abs(rec[h] - ref[h]), 0.005 + 1e-9)

    def test_d360_regression_values(self):
        meta = self.df_meta.set_index("segment")
        self.assertEqual(sorted(meta.index), EXPECTED_SEGMENTS)
        for seg, expected in EXPECTED_D360.items():
            with self.subTest(segment=seg):
                actual = meta.loc[seg, "D360"]
                if np.isnan(expected):
                    self.assertTrue(pd.isna(actual))
                else:
                    self.assertAlmostEqual(float(actual), expected, delta=0.005)


class GoldenRegressionTests(RealDataTestCase):
    def test_build_matches_committed_recommendations_csv(self):
        golden = pd.read_csv(GOLDEN_CSV)
        df_rec, _ = build_recommendations(self.df_c, self.df_ab)
        merged = golden.merge(
            df_rec, on=["segment", "horizon_days"], suffixes=("_golden", "_built"), how="outer"
        )
        self.assertEqual(len(merged), len(golden))
        self.assertEqual(len(merged), len(df_rec))
        built_nan = merged["recommended_vtd_built"].isna()
        golden_nan = merged["recommended_vtd_golden"].isna()
        self.assertTrue((built_nan == golden_nan).all())
        np.testing.assert_allclose(
            merged["recommended_vtd_built"].to_numpy(dtype=float),
            merged["recommended_vtd_golden"].to_numpy(dtype=float),
            atol=0.005,
            equal_nan=True,
        )
        np.testing.assert_array_equal(
            merged["market_c_ftd_count_built"].to_numpy(),
            merged["market_c_ftd_count_golden"].to_numpy(),
        )


class UnknownSegmentTests(RealDataTestCase):
    def test_unknown_segment_raises(self):
        df_c = c_frame([("u1", "segment_zeta", 400, {7: 1.0})])
        with self.assertRaisesRegex(ValueError, "segment_zeta"):
            build_recommendations(df_c, self.df_ab)


class DatasetInvariantTests(RealDataTestCase):
    def test_user_population(self):
        self.assertEqual(len(self.df_c), 15338)
        self.assertTrue(self.df_c["user_id"].is_unique)
        self.assertEqual(int(self.df_c.isna().sum().sum()), 0)
        self.assertEqual(sorted(self.df_c["segment"].unique()), EXPECTED_SEGMENTS)

    def test_ab_row_counts(self):
        self.assertEqual(len(self.df_ab), 272)
        self.assertEqual(self.df_ab["market"].value_counts().to_dict(), {"A": 136, "B": 136})

    def test_value_types_after_dropping_nulls(self):
        value_types = set(self.df_ab["value_type"].dropna().unique())
        self.assertEqual(value_types, {"observed", "extrapolated"})

    def test_exactly_three_observed_curves_below_500(self):
        observed = self.df_ab.dropna(subset=["ftd_count"])
        below = observed[(observed["value_type"] == "observed") & (observed["ftd_count"] < 500)]
        pairs = set(zip(below["market"], below["segment"], strict=True))
        self.assertEqual(
            pairs,
            {("B", "segment_borealis"), ("A", "segment_grove"), ("A", "segment_harbor")},
        )

    def test_no_extrapolated_row_has_500_or_more_ftds(self):
        ext_counts = self.df_ab.loc[self.df_ab["value_type"] == "extrapolated", "ftd_count"]
        self.assertTrue((ext_counts.dropna() < 500).all())


class CliTests(unittest.TestCase):
    def test_main_writes_recommendations_and_summary(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as cwd:
            with isolated_discovery(Path(cwd)), contextlib.redirect_stdout(io.StringIO()):
                code = main(["--output-dir", out])
            self.assertEqual(code, 0)
            rec = pd.read_csv(Path(out) / RECOMMENDED_CSV)
            summary = pd.read_csv(Path(out) / SEGMENT_SUMMARY_CSV)
            self.assertEqual(len(rec), 136)
            self.assertEqual(len(summary), 8)

    def test_main_with_empty_data_dir_raises(self):
        with tempfile.TemporaryDirectory() as empty, tempfile.TemporaryDirectory() as out:
            with self.assertRaises(FileNotFoundError):
                with contextlib.redirect_stdout(io.StringIO()):
                    main(["--data-dir", empty, "--output-dir", out])


if __name__ == "__main__":
    unittest.main()
