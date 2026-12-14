"""Diagnostic and recommendation charts for the Market C LTV curves.

Usage:
    python -m market_c_ltv.charts [--data-dir DIR] [--output-dir DIR]
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

import matplotlib
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap

from market_c_ltv.pipeline import (
    DEFAULT_OUTPUT_DIR,
    FTD_THRESHOLD,
    HORIZONS,
    build_recommendations,
    compute_market_c_observed,
    compute_outlier_diagnostics,
    load_datasets,
)

matplotlib.use("Agg")

FIGURE_NAMES: tuple[str, str, str] = (
    "fig1_sample_support.png",
    "fig2_outlier_impact.png",
    "fig3_recommended_curves.png",
)
DEFAULT_CHART_DIR = DEFAULT_OUTPUT_DIR / "charts"

plt.rcParams.update(
    {
        "figure.dpi": 150,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "font.size": 10,
    }
)


def plot_sample_support_heatmap(
    df_c_obs: pd.DataFrame, df_ab: pd.DataFrame, out_path: Path
) -> None:
    """Save 3-panel FTD sample support heatmap across Markets C, A, and B."""
    c_segs = sorted(df_c_obs["segment"].unique())
    h_labels = [f"D{h}" for h in HORIZONS]

    def build_matrix(source_df: pd.DataFrame, is_c: bool = False) -> np.ndarray:
        mat = np.full((len(c_segs), len(HORIZONS)), np.nan)
        for i, seg in enumerate(c_segs):
            for j, h in enumerate(HORIZONS):
                sub = source_df[(source_df["segment"] == seg) & (source_df["horizon_days"] == h)]
                if len(sub) > 0:
                    val = sub["ftd_count"].values[0]
                    if pd.notna(val) and (val > 0 or not is_c):
                        mat[i, j] = float(val)
        return mat

    panels = [
        ("Market C (Target)", build_matrix(df_c_obs, is_c=True)),
        ("Market A (Mature Ref)", build_matrix(df_ab[df_ab["market"] == "A"])),
        ("Market B (Mature Ref)", build_matrix(df_ab[df_ab["market"] == "B"])),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 4.8), sharey=True)
    cmap = ListedColormap(["#ECEFF1", "#FDE2C8", "#7CC6B8", "#1B6B72"])

    for ax, (title, mat) in zip(axes, panels, strict=True):
        cat = np.zeros_like(mat)
        cat[(~np.isnan(mat)) & (mat < 500)] = 1
        cat[(~np.isnan(mat)) & (mat >= 500) & (mat < 2000)] = 2
        cat[(~np.isnan(mat)) & (mat >= 2000)] = 3

        ax.imshow(cat, cmap=cmap, vmin=0, vmax=3, aspect="auto")
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10)
        ax.set_xticks(range(len(HORIZONS)))
        ax.set_xticklabels(h_labels, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(len(c_segs)))
        ax.set_yticklabels([s.replace("segment_", "") for s in c_segs], fontsize=9.5)
        ax.grid(False)

        for i in range(len(c_segs)):
            for j in range(len(HORIZONS)):
                v = mat[i, j]
                if np.isnan(v):
                    txt, col = "—", "#90A4AE"
                elif v >= 10000:
                    txt, col = f"{v / 1000:.0f}k", "white"
                elif v >= 1000:
                    txt, col = f"{v / 1000:.1f}k", "white" if v >= 2000 else "#102A43"
                else:
                    txt, col = f"{int(v)}", "#102A43"
                ax.text(
                    j,
                    i,
                    txt,
                    ha="center",
                    va="center",
                    fontsize=6.8,
                    color=col,
                    fontweight="bold" if (not np.isnan(v) and v >= 500) else "normal",
                )

    legend_patches = [
        mpatches.Patch(color="#1B6B72", label="Strong (>= 2,000 FTDs)"),
        mpatches.Patch(color="#7CC6B8", label="Reliable (500–1,999 FTDs)"),
        mpatches.Patch(color="#FDE2C8", label="Unsupported (< 500 FTDs)"),
        mpatches.Patch(color="#ECEFF1", label="No Observed Data"),
    ]
    fig.legend(
        handles=legend_patches,
        loc="lower center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, -0.02),
        fontsize=9.5,
    )
    fig.suptitle(
        "FTD Sample Support Across Markets C, A, and B (500-FTD Reliability Threshold)",
        fontsize=13,
        fontweight="bold",
        y=1.01,
    )
    plt.tight_layout(rect=(0, 0.05, 1, 0.98))
    fig.savefig(out_path, bbox_inches="tight", dpi=150)
    plt.close(fig)


def plot_outlier_impact(
    diag_cache: dict[str, tuple[pd.DataFrame, list[str]]], out_path: Path
) -> None:
    """Save 2x2 extreme-value leverage panel for high-volume Market C segments."""
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 8.2))
    focus = [
        ("segment_aurora", "Aurora: Positive whales (+19.5k, +11.5k) lift D90–D120", 180),
        ("segment_borealis", "Borealis: Single -28.2k user flips D60–D150 negative", 150),
        ("segment_cobalt", "Cobalt: Two users (-29.0k, -9.3k) crash D120–D150", 150),
        ("segment_dune", "Dune: +7.0k user + cohort shift distort D240–D360 (N<500)", 210),
    ]

    for ax, (seg, title, max_rel) in zip(axes.flat, focus, strict=True):
        ddf, top2 = diag_cache[seg]
        plot_df = ddf[ddf["horizon_days"] <= (240 if seg == "segment_dune" else max_rel)]
        ax.plot(
            plot_df["horizon_days"],
            plot_df["raw_mean"],
            "o-",
            color="#C62828",
            lw=2.2,
            label="Raw Observed Mean",
        )
        ax.plot(
            plot_df["horizon_days"],
            plot_df["ex_top1"],
            "s--",
            color="#1565C0",
            lw=1.7,
            label=f"Excl. Top 1 ({top2[0]})",
        )
        ax.plot(
            plot_df["horizon_days"],
            plot_df["ex_top2"],
            "^:",
            color="#2E7D32",
            lw=1.7,
            label="Excl. Top 2 Abs Users",
        )
        ax.plot(
            plot_df["horizon_days"],
            plot_df["winsor_99"],
            "d-",
            color="#6A1B9A",
            lw=1.8,
            alpha=0.85,
            label="Symmetric 0.5%/99.5% Winsorized",
        )
        ax.axhline(0, color="#455A64", lw=0.9)
        ax.axvline(max_rel, color="#78909C", lw=1.0, ls="--", alpha=0.7)
        ax.set_title(title, fontsize=10.5, fontweight="bold")
        ax.set_xlabel("Horizon (Days)")
        ax.set_ylabel("Cumulative VTD")
        ax.legend(fontsize=8, frameon=True, facecolor="white", framealpha=0.85, loc="best")

    fig.suptitle(
        "Quantifying Extreme-Value Impact in High-Volume Market C Segments",
        fontsize=13,
        fontweight="bold",
        y=1.01,
    )
    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", dpi=150)
    plt.close(fig)


def plot_recommended_curves(
    df_rec: pd.DataFrame, df_c_obs: pd.DataFrame, df_ab: pd.DataFrame, out_path: Path
) -> None:
    """Save 4x2 grid of recommended Market C curves alongside raw C and mature A/B references."""
    c_segs = sorted(df_rec["segment"].unique())
    fig, axes = plt.subplots(4, 2, figsize=(15, 16.5), sharex=True)

    for ax, seg in zip(axes.flat, c_segs, strict=False):
        sub_rec = df_rec[df_rec["segment"] == seg].sort_values("horizon_days")
        sub_c = df_c_obs[df_c_obs["segment"] == seg].sort_values("horizon_days")
        sub_a = df_ab[(df_ab["segment"] == seg) & (df_ab["market"] == "A")].sort_values(
            "horizon_days"
        )
        sub_b = df_ab[(df_ab["segment"] == seg) & (df_ab["market"] == "B")].sort_values(
            "horizon_days"
        )

        if len(sub_a) > 0 and sub_a["ftd_count"].max() >= FTD_THRESHOLD:
            ax.plot(
                sub_a["horizon_days"],
                sub_a["vtd"],
                "--",
                color="#1976D2",
                lw=1.6,
                alpha=0.8,
                label="Market A Ref",
            )
        elif len(sub_a) > 0:
            ax.plot(
                sub_a["horizon_days"],
                sub_a["vtd"],
                ":",
                color="#90CAF9",
                lw=1.3,
                alpha=0.8,
                label="Market A (<500 FTDs)",
            )

        if len(sub_b) > 0 and sub_b["ftd_count"].max() >= FTD_THRESHOLD:
            ax.plot(
                sub_b["horizon_days"],
                sub_b["vtd"],
                "--",
                color="#F57C00",
                lw=1.6,
                alpha=0.8,
                label="Market B Ref",
            )

        c_rel = sub_c[sub_c["reliable_500"]]
        c_unrel = sub_c[(~sub_c["reliable_500"]) & (sub_c["ftd_count"] > 0)]
        if len(c_rel) > 0:
            ax.scatter(
                c_rel["horizon_days"],
                c_rel["vtd_raw"],
                color="#263238",
                s=28,
                zorder=4,
                label="Market C Raw (N>=500)",
            )
        if len(c_unrel) > 0:
            ax.scatter(
                c_unrel["horizon_days"],
                c_unrel["vtd_raw"],
                facecolors="none",
                edgecolors="#78909C",
                s=24,
                lw=1.1,
                zorder=3,
                label="Market C Raw (N<500)",
            )

        if sub_rec["recommended_vtd"].notna().any():
            ax.plot(
                sub_rec["horizon_days"],
                sub_rec["recommended_vtd"],
                "-",
                color="#00695C",
                lw=2.8,
                zorder=5,
                label="Recommended Market C",
            )
            d360 = sub_rec.loc[sub_rec["horizon_days"] == 360, "recommended_vtd"].values[0]
            tier = sub_rec["method_tier"].iloc[0].split(":")[0]
            ax.set_title(
                f"{seg.replace('segment_', '').title()} ({tier} | Rec D360 = {d360:.2f})",
                fontsize=11,
                fontweight="bold",
            )
        else:
            ax.text(
                180,
                7,
                "UNAVAILABLE\nNo market meets 500-FTD threshold\n(C max N=70, A max N=113)",
                ha="center",
                va="center",
                fontsize=10,
                fontweight="bold",
                color="#B71C1C",
                bbox=dict(boxstyle="round,pad=0.5", facecolor="#FFEBEE", edgecolor="#E57373"),
            )
            ax.set_title(
                f"{seg.replace('segment_', '').title()} (Tier 4 | Unavailable)",
                fontsize=11,
                fontweight="bold",
            )

        ax.axhline(0, color="#90A4AE", lw=0.8)
        ax.set_ylabel("Cumulative VTD")
        ax.set_xlim(0, 375)
        if seg == "segment_borealis":
            ax.set_ylim(-45, 65)
            ax.annotate(
                "D240 (N=69): +210.3\n(off-scale, 1 whale)",
                xy=(240, 62),
                xytext=(190, 48),
                fontsize=7.5,
                color="#546E7A",
                arrowprops=dict(arrowstyle="->", color="#546E7A", lw=0.8),
            )
        elif seg == "segment_harbor":
            ax.set_ylim(-85, 160)
            ax.annotate(
                "Market A (<500 FTDs)\nreaches 310.1 at D360",
                xy=(270, 155),
                xytext=(150, 125),
                fontsize=7.5,
                color="#546E7A",
            )
        ax.legend(fontsize=7.8, loc="upper left", frameon=True, facecolor="white", framealpha=0.85)

    axes[-1, 0].set_xlabel("Horizon (Days)")
    axes[-1, 1].set_xlabel("Horizon (Days)")
    fig.suptitle(
        "Recommended Market C Cumulative VTD Curves Through D360 (All 8 Segments)",
        fontsize=14,
        fontweight="bold",
        y=1.005,
    )
    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", dpi=150)
    plt.close(fig)


def save_all_charts(df_c: pd.DataFrame, df_ab: pd.DataFrame, output_dir: Path) -> list[Path]:
    """Compute the chart tables from raw inputs and save the three figures.

    Returns the written paths in ``FIGURE_NAMES`` order.
    """
    df_c_obs = compute_market_c_observed(df_c)
    diag_cache = compute_outlier_diagnostics(df_c)
    df_rec, _ = build_recommendations(df_c, df_ab)

    output_dir.mkdir(parents=True, exist_ok=True)
    paths = [output_dir / name for name in FIGURE_NAMES]
    plot_sample_support_heatmap(df_c_obs, df_ab, paths[0])
    plot_outlier_impact(diag_cache, paths[1])
    plot_recommended_curves(df_rec, df_c_obs, df_ab, paths[2])
    return paths


def main(argv: Sequence[str] | None = None) -> int:
    """Write the three diagnostic PNG charts to the output directory."""
    parser = argparse.ArgumentParser(description="Generate Market C LTV diagnostic charts.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Directory with parquet files (default: resolved as in market_c_ltv.pipeline).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_CHART_DIR,
        help="Directory for PNG outputs.",
    )
    args = parser.parse_args(argv)

    df_c, df_ab = load_datasets(args.data_dir)
    paths = save_all_charts(df_c, df_ab, args.output_dir)
    print(f"Saved {len(paths)} charts to {args.output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
