"""Pipeline orchestration.

Runs Stages 0-9 in order and writes every roadmap deliverable.  The single
entry point is :func:`run_cleaning`; the modelling phase consumes its
``model_nodes`` result (or the file it wrote) and nothing else.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import CleaningConfig
from .io_utils import Artifacts
from .registry import DecisionLog
from .stages import (
    stage0_source,
    stage1_schema,
    stage2_strings,
    stage3_population,
    stage4_coordinates,
    stage5_entities,
    stage6_traditional_msa,
    stage7_country_coverage,
    stage8_model_nodes,
    stage9_qa,
)


@dataclass
class CleaningResult:
    """Everything a caller needs after a cleaning run."""

    config: CleaningConfig
    version: dict
    records: pd.DataFrame
    model_nodes: pd.DataFrame
    qa_checks: pd.DataFrame
    decision_log: pd.DataFrame
    written: dict[str, Path]
    duration_seconds: float

    @property
    def model_node_path(self) -> Path:
        return self.written["msa_model_nodes.csv"]

    @property
    def blocking_failures(self) -> pd.DataFrame:
        return self.qa_checks.loc[
            ~self.qa_checks["passed"] & (self.qa_checks["severity"] == "blocking")
        ]

    def summary(self) -> str:
        lines = [
            f"Cleaning variant     : {self.config.variant}",
            f"Source records       : {len(self.records):,}",
            f"Model nodes          : {len(self.model_nodes):,}",
            f"Anchor eligible      : "
            f"{int(self.model_nodes['Eligible_For_Anchor_Detection'].sum()):,}",
            f"Local-mass eligible  : "
            f"{int(self.model_nodes['Eligible_For_Local_Mass'].sum()):,}",
            f"Assignment eligible  : "
            f"{int(self.model_nodes['Eligible_For_Metro_Assignment'].sum()):,}",
            f"Validation subset    : "
            f"{int(self.model_nodes['Eligible_For_Validation'].sum()):,}",
            f"QA checks passed     : "
            f"{int(self.qa_checks['passed'].sum())}/{len(self.qa_checks)}",
            f"Blocking failures    : {len(self.blocking_failures)}",
            f"Model input written  : {self.model_node_path}",
            f"Duration             : {self.duration_seconds:.1f}s",
        ]
        return "\n".join(lines)


def run_cleaning(config: CleaningConfig | None = None) -> CleaningResult:
    """Execute the full cleaning roadmap and write every deliverable."""
    config = config or CleaningConfig()
    started = time.perf_counter()
    artifacts = Artifacts()
    log = DecisionLog()

    records, version = stage0_source.run(config, artifacts, log)
    records = stage1_schema.run(records, config, artifacts, log)
    records = stage2_strings.run(records, config, artifacts, log)
    records = stage3_population.run(records, config, artifacts, log)
    records = stage4_coordinates.run(records, config, artifacts, log)
    records = stage5_entities.run(records, config, artifacts, log)
    records = stage6_traditional_msa.run(records, config, artifacts, log)
    records = stage7_country_coverage.run(records, config, artifacts, log)
    records, model_nodes = stage8_model_nodes.run(records, config, artifacts, log)
    qa_checks = stage9_qa.run(records, model_nodes, config, artifacts, log)

    artifacts.report("cleaning_decision_log.csv", log.to_frame())
    written = artifacts.write(config)

    return CleaningResult(
        config=config,
        version=version,
        records=records,
        model_nodes=model_nodes,
        qa_checks=qa_checks,
        decision_log=log.to_frame(),
        written=written,
        duration_seconds=time.perf_counter() - started,
    )
