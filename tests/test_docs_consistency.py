"""Checks that the docs and AI prompt log agree with recomputed data.

Usage:
    uv run --no-sync python -m pytest tests/test_docs_consistency.py -q
"""

from __future__ import annotations

import math
import unittest
from pathlib import Path

import pandas as pd

from market_c_ltv.pipeline import (
    FTD_THRESHOLD,
    HORIZONS,
    apply_production_framework,
    build_recommendations,
    check_immature_leakage,
    compute_outlier_diagnostics,
    load_datasets,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = REPO_ROOT / "input"
SUMMARY_MD = REPO_ROOT / "docs" / "executive_summary.md"
ARCHITECTURE_MD = REPO_ROOT / "docs" / "ARCHITECTURE.md"
README_MD = REPO_ROOT / "README.md"
RUNBOOK_MD = REPO_ROOT / "RUNBOOK.md"
PROMPT_LOG_MD = REPO_ROOT / "docs" / "ai_prompt_log" / "ai_prompts_log.md"
SEGMENT_SUMMARY_CSV = REPO_ROOT / "outputs" / "segment_summary.csv"
CURVES_CSV = REPO_ROOT / "outputs" / "market_c_recommended_curves.csv"

TOLERANCE = 0.005
DOC_COLUMNS = ["Rec D30", "Rec D60", "Rec D180", "Rec D360"]
CSV_COLUMNS = {"Rec D30": "D30", "Rec D60": "D60", "Rec D180": "D180", "Rec D360": "D360"}
EXPECTED_SEGMENTS = {
    "aurora",
    "borealis",
    "cobalt",
    "dune",
    "ember",
    "fjord",
    "grove",
    "harbor",
}


def parse_cell_number(cell: str) -> float:
    """Return the number in a table cell; an em dash means NaN."""
    text = cell.replace("*", "").replace("\u2020", "").replace(",", "").strip()
    if text in ("\u2014", "-", ""):
        return math.nan
    return float(text)


def parse_segment_rows(markdown: str) -> dict[str, dict[str, str]]:
    """Map each bold segment name in the summary table to its raw cell text by column."""
    lines = markdown.splitlines()
    header_index = next(i for i, line in enumerate(lines) if line.startswith("| Segment |"))
    headers = [cell.strip() for cell in lines[header_index].strip().strip("|").split("|")]

    rows: dict[str, dict[str, str]] = {}
    for line in lines[header_index + 2 :]:
        if not line.startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        first = cells[0]
        if not (first.startswith("**") and first.endswith("**") and len(first) > 4):
            continue
        name = first[2:-2]
        rows[name] = {column: cells[headers.index(column)] for column in DOC_COLUMNS}
    return rows


def values_match(expected: float, actual: float) -> bool:
    if math.isnan(expected) or math.isnan(actual):
        return math.isnan(expected) and math.isnan(actual)
    return abs(expected - actual) <= TOLERANCE


class ExecutiveSummaryTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = parse_segment_rows(SUMMARY_MD.read_text(encoding="utf-8"))
        cls.csv = pd.read_csv(SEGMENT_SUMMARY_CSV).set_index("segment")

    def test_table_covers_all_eight_segments(self):
        self.assertEqual(set(self.rows), EXPECTED_SEGMENTS)

    def test_segment_cells_match_segment_summary_csv(self):
        for name, cells in self.rows.items():
            segment = f"segment_{name}"
            self.assertIn(segment, self.csv.index)
            for column in DOC_COLUMNS:
                with self.subTest(segment=segment, column=column):
                    expected = float(self.csv.loc[segment, CSV_COLUMNS[column]])
                    actual = parse_cell_number(cells[column])
                    self.assertTrue(
                        values_match(expected, actual),
                        f"{segment} {column}: doc={cells[column]!r} csv={expected}",
                    )

    def test_grove_row_is_unavailable(self):
        grove = self.rows["grove"]
        for column in DOC_COLUMNS:
            self.assertTrue(math.isnan(parse_cell_number(grove[column])))


class ExecutiveSummaryLeakageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SUMMARY_MD.read_text(encoding="utf-8")
        df_c, _ = load_datasets(INPUT_DIR)
        cls.leakage = check_immature_leakage(df_c).set_index("horizon")

    def assert_figure(self, doc_text: str, recomputed: float) -> None:
        self.assertIn(doc_text, self.text)
        self.assertLess(abs(float(doc_text) - recomputed), TOLERANCE + 1e-9)

    def test_d180_leakage_figures(self):
        row = self.leakage.loc["D180"]
        self.assert_figure("-5.68", float(row["bias_if_unfiltered"]))
        self.assert_figure("13.87", float(row["eligible_mean_vtd"]))
        self.assert_figure("8.19", float(row["naive_all_users_mean"]))

    def test_d360_leakage_figures(self):
        row = self.leakage.loc["D360"]
        self.assert_figure("-57.33", float(row["bias_if_unfiltered"]))
        self.assert_figure("66.01", float(row["eligible_mean_vtd"]))
        self.assert_figure("8.68", float(row["naive_all_users_mean"]))


class AiPromptLogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PROMPT_LOG_MD.read_text(encoding="utf-8")
        df_c, _ = load_datasets(INPUT_DIR)
        cls.df_c = df_c
        cls.leakage = check_immature_leakage(df_c).set_index("horizon")

    def test_user_count_is_present_and_recomputed(self):
        self.assertIn("15,338", self.text)
        self.assertEqual(f"{len(self.df_c):,}", "15,338")

    def test_d180_immature_nonzero_is_present_and_recomputed(self):
        self.assertIn("12,184", self.text)
        self.assertEqual(f"{int(self.leakage.loc['D180', 'immature_nonzero']):,}", "12,184")

    def test_d180_eligible_and_naive_means_are_present_and_recomputed(self):
        row = self.leakage.loc["D180"]
        self.assertIn("13.87", self.text)
        self.assertIn("8.19", self.text)
        self.assertLess(abs(float(row["eligible_mean_vtd"]) - 13.87), TOLERANCE + 1e-9)
        self.assertLess(abs(float(row["naive_all_users_mean"]) - 8.19), TOLERANCE + 1e-9)


AUDITED_LEVERAGE_PERCENT = {
    "aurora": 30,
    "dune": 26,
    "cobalt": 180,
    "borealis": 699,
}
ARCHITECTURE_FIGURES = {
    "53.87",
    "15.36",
    "22.35",
    "13.18",
    "11.38",
    "14.79",
    "19.71",
    "26.43",
    "38.23",
    "23.15",
    "31.38",
    "47.80",
    "11.59",
}
EMBER_INSIDE_CORRIDOR = (14, 20)
EMBER_BELOW_CORRIDOR = (30, 40, 50, 60, 90, 120)
EMBER_ABOVE_CORRIDOR = 150


def ab_vtd(df_ab: pd.DataFrame, segment: str, market: str, horizon: int) -> float:
    mask = (
        (df_ab["segment"] == segment)
        & (df_ab["market"] == market)
        & (df_ab["horizon_days"] == horizon)
    )
    return float(df_ab.loc[mask, "vtd"].iloc[0])


def diag_value(diag: dict, segment: str, horizon: int, column: str) -> float:
    ddf, _ = diag[segment]
    return float(ddf.loc[ddf["horizon_days"] == horizon, column].iloc[0])


def reliable_leverage_percent(diag: dict, segment: str) -> float:
    """Largest |ex_top1 - raw| / |raw| in percent over horizons with N >= 500."""
    ddf, _ = diag[segment]
    reliable = ddf[ddf["N"] >= FTD_THRESHOLD]
    change = (reliable["ex_top1"] - reliable["raw_mean"]).abs() / reliable["raw_mean"].abs()
    return float(change.max() * 100)


def production_d360(diag: dict, segment: str, column: str) -> float:
    """D360 of the 5-step production framework fed with one diagnostic column at N >= 500."""
    ddf, _ = diag[segment]
    reliable = ddf[ddf["N"] >= FTD_THRESHOLD]
    curve, _ = apply_production_framework(
        HORIZONS, dict(zip(reliable["horizon_days"], reliable[column], strict=True))
    )
    return float(curve[360])


def architecture_figures(diag: dict, df_ab: pd.DataFrame) -> dict[str, float]:
    """Recompute every 2 dp figure that docs/ARCHITECTURE.md quotes from the audit."""
    return {
        "aurora ex-top-2 production D360": production_d360(diag, "segment_aurora", "ex_top2"),
        "aurora raw minus ex-top-2 at D120": diag_value(diag, "segment_aurora", 120, "raw_mean")
        - diag_value(diag, "segment_aurora", 120, "ex_top2"),
        "borealis ex-top-1 at D150": diag_value(diag, "segment_borealis", 150, "ex_top1"),
        "borealis ex-top-2 at D150": diag_value(diag, "segment_borealis", 150, "ex_top2"),
        "borealis winsorized at D150": diag_value(diag, "segment_borealis", 150, "winsor_99"),
        "Market A borealis at D150": ab_vtd(df_ab, "segment_borealis", "A", 150),
        "cobalt ex-top-2 at D150": diag_value(diag, "segment_cobalt", 150, "ex_top2"),
        "cobalt raw production D360": production_d360(diag, "segment_cobalt", "raw_mean"),
        "cobalt ex-top-2 production D360": production_d360(diag, "segment_cobalt", "ex_top2"),
        "Market A ember at D360": ab_vtd(df_ab, "segment_ember", "A", 360),
        "Market B ember at D360": ab_vtd(df_ab, "segment_ember", "B", 360),
        "dune ex-top-1 production D360": production_d360(diag, "segment_dune", "ex_top1"),
        "dune ex-top-1 raw mean at D360": diag_value(diag, "segment_dune", 360, "ex_top1"),
    }


def parse_readme_headline(markdown: str) -> dict[str, str]:
    """Map each segment in the README headline D360 table to its raw D360 cell text."""
    lines = markdown.splitlines()
    header_index = next(
        i for i, line in enumerate(lines) if line.startswith("| Segment | D360 (VTD)")
    )
    rows: dict[str, str] = {}
    for line in lines[header_index + 2 :]:
        if not line.startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows[cells[0]] = cells[1]
    return rows


class AuditedUserContributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = SUMMARY_MD.read_text(encoding="utf-8")
        cls.df_c, _ = load_datasets(INPUT_DIR)

    def test_summary_states_corrected_user_contribution(self):
        self.assertIn("+60.44", self.summary)
        self.assertNotIn("+60.34", self.summary)

    def test_user_07420_contribution_is_recomputed(self):
        dune_d360 = self.df_c[
            (self.df_c["segment"] == "segment_dune") & (self.df_c["days_observed"] >= 360)
        ]
        user = dune_d360.loc[dune_d360["user_id"] == "user_07420", "vtd_d360"].iloc[0]
        self.assertEqual(f"{float(user) / len(dune_d360):.2f}", "60.44")

    def test_user_12686_vtd_values_are_stated(self):
        user = self.df_c[self.df_c["user_id"] == "user_12686"].iloc[0]
        # Nearest unit of the recomputed value.
        self.assertEqual(f"{round(float(user['vtd_d120'])):,}", "-9,324")
        self.assertEqual(f"{round(float(user['vtd_d150'])):,}", "-7,954")
        self.assertIn("-9,324", self.summary)
        self.assertIn("-7,954", self.summary)


class AuditedArchitectureTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = ARCHITECTURE_MD.read_text(encoding="utf-8")

    def test_architecture_states_corrected_user_contribution(self):
        self.assertIn("60.44", self.text)
        self.assertNotIn("60.34", self.text)

    def test_readme_and_runbook_have_no_stale_user_contribution(self):
        for path in (README_MD, RUNBOOK_MD):
            with self.subTest(file=path.name):
                self.assertNotIn("60.34", path.read_text(encoding="utf-8"))


class AuditedLeverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = SUMMARY_MD.read_text(encoding="utf-8")
        cls.df_c, cls.df_ab = load_datasets(INPUT_DIR)
        cls.diag = compute_outlier_diagnostics(cls.df_c)

    def test_top_user_leverage_rounds_to_summary_percentages(self):
        for name, expected in AUDITED_LEVERAGE_PERCENT.items():
            with self.subTest(segment=name):
                pct = reliable_leverage_percent(self.diag, f"segment_{name}")
                self.assertEqual(round(pct), expected, f"exact value {pct:.4f}")
                self.assertIn(f"`{expected}%` (`{name}`", self.summary)


class AuditedMultiplierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = SUMMARY_MD.read_text(encoding="utf-8")
        cls.df_c, cls.df_ab = load_datasets(INPUT_DIR)
        _, cls.meta = build_recommendations(cls.df_c, cls.df_ab)

    def test_growth_multipliers_match_reference_curves(self):
        df_ab = self.df_ab
        aurora_a = ab_vtd(df_ab, "segment_aurora", "A", 360) / ab_vtd(
            df_ab, "segment_aurora", "A", 180
        )
        aurora_b = ab_vtd(df_ab, "segment_aurora", "B", 360) / ab_vtd(
            df_ab, "segment_aurora", "B", 180
        )
        self.assertEqual(f"{aurora_a:.2f}", "2.44")
        self.assertEqual(f"{aurora_b:.2f}", "2.02")
        self.assertEqual(
            f"{ab_vtd(df_ab, 'segment_dune', 'B', 360) / ab_vtd(df_ab, 'segment_dune', 'A', 360):.1f}",
            "2.5",
        )
        self.assertEqual(
            f"{ab_vtd(df_ab, 'segment_aurora', 'B', 360) / ab_vtd(df_ab, 'segment_aurora', 'A', 360):.1f}",
            "5.3",
        )
        fjord_jump = ab_vtd(df_ab, "segment_fjord", "B", 360) / ab_vtd(
            df_ab, "segment_fjord", "B", 330
        )
        self.assertEqual(f"{fjord_jump:.2f}", "2.17")

        anchor = float(self.meta.set_index("segment").loc["segment_aurora", "D180"])
        self.assertEqual(f"{anchor:.2f}", "31.90")
        self.assertEqual(f"{anchor * aurora_a:.2f}", "77.97")
        self.assertEqual(f"{anchor * aurora_b:.2f}", "64.42")

        for token in ("2.44", "2.02", "77.97", "64.42"):
            self.assertIn(f"`{token}`", self.summary)
        for token in ("2.5x", "5.3x", "2.17x"):
            self.assertIn(token, self.summary)


class EmberCorridorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        curves = pd.read_csv(CURVES_CSV)
        cls.ember = curves[curves["segment"] == "segment_ember"].set_index("horizon_days")
        _, cls.df_ab = load_datasets(INPUT_DIR)

    def market_corridor(self, horizon: int) -> tuple[float, float]:
        a = ab_vtd(self.df_ab, "segment_ember", "A", horizon)
        b = ab_vtd(self.df_ab, "segment_ember", "B", horizon)
        return min(a, b), max(a, b)

    def market_c_raw(self, horizon: int) -> float:
        return float(self.ember.loc[horizon, "market_c_raw_vtd"])

    def test_early_observations_sit_inside_corridor(self):
        for horizon in EMBER_INSIDE_CORRIDOR:
            with self.subTest(horizon=horizon):
                low, high = self.market_corridor(horizon)
                self.assertTrue(low <= self.market_c_raw(horizon) <= high)

    def test_mid_horizons_sit_below_both_markets(self):
        for horizon in EMBER_BELOW_CORRIDOR:
            with self.subTest(horizon=horizon):
                low, _ = self.market_corridor(horizon)
                self.assertLess(self.market_c_raw(horizon), low)

    def test_d150_sits_above_both_markets_with_n_48(self):
        _, high = self.market_corridor(EMBER_ABOVE_CORRIDOR)
        self.assertGreater(self.market_c_raw(EMBER_ABOVE_CORRIDOR), high)
        self.assertEqual(int(self.ember.loc[EMBER_ABOVE_CORRIDOR, "market_c_ftd_count"]), 48)


class ArchitectureFiguresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = ARCHITECTURE_MD.read_text(encoding="utf-8")
        cls.df_c, cls.df_ab = load_datasets(INPUT_DIR)
        cls.diag = compute_outlier_diagnostics(cls.df_c)
        cls.figures = architecture_figures(cls.diag, cls.df_ab)

    def test_key_figures_match_recomputed_values(self):
        recomputed = {f"{value:.2f}" for value in self.figures.values()}
        self.assertEqual(recomputed, ARCHITECTURE_FIGURES)

    def test_key_figures_appear_in_architecture(self):
        for label, value in self.figures.items():
            with self.subTest(figure=label):
                self.assertIn(f"{value:.2f}", self.text)


class HeadlineReadmeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = parse_readme_headline(README_MD.read_text(encoding="utf-8"))
        cls.csv = pd.read_csv(SEGMENT_SUMMARY_CSV).set_index("segment")

    def test_headline_covers_all_eight_segments(self):
        self.assertEqual(set(self.rows), EXPECTED_SEGMENTS)

    def test_headline_d360_matches_segment_summary_csv(self):
        for name, cell in self.rows.items():
            segment = f"segment_{name}"
            with self.subTest(segment=segment):
                expected = float(self.csv.loc[segment, "D360"])
                actual = math.nan if cell == "unavailable" else float(cell)
                self.assertTrue(
                    values_match(expected, actual),
                    f"{segment}: readme={cell!r} csv={expected}",
                )


if __name__ == "__main__":
    unittest.main()
