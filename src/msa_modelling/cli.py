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

#: Sweep used by ``--sensitivity``: each parameter is moved on its own, with
#: everything else at the chosen operating point.  This is not a search for an
#: optimum - a full grid over six parameters would be 4,000 runs and would
#: invite reading the winner as the truth.  It answers a narrower and more
#: honest question: does the result move smoothly when a parameter is nudged,
#: or does the model sit on a cliff edge?  The three stages are covered
#: separately because they fail differently - too many anchors, over-merged
#: hubs, and over- or under-assignment are distinct pathologies.
SENSITIVITY_GRID: dict[str, tuple] = {
    # Anchor formation: how many candidate cores exist at all.
    "anchor_score_threshold": (0.30, 0.325, 0.35, 0.375, 0.40),
    "min_core_population": (25_000, 50_000, 100_000),
    "min_core_catchment": (150_000, 250_000, 400_000),
    # Hub formation: which of those cores end up in one metro.
    "core_merge_miles": (25.0, 35.0, 45.0),
    "max_hub_span_miles": (35.0, 50.0, 65.0),
    # Assignment: how much of the world is metropolitan.
    "max_assignment_miles": (45.0, 55.0, 65.0, 75.0),
    "min_attraction": (100.0, 150.0, 200.0, 300.0),
}

#: Runs are ranked by the mean of the two benchmark recalls, *not* by pairwise
#: F1.  F1 is computed only over records both schemes call metropolitan, so it
#: rises as the model assigns fewer cities to metros at all: a configuration
#: that leaves 62% of the world non-metro scores F1 0.97 while agreeing with the
#: benchmark on barely half the records.  The balanced recall cannot be gamed
#: that way, because shrinking the metro side costs metro recall directly.
#:
#: It is measured on the *calibration* regions only.  The held-out regions are
#: reported beside it and never rank anything, which is the whole point of
#: splitting them: a number that selects parameters cannot also be evidence
#: that the parameters generalise.
SELECTION_METRIC = "calibration_balanced_recall"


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
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=None,
        help="Directory holding the cleaning run to consume (default: the "
        "repository's own data/processed).",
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
        help="Sweep the two assignment levers and write a tuning report instead "
        "of a single run.",
    )
    parser.add_argument(
        "--sensitivity",
        action="store_true",
        help="Move one parameter at a time across anchor, hub-merge and "
        "assignment settings, and write a sensitivity report.",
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
        processed_dir=args.processed_dir,
        output_dir=args.output_dir,
        report_dir=args.report_dir,
        run_label=args.run_label,
    ).with_overrides(**overrides)

    if args.tune:
        return _tune(base)
    if args.sensitivity:
        return _sensitivity(base)

    result = run_modelling(base)
    print(result.summary())
    return 0


def _run_row(config: ModellingConfig) -> dict:
    """One sweep run, reduced to the columns a reviewer needs to compare runs.

    Every column here is something a parameter change can break: how many metros
    exist, how many of them are one node, how much of the world and its
    population ends up metropolitan, how far the furthest spoke reaches, and how
    the two benchmark recalls move against each other.  The conditional
    clustering metrics are included but never rank anything - see
    ``SELECTION_METRIC``.
    """
    metrics = run_modelling(config).evaluation["metrics"]
    calibration_metro = metrics.get("calibration_recall_of_traditional_metro", 0.0)
    calibration_non_metro = metrics.get(
        "calibration_recall_of_traditional_non_metro", 0.0
    )
    holdout_metro = metrics.get("evaluation_recall_of_traditional_metro", 0.0)
    holdout_non_metro = metrics.get("evaluation_recall_of_traditional_non_metro", 0.0)
    return {
        "metros_generated": metrics.get("metros_generated"),
        "singleton_metros": metrics.get("singleton_metros"),
        "polycentric_metros": metrics.get("polycentric_metros"),
        "nodes_in_a_metro": metrics.get("nodes_in_a_metro"),
        "share_of_nodes_in_a_metro": metrics.get("share_of_nodes_in_a_metro"),
        "counted_population_in_a_metro": metrics.get("counted_population_in_a_metro"),
        "share_of_population_in_a_metro": metrics.get("share_of_population_in_a_metro"),
        "max_spoke_distance_km": metrics.get("max_spoke_distance_km"),
        "low_confidence_assignments": metrics.get("low_confidence_assignments"),
        "calibration_balanced_recall": round(
            (calibration_metro + calibration_non_metro) / 2, 4
        ),
        "calibration_recall_of_traditional_metro": calibration_metro,
        "calibration_recall_of_traditional_non_metro": calibration_non_metro,
        "holdout_balanced_recall": round((holdout_metro + holdout_non_metro) / 2, 4),
        "holdout_recall_of_traditional_metro": holdout_metro,
        "holdout_recall_of_traditional_non_metro": holdout_non_metro,
        "metro_classification_agreement": metrics.get(
            "metro_classification_agreement"
        ),
        "conditional_pairwise_precision": metrics.get(
            "conditional_pairwise_precision"
        ),
        "conditional_pairwise_recall": metrics.get("conditional_pairwise_recall"),
        "conditional_pairwise_f1": metrics.get("conditional_pairwise_f1"),
        "conditional_share_of_benchmark": metrics.get("conditional_share_of_benchmark"),
    }


_PROGRESS = (
    "{label:<34} {metros:>8} {singles:>9} {in_metro:>9} {calib:>9} {holdout:>9} "
    "{f1:>6}"
)


def _progress_header() -> None:
    print(
        _PROGRESS.format(
            label="run",
            metros="metros",
            singles="1-node",
            in_metro="in_metro",
            calib="calib_bal",
            holdout="hold_bal",
            f1="condF1",
        )
    )


def _progress_row(label: str, row: dict) -> None:
    print(
        _PROGRESS.format(
            label=label,
            metros=f"{row['metros_generated']:,.0f}",
            singles=f"{row['singleton_metros']:,.0f}",
            in_metro=f"{row['share_of_nodes_in_a_metro']:.3f}",
            calib=f"{row['calibration_balanced_recall']:.4f}",
            holdout=f"{row['holdout_balanced_recall']:.4f}",
            f1=f"{row['conditional_pairwise_f1']:.3f}",
        )
    )


def _tune(base: ModellingConfig) -> int:
    """Sweep the two assignment levers and report how the result moves."""
    rows = []
    _progress_header()
    for distance in TUNING_GRID["max_assignment_miles"]:
        for attraction in TUNING_GRID["min_attraction"]:
            config = base.with_overrides(
                max_assignment_miles=distance,
                min_attraction=attraction,
                run_label=f"tune_d{int(distance)}_a{int(attraction)}",
            )
            row = {
                "max_assignment_miles": distance,
                "min_attraction": attraction,
                **_run_row(config),
            }
            rows.append(row)
            _progress_row(f"d={distance:.0f} a={attraction:.0f}", row)

    frame = pd.DataFrame(rows).sort_values(
        [SELECTION_METRIC, "conditional_pairwise_f1"], ascending=False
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
        f"(calibration balanced recall {best['calibration_balanced_recall']:.3f}, "
        f"held-out {best['holdout_balanced_recall']:.3f})"
    )
    print(
        "Note: the highest conditional F1 in this table is NOT the best model - "
        "it only scores records both schemes call metropolitan, so it improves "
        "as the model gives up on assigning cities at all."
    )
    return 0


def _sensitivity(base: ModellingConfig) -> int:
    """Move one parameter at a time and record what the model does.

    The output is a description, not a ranking.  It exists so the submission can
    say how the result behaves near the chosen operating point - which
    parameters barely matter, which ones the answer hinges on - instead of
    presenting one configuration as though it were the only one considered.
    """
    baseline_row = _run_row(base.with_overrides(run_label="sens_baseline"))
    rows = [{"parameter": "(baseline)", "value": "", **baseline_row}]
    _progress_header()
    _progress_row("(baseline)", baseline_row)

    for parameter, values in SENSITIVITY_GRID.items():
        current = getattr(base, parameter)
        for value in values:
            if value == current:
                rows.append(
                    {"parameter": parameter, "value": value, **baseline_row}
                )
                continue
            label = f"sens_{parameter}_{value}".replace(".", "p")
            row = _run_row(
                base.with_overrides(**{parameter: value}, run_label=label)
            )
            rows.append({"parameter": parameter, "value": value, **row})
            _progress_row(f"{parameter}={value}", row)

    frame = pd.DataFrame(rows)
    path = base.report_path("modelling_sensitivity_results.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    print(f"\nSensitivity results written to {path}")
    print(
        "One parameter moves per row, everything else at the chosen operating "
        "point. Nothing here is ranked: the table describes how the model "
        "responds, it does not nominate a winner."
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
