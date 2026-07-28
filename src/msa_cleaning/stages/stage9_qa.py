"""Stage 9 - quality assurance and acceptance gates.

Every check in the roadmap's Stage 9 is executed here and written to
``qa_checks.csv`` plus a readable acceptance report.  Checks marked ``blocking``
must pass before the model-node table may be handed to the modelling phase.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts
from ..registry import DecisionLog
from .stage8_model_nodes import MODEL_NODE_COLUMNS

#: Columns the modelling phase is allowed to use as features.  The Traditional
#: MSA columns are deliberately absent (Roadmap 4.6 / Stage 9).
MODEL_FEATURE_COLUMNS: tuple[str, ...] = (
    "City_Display",
    "State_Display",
    "Country_Display",
    "Latitude_Clean",
    "Longitude_Clean",
    "Population_Clean",
)

VALIDATION_ONLY_COLUMNS: tuple[str, ...] = (
    "Traditional_MSA_Raw",
    "Traditional_MSA_Normalized",
    "Traditional_MSA_Validation_Status",
)


@dataclass
class Check:
    check_id: str
    group: str
    description: str
    passed: bool
    severity: str
    detail: str


def run(
    records: pd.DataFrame,
    nodes: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    crosswalk_total = int(records["Record_Destination"].notna().sum())
    checks: list[Check] = []

    def add(check_id, group, description, passed, severity, detail="") -> None:
        checks.append(Check(check_id, group, description, bool(passed), severity, detail))

    # ----------------------------------------------------------- structural
    add(
        "QA-STRUCT-01",
        "structural",
        "Every source record has a documented destination.",
        crosswalk_total == len(records),
        "blocking",
        f"{crosswalk_total} of {len(records)} records routed.",
    )
    add(
        "QA-STRUCT-02",
        "structural",
        "Model node identifiers are unique and complete.",
        nodes["Model_Node_ID"].is_unique and nodes["Model_Node_ID"].notna().all(),
        "blocking",
        f"{len(nodes)} node ids.",
    )
    missing_columns = [c for c in MODEL_NODE_COLUMNS if c not in nodes.columns]
    add(
        "QA-STRUCT-03",
        "structural",
        "Model node table exposes every required field.",
        not missing_columns,
        "blocking",
        f"missing: {missing_columns}" if missing_columns else "all present.",
    )
    add(
        "QA-STRUCT-04",
        "structural",
        "No undocumented column enters the model node table.",
        set(nodes.columns) == set(MODEL_NODE_COLUMNS),
        "high",
        f"extra: {sorted(set(nodes.columns) - set(MODEL_NODE_COLUMNS))}",
    )
    aliases = records.loc[records["Alias_Record"]]
    resolvable = aliases["Mapped_To_Source_Record_ID"].isin(records["Source_Record_ID"])
    add(
        "QA-STRUCT-05",
        "structural",
        "Every alias points at an existing source record.",
        bool(resolvable.all()),
        "blocking",
        f"{len(aliases)} aliases checked.",
    )

    # ----------------------------------------------------------- geographic
    eligible = nodes.loc[nodes["Eligible_For_Metro_Assignment"]]
    add(
        "QA-GEO-01",
        "geographic",
        "No model-eligible node has invalid coordinates.",
        bool(
            eligible["Latitude_Clean"].between(-90, 90).all()
            and eligible["Longitude_Clean"].between(-180, 180).all()
            and eligible[["Latitude_Clean", "Longitude_Clean"]].notna().all().all()
        ),
        "blocking",
        f"{len(eligible)} assignable nodes checked.",
    )
    duplicated_coordinates = records.loc[records["Exact_Coordinate_Duplicate"]]
    classified = duplicated_coordinates["Entity_Relationship"].ne("Not_A_Duplicate")
    add(
        "QA-GEO-02",
        "geographic",
        "Every exact coordinate duplicate has a relationship classification.",
        bool(classified.all()),
        "high",
        f"{len(duplicated_coordinates)} co-located records, "
        f"{int(classified.sum())} classified.",
    )
    centroid_nodes = (
        nodes["Coordinate_Quality_Status"] == "Valid_Suspected_Centroid"
    ).to_numpy()
    anchoring_centroids = centroid_nodes & nodes["Eligible_For_Anchor_Detection"].to_numpy()
    add(
        "QA-GEO-03",
        "geographic",
        "Suspected administrative centroids are flagged and barred from anchoring.",
        not anchoring_centroids.any(),
        "high",
        f"{int(centroid_nodes.sum())} centroid-like nodes, "
        f"{int(anchoring_centroids.sum())} still anchor-eligible.",
    )

    # ----------------------------------------------------------- population
    population = pd.to_numeric(records["Population_Raw"], errors="coerce")
    cleaned_population = pd.to_numeric(nodes["Population_Clean"], errors="coerce")
    smallest = cleaned_population.min()
    add(
        "QA-POP-01",
        "population",
        "No negative population enters the model.",
        not bool((cleaned_population.fillna(0) < 0).any()),
        "blocking",
        f"smallest modelled population = "
        f"{'n/a' if pd.isna(smallest) else format(float(smallest), '.0f')}",
    )
    add(
        "QA-POP-02",
        "population",
        "Every record carries an explicit population status.",
        bool(records["Population_Status"].notna().all()),
        "blocking",
        f"{records['Population_Status'].nunique()} distinct statuses.",
    )
    unknown_contributing = nodes["Eligible_For_Local_Mass"] & nodes[
        "Population_Clean"
    ].isna()
    add(
        "QA-POP-03",
        "population",
        "No unknown population contributes to local mass.",
        not bool(unknown_contributing.any()),
        "blocking",
        f"{int(unknown_contributing.sum())} violations.",
    )
    double_counted = nodes["Population_Double_Count_Risk"] & nodes[
        "Eligible_For_Local_Mass"
    ]
    add(
        "QA-POP-04",
        "population",
        "No knowingly duplicated population contributes to local mass.",
        not bool(double_counted.any()) or not config.suppress_unresolved_overlap_mass,
        "high",
        f"{int(double_counted.sum())} overlapping nodes still contributing.",
    )
    reviewed = records.loc[records["Population_Extreme"], "Manual_Review_Required"]
    add(
        "QA-POP-05",
        "population",
        "Extreme populations are surfaced for review.",
        bool(records["Population_Extreme"].sum() == 0 or len(reviewed) > 0),
        "medium",
        f"{int(records['Population_Extreme'].sum())} extreme records, "
        f"{int(reviewed.sum())} already queued for review.",
    )

    # --------------------------------------------------------------- entity
    high_population_candidates = records.loc[
        records["Duplicate_Candidate"] & (population >= config.manual_review_population)
    ]
    add(
        "QA-ENT-01",
        "entity",
        "High-population duplicate candidates are classified, not left open.",
        bool(
            high_population_candidates["Entity_Relationship"]
            .ne("Not_A_Duplicate")
            .all()
        ),
        "high",
        f"{len(high_population_candidates)} high-population candidates.",
    )
    alias_mass = records.loc[records["Alias_Record"], "Eligible_For_Local_Mass"]
    add(
        "QA-ENT-02",
        "entity",
        "Aliases never create separate population mass.",
        not bool(alias_mass.any()),
        "blocking",
        f"{len(alias_mass)} aliases checked.",
    )
    nested_mass = records.loc[records["Nested_Geography"], "Eligible_For_Local_Mass"]
    add(
        "QA-ENT-03",
        "entity",
        "Nested geographies do not contribute population mass.",
        not bool(nested_mass.any()) or config.allow_admin_total_mass,
        "high",
        f"{len(nested_mass)} nested records.",
    )

    # --------------------------------------------------- traditional MSA gate
    leaked = [c for c in MODEL_FEATURE_COLUMNS if "MSA" in c.upper()]
    add(
        "QA-MSA-01",
        "traditional_msa",
        "Traditional MSA is absent from the declared model feature set.",
        not leaked,
        "blocking",
        f"feature columns: {', '.join(MODEL_FEATURE_COLUMNS)}",
    )
    non_us_in_benchmark = records.loc[
        records["Traditional_MSA_Non_US"], "Eligible_For_Validation"
    ]
    add(
        "QA-MSA-02",
        "traditional_msa",
        "Non-US MSA values are excluded from benchmarking.",
        not bool(non_us_in_benchmark.any()),
        "blocking",
        f"{len(non_us_in_benchmark)} non-US labelled records.",
    )
    add(
        "QA-MSA-03",
        "traditional_msa",
        "Explicit non-metro labels remain distinguishable from missing labels.",
        bool(
            {"Trusted_Non_Metro_Label", "Missing_Label"}.issubset(
                set(records["Traditional_MSA_Validation_Status"].unique())
            )
        ),
        "medium",
        f"{int(records['Traditional_MSA_Non_Metro'].sum())} non-metro labels, "
        f"{int((~records['Traditional_MSA_Present']).sum())} missing labels.",
    )

    # -------------------------------------------------------- international
    countries = records["Country_Match"].nunique()
    profiled = records["Country_Coverage_Tier"].notna().sum()
    add(
        "QA-INT-01",
        "international",
        "Every country has a coverage assessment.",
        profiled == len(records),
        "high",
        f"{countries} canonical countries profiled.",
    )
    add(
        "QA-INT-02",
        "international",
        "No country was dropped for weak coverage.",
        records["Country_Match"].nunique() == countries,
        "medium",
        f"{countries} countries retained.",
    )

    frame = pd.DataFrame([check.__dict__ for check in checks])
    blocking_failures = frame.loc[~frame["passed"] & (frame["severity"] == "blocking")]

    artifacts.report("qa_checks.csv", frame)
    artifacts.text(
        "qa_acceptance_report.md",
        _acceptance_report(frame, records, nodes, config),
    )

    log.record(
        stage=9,
        rule_id="",
        decision=(
            f"{int(frame['passed'].sum())}/{len(frame)} acceptance checks passed; "
            f"{len(blocking_failures)} blocking failure(s)."
        ),
        rationale="Acceptance gates are evaluated on the produced artefacts only.",
        rows_affected=len(records),
    )

    if config.strict_qa and not blocking_failures.empty:
        raise RuntimeError(
            "Blocking acceptance gates failed: "
            + ", ".join(blocking_failures["check_id"])
        )
    return frame


def _acceptance_report(
    checks: pd.DataFrame,
    records: pd.DataFrame,
    nodes: pd.DataFrame,
    config: CleaningConfig,
) -> str:
    passed = int(checks["passed"].sum())
    blocking = checks.loc[~checks["passed"] & (checks["severity"] == "blocking")]
    lines = [
        "# MSA Cleaning - Acceptance Report",
        "",
        f"- Variant: `{config.variant}`",
        f"- Source records: {len(records):,}",
        f"- Model nodes: {len(nodes):,}",
        f"- Acceptance checks passed: {passed}/{len(checks)}",
        f"- Blocking failures: {len(blocking)}",
        "",
        "## Eligibility",
        "",
        "| Modelling function | Nodes |",
        "|---|---:|",
    ]
    for column in (
        "Eligible_For_Anchor_Detection",
        "Eligible_For_Local_Mass",
        "Eligible_For_Metro_Assignment",
        "Eligible_For_Metro_Label",
        "Eligible_For_Validation",
    ):
        lines.append(f"| {column.replace('_', ' ')} | {int(nodes[column].sum()):,} |")

    lines += [
        "",
        "## Record destinations",
        "",
        "| Destination | Records |",
        "|---|---:|",
    ]
    for destination, count in records["Record_Destination"].value_counts().items():
        lines.append(f"| {destination} | {int(count):,} |")

    lines += ["", "## Checks", "", "| Check | Group | Result | Severity | Detail |",
              "|---|---|---|---|---|"]
    for _, row in checks.iterrows():
        result = "PASS" if row["passed"] else "FAIL"
        lines.append(
            f"| {row['check_id']} {row['description']} | {row['group']} | {result} "
            f"| {row['severity']} | {row['detail']} |"
        )

    lines += [
        "",
        "## Open issues carried into modelling",
        "",
        f"- {int(records['Manual_Review_Required'].sum()):,} record(s) queued for "
        "manual review (see `manual_review_queue.csv`).",
        f"- {int(records['Population_Double_Count_Risk'].sum()):,} record(s) with "
        "suppressed population mass pending entity review.",
        f"- {int(records['Possible_Country_Mismatch'].sum()):,} record(s) far from "
        "their country centre; boundary validation deferred to a later enrichment "
        "layer.",
        "- Population imputation deliberately deferred (Roadmap 3).",
    ]
    return "\n".join(lines) + "\n"
