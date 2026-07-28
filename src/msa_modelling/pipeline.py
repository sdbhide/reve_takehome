"""Modelling pipeline orchestration.

Runs the blueprint's Stages 2 to 7 over the cleaned settlement nodes and writes
the delivered CSV.  Stage 1 is the cleaning phase, consumed through
:mod:`msa_cleaning.model_input`.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from msa_cleaning.model_input import (
    load_crosswalk,
    load_model_nodes,
    load_standardized_records,
)

from .config import FINAL_OUTPUT_FILENAME, ModellingConfig
from .output import build_final_output
from .stages import (
    stage2_cores,
    stage3_hubs,
    stage4_assignment,
    stage6_labels,
    stage7_evaluate,
)


@dataclass
class ModellingResult:
    config: ModellingConfig
    nodes: pd.DataFrame
    hubs: pd.DataFrame
    final: pd.DataFrame
    detailed: pd.DataFrame
    evaluation: dict
    merge_decisions: pd.DataFrame
    written: dict[str, Path]
    duration_seconds: float

    @property
    def final_path(self) -> Path:
        return self.written[FINAL_OUTPUT_FILENAME]

    def metric(self, name: str, default: float = 0.0) -> float:
        return float(self.evaluation["metrics"].get(name, default))

    def summary(self) -> str:
        metrics = self.evaluation["metrics"]
        lines = [
            f"Run label              : {self.config.run_label}",
            f"Settlement nodes       : {len(self.nodes):,}",
            f"Metros generated       : {len(self.hubs):,}"
            f" ({int(metrics.get('polycentric_metros', 0)):,} polycentric,"
            f" {int(metrics.get('cross_border_metros', 0)):,} cross-border)",
            f"Nodes in a metro       : {int(metrics.get('nodes_in_a_metro', 0)):,}"
            f" ({metrics.get('share_of_nodes_in_a_metro', 0):.1%})",
            f"Population in a metro  : {metrics.get('share_of_population_in_a_metro', 0):.1%}",
            f"Max spoke distance     : {metrics.get('max_spoke_distance_km', 0):.0f} km",
            f"Mean confidence        : {metrics.get('mean_assignment_confidence', 0):.3f}",
            "",
            "US benchmark (higher confidence, not ground truth)",
            f"  metro/non-metro agreement : "
            f"{metrics.get('metro_classification_agreement', 0):.1%}"
            f"  (calibration {metrics.get('calibration_metro_classification_agreement', 0):.1%},"
            f" held out {metrics.get('evaluation_metro_classification_agreement', 0):.1%})",
            f"  conditional pairwise F1   : "
            f"{metrics.get('conditional_pairwise_f1', 0):.3f}"
            f"  (over {metrics.get('conditional_share_of_benchmark', 0):.0%} of"
            f" benchmark records - both schemes metropolitan)",
            f"  conditional Rand index    : "
            f"{metrics.get('conditional_adjusted_rand_index', 0):.3f}",
            "",
            f"Delivered CSV          : {self.final_path}",
            f"Duration               : {self.duration_seconds:.1f}s",
        ]
        return "\n".join(lines)


def run_modelling(config: ModellingConfig | None = None) -> ModellingResult:
    """Execute the modelling blueprint and write the deliverable."""
    config = config or ModellingConfig()
    started = time.perf_counter()

    nodes = load_model_nodes(
        config.model_node_path,
        variant=config.cleaning_variant,
        directory=config.processed_dir,
    )
    crosswalk = load_crosswalk(
        config.crosswalk_path,
        variant=config.cleaning_variant,
        directory=config.processed_dir,
    )
    records = load_standardized_records(
        config.standardized_records_path,
        variant=config.cleaning_variant,
        directory=config.processed_dir,
    )

    nodes = stage2_cores.run(nodes, config)
    nodes, hubs, merge_decisions = stage3_hubs.run(nodes, config)
    nodes = stage4_assignment.run(nodes, hubs, config)
    nodes, hubs = stage6_labels.run(nodes, hubs, config)
    evaluation = stage7_evaluate.run(nodes, hubs, config)

    final, detailed = build_final_output(nodes, crosswalk, records)
    written = _write(config, nodes, hubs, final, detailed, evaluation, merge_decisions)

    return ModellingResult(
        config=config,
        nodes=nodes,
        hubs=hubs,
        final=final,
        detailed=detailed,
        evaluation=evaluation,
        merge_decisions=merge_decisions,
        written=written,
        duration_seconds=time.perf_counter() - started,
    )


def _write(
    config: ModellingConfig,
    nodes: pd.DataFrame,
    hubs: pd.DataFrame,
    final: pd.DataFrame,
    detailed: pd.DataFrame,
    evaluation: dict,
    merge_decisions: pd.DataFrame,
) -> dict[str, Path]:
    config.output_dir.mkdir(parents=True, exist_ok=True)
    config.report_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    outputs = {
        FINAL_OUTPUT_FILENAME: final,
        "msa_assignments_detailed.csv": detailed,
        "generated_metros.csv": hubs,
        "modelling_nodes.csv": _node_export(nodes),
    }
    for filename, frame in outputs.items():
        path = config.output_path(filename)
        frame.to_csv(path, index=False)
        written[filename] = path

    reports = {
        "modelling_structural_metrics.csv": evaluation["structural"],
        "modelling_benchmark_metrics.csv": evaluation["benchmark"],
        "modelling_per_traditional_msa.csv": evaluation["per_msa"],
        "modelling_singleton_metros.csv": evaluation["singletons"],
        "modelling_core_merge_decisions.csv": merge_decisions,
    }
    for filename, frame in reports.items():
        path = config.report_path(filename)
        frame.to_csv(path, index=False)
        written[filename] = path

    manifest_path = config.report_path("modelling_run.json")
    manifest_path.write_text(
        json.dumps(
            {
                "run_label": config.run_label,
                "cleaning_variant": config.cleaning_variant,
                "parameters": config.tunable_parameters(),
                # Not a model parameter - it decides which benchmark records
                # were allowed to influence the ones above.
                "benchmark_holdout_regions": list(config.benchmark_holdout_regions),
                "metrics": evaluation["metrics"],
            },
            indent=2,
            default=float,
        ),
        encoding="utf-8",
    )
    written["modelling_run.json"] = manifest_path

    report_path = config.report_path("modelling_report.md")
    report_path.write_text(_markdown_report(config, nodes, hubs, evaluation), "utf-8")
    written["modelling_report.md"] = report_path
    return written


def _node_export(nodes: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "Model_Node_ID",
        "City_Display",
        "State_Display",
        "Country_Display",
        "Latitude_Clean",
        "Longitude_Clean",
        "Population_Clean",
        "Local_Mass_15mi",
        "Local_Mass_30mi",
        "Local_Mass_50mi",
        "Local_Mass_Decay",
        "Regional_Prominence",
        "Anchor_Score",
        "Is_Metro_Core",
        "Metro_ID",
        "Metro_Label",
        "Metro_Classification",
        "Distance_To_Hub_Centre_Km",
        "Core_Attraction",
        "Assignment_Confidence",
        "Traditional_MSA_Raw",
        "Traditional_MSA_Validation_Status",
    ]
    return nodes[[column for column in columns if column in nodes.columns]]


def _markdown_report(
    config: ModellingConfig,
    nodes: pd.DataFrame,
    hubs: pd.DataFrame,
    evaluation: dict,
) -> str:
    lines = [
        "# MSA Generation - Modelling Report",
        "",
        f"- Run label: `{config.run_label}`",
        f"- Cleaning variant consumed: `{config.cleaning_variant}`",
        f"- Settlement nodes: {len(nodes):,}",
        f"- Metros generated: {len(hubs):,}",
        "",
        "## Structural metrics",
        "",
        "| Metric | Value |",
        "|---|---:|",
    ]
    for row in evaluation["structural"].itertuples():
        lines.append(f"| {row.metric} | {_format(row.value)} |")

    held_out = ", ".join(config.benchmark_holdout_regions)
    lines += [
        "",
        "## US benchmark agreement",
        "",
        "The Traditional MSA subset is *higher confidence*, not ground truth, and "
        "generated labels are new strings - so agreement is measured as a "
        "clustering comparison rather than a string match.",
        "",
        f"`calibration` is the census regions the parameters were chosen on; "
        f"`evaluation` is the held-out region ({held_out}), which no parameter "
        "choice was allowed to see.  The four `conditional_*` clustering metrics "
        "are computed only over records that *both* schemes call metropolitan - "
        "`conditional_share_of_benchmark` says how much of the subset that is, "
        "and every metro/non-metro disagreement is outside them.",
        "",
        "| Split | Metric | Value |",
        "|---|---|---:|",
    ]
    for row in evaluation["benchmark"].itertuples():
        lines.append(f"| {row.split} | {row.metric} | {_format(row.value)} |")

    largest = hubs.nlargest(15, "Cluster_Population") if len(hubs) else hubs
    if len(largest):
        lines += [
            "",
            "## Largest generated metros",
            "",
            "| Metro | Cluster population | Members | Cores | Max spoke km |",
            "|---|---:|---:|---:|---:|",
        ]
        for row in largest.itertuples():
            lines.append(
                f"| {row.Metro_Label} | {row.Cluster_Population:,.0f} | "
                f"{row.Member_Count:,} | {row.Core_Count} | "
                f"{row.Max_Spoke_Distance_Km:.0f} |"
            )

    lines += [
        "",
        "## Parameters",
        "",
        "| Parameter | Value |",
        "|---|---:|",
    ]
    for name, value in config.tunable_parameters().items():
        lines.append(f"| {name} | {_format(value)} |")

    lines += SCOPE_NOTE
    return "\n".join(lines) + "\n"


#: Travels with every generated report, because a table of metrics separated
#: from its scope is exactly how a population-and-distance model gets read as a
#: commuting model.
SCOPE_NOTE = [
    "",
    "## What these numbers describe",
    "",
    "This is a deterministic geospatial clustering and allocation algorithm. It "
    "measures settlement population, surrounding population concentration, "
    "great-circle proximity, prominence against the strongest nearby "
    "settlement, and modelled attraction `CoreMass / Distance^2`.",
    "",
    "It does **not** measure commuting flows, travel time, transport "
    "connectivity, employment exchange, border friction, geographic barriers, "
    "official administrative definitions, or consistent urban boundaries across "
    "countries. Cross-border clusters are demographic and geographic "
    "continuity, not proven labour-market integration.",
    "",
    "Parameter values are an operating point chosen by examining nearby "
    "alternatives, not an optimum: see `modelling_sensitivity_results.csv`. The "
    "US benchmark is higher confidence, not ground truth.",
]


def _format(value) -> str:
    if isinstance(value, float):
        return f"{value:,.4f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"
    return f"{value:,}" if isinstance(value, int) else str(value)
