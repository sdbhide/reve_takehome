"""Command-line entry point for the modelling pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from msa_cleaning.config import VARIANTS

from .config import DEFAULT_OUTPUT_DIR, DEFAULT_REPORT_DIR, ModellingConfig
from .pipeline import run_modelling

#: Sweep used by ``--tune``: the two levers with the largest effect on how much
#: of the world ends up metropolitan.
TUNING_GRID: dict[str, tuple] = {
    "max_assignment_miles": (45.0, 55.0, 65.0, 75.0),
    "min_attraction": (100.0, 150.0, 200.0, 300.0),
}

#: Runs are ranked by the mean of the two benchmark recalls, *not* by pairwise
#: F1.  F1 is computed only over records both schemes call metropolitan, so it
#: rises as the model assigns fewer cities to metros at all: a configuration
#: that leaves 62% of the world non-metro scores F1 0.97 while agreeing with the
#: benchmark on barely half the records.  The balanced recall cannot be gamed
#: that way, because shrinking the metro side costs metro recall directly.
SELECTION_METRIC = "balanced_recall"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="msa-model",
        description=(
            "Generate operational metropolitan areas from the cleaned settlement "
            "nodes and write the delivered CSV."
        ),
    )
    parser.add_argument(
        "--cleaning-variant",
        default="baseline",
        choices=VARIANTS,
        help="Which cleaned dataset to consume (default: baseline).",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument(
        "--run-label",
        default="baseline",
        help="Suffix for the output files; 'baseline' writes unsuffixed names.",
    )
    parser.add_argument(
        "--anchor-threshold",
        type=float,
        default=None,
        help="Override the anchor-score threshold (higher = fewer metros).",
    )
    parser.add_argument(
        "--max-assignment-miles",
        type=float,
        default=None,
        help="Override the maximum commutable distance for a spoke.",
    )
    parser.add_argument(
        "--tune",
        action="store_true",
        help="Sweep the main parameters and write a tuning report instead of "
        "a single run.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    overrides = {}
    if args.anchor_threshold is not None:
        overrides["anchor_score_threshold"] = args.anchor_threshold
    if args.max_assignment_miles is not None:
        overrides["max_assignment_miles"] = args.max_assignment_miles

    base = ModellingConfig(
        cleaning_variant=args.cleaning_variant,
        output_dir=args.output_dir,
        report_dir=args.report_dir,
        run_label=args.run_label,
    ).with_overrides(**overrides)

    if args.tune:
        return _tune(base)

    result = run_modelling(base)
    print(result.summary())
    return 0


def _tune(base: ModellingConfig) -> int:
    """Sweep the main levers and report how the result moves."""
    rows = []
    print(
        f"{'max_miles':>10} {'min_attr':>9} {'in_metro':>9} {'balanced':>9} "
        f"{'agree':>7} {'rec_metro':>10} {'rec_non':>8} {'F1':>6} {'ARI':>6}"
    )
    for distance in TUNING_GRID["max_assignment_miles"]:
        for attraction in TUNING_GRID["min_attraction"]:
            config = base.with_overrides(
                max_assignment_miles=distance,
                min_attraction=attraction,
                run_label=f"tune_d{int(distance)}_a{int(attraction)}",
            )
            metrics = run_modelling(config).evaluation["metrics"]
            metro_recall = metrics.get("recall_of_traditional_metro", 0.0)
            non_metro_recall = metrics.get("recall_of_traditional_non_metro", 0.0)
            row = {
                "max_assignment_miles": distance,
                "min_attraction": attraction,
                "metros_generated": metrics.get("metros_generated"),
                "share_of_nodes_in_a_metro": metrics.get("share_of_nodes_in_a_metro"),
                "balanced_recall": round((metro_recall + non_metro_recall) / 2, 4),
                "metro_classification_agreement": metrics.get(
                    "metro_classification_agreement"
                ),
                "recall_of_traditional_metro": metro_recall,
                "recall_of_traditional_non_metro": non_metro_recall,
                "pairwise_f1": metrics.get("pairwise_f1"),
                "adjusted_rand_index": metrics.get("adjusted_rand_index"),
            }
            rows.append(row)
            print(
                f"{distance:>10.0f} {attraction:>9.0f} "
                f"{row['share_of_nodes_in_a_metro']:>9.3f} "
                f"{row['balanced_recall']:>9.4f} "
                f"{row['metro_classification_agreement']:>7.3f} "
                f"{metro_recall:>10.3f} {non_metro_recall:>8.3f} "
                f"{row['pairwise_f1']:>6.3f} {row['adjusted_rand_index']:>6.3f}"
            )

    frame = pd.DataFrame(rows).sort_values(
        [SELECTION_METRIC, "pairwise_f1"], ascending=False
    )
    path = base.report_path("modelling_tuning_results.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)

    best = frame.iloc[0]
    print(f"\nTuning results written to {path}")
    print(
        f"Best on {SELECTION_METRIC}: max_assignment_miles="
        f"{best['max_assignment_miles']:.0f}, "
        f"min_attraction={best['min_attraction']:.0f} "
        f"(balanced recall {best['balanced_recall']:.3f}, "
        f"F1 {best['pairwise_f1']:.3f})"
    )
    print(
        "Note: the highest pairwise F1 in this table is NOT the best model - "
        "F1 only scores records both schemes call metropolitan, so it improves "
        "as the model gives up on assigning cities at all."
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
