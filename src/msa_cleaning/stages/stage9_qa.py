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


STATUS_PASS = "pass"
STATUS_PASS_WITH_EXCEPTIONS = "pass_with_exceptions"
STATUS_FAIL = "fail"


@dataclass
class Check:
    check_id: str
    group: str
    description: str
    passed: bool
    status: str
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

    def add(check_id, group, description, passed, severity, detail="",
            open_items: int = 0) -> None:
        """Record a check.

        ``open_items`` marks a criterion that is structurally satisfied but
        still carries unresolved semantic risk, so the report can say
        "pass with documented exceptions" instead of a bare pass.
        """
        if not passed:
            status = STATUS_FAIL
        elif open_items:
            status = STATUS_PASS_WITH_EXCEPTIONS
        else:
            status = STATUS_PASS
        checks.append(
            Check(check_id, group, description, bool(passed), status, severity, detail)
        )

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
    merged = int(duplicated_coordinates["Alias_Record"].sum())
    retained = int(
        (
            duplicated_coordinates["Population_Overlap_Status"]
            == "Independent_Populations"
        ).sum()
    )
    pending = int(
        (duplicated_coordinates["Review_Disposition"] == "Pending_Review").sum()
    )
    add(
        "QA-GEO-02",
        "geographic",
        "Every exact coordinate duplicate group is classified and dispositioned.",
        bool(classified.all()),
        "high",
        f"{len(duplicated_coordinates)} co-located records: {merged} merged, "
        f"{retained} retained as independent, {pending} pending review.",
        open_items=pending,
    )
    centroid_nodes = (
        nodes["Coordinate_Quality_Status"] == "Valid_Suspected_Centroid"
    ).to_numpy()
    # A rounded coordinate lowers confidence; it does not by itself prove the
    # record is not a city.  Declared metro-relevant city-regions may still
    # anchor, and carry a boundary-definition warning instead.
    declared_city_region = (
        nodes["Administrative_Unit_Class"] == "Metro_Relevant_City_Region"
    ).to_numpy()
    anchoring_centroids = (
        centroid_nodes
        & ~declared_city_region
        & nodes["Eligible_For_Anchor_Detection"].to_numpy()
    )
    add(
        "QA-GEO-03",
        "geographic",
        "Undeclared administrative centroids are barred from anchoring.",
        not anchoring_centroids.any(),
        "high",
        f"{int(centroid_nodes.sum())} centroid-like nodes, "
        f"{int((centroid_nodes & declared_city_region).sum())} of them declared "
        f"city-regions that may anchor, {int(anchoring_centroids.sum())} "
        "undeclared and still anchor-eligible.",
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
    high_impact_extremes = records.loc[
        records["Population_Extreme"]
        & (population >= config.manual_review_population)
    ]
    undispositioned = high_impact_extremes.loc[
        high_impact_extremes["Review_Disposition"] == "Not_Required"
    ]
    pending_extremes = int(
        (high_impact_extremes["Review_Disposition"] == "Pending_Review").sum()
    )
    add(
        "QA-POP-05",
        "population",
        "Every high-impact extreme population carries a review disposition.",
        undispositioned.empty,
        "high",
        f"{len(high_impact_extremes)} extremes at or above "
        f"{config.manual_review_population:,}; {len(undispositioned)} without a "
        f"disposition, {pending_extremes} awaiting a human decision.",
        open_items=pending_extremes,
    )

    # --------------------------------------------------------------- entity
    high_population_candidates = records.loc[
        records["Duplicate_Candidate"] & (population >= config.manual_review_population)
    ]
    unclassified = high_population_candidates.loc[
        high_population_candidates["Entity_Relationship"].eq("Not_A_Duplicate")
    ]
    unresolved_candidates = int(
        (high_population_candidates["Review_Disposition"] == "Pending_Review").sum()
    )
    add(
        "QA-ENT-01",
        "entity",
        "High-population duplicate candidates are classified, and resolution is "
        "reported separately from classification.",
        unclassified.empty,
        "high",
        f"{len(high_population_candidates)} high-population candidates, "
        f"{len(high_population_candidates) - unresolved_candidates} resolved or "
        f"accepted, {unresolved_candidates} still ambiguous.",
        open_items=unresolved_candidates,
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
    independent = records.loc[
        records["Population_Overlap_Status"] == "Independent_Populations"
    ]
    wrongly_suppressed = independent.loc[independent["Population_Double_Count_Risk"]]
    add(
        "QA-ENT-04",
        "entity",
        "Records found to hold independent populations keep their mass.",
        wrongly_suppressed.empty,
        "blocking",
        f"{len(independent)} independent-population records, "
        f"{len(wrongly_suppressed)} wrongly suppressed.",
    )

    nested_mass = records.loc[records["Nested_Geography"], "Eligible_For_Local_Mass"]
    add(
        "QA-ENT-03",
        "entity",
        "Nested geographies do not contribute population mass.",
        not bool(nested_mass.any()) or config.allow_pure_region_total_mass,
        "high",
        f"{len(nested_mass)} nested records.",
    )

    pure_regions = nodes.loc[
        nodes["Administrative_Unit_Class"] == "Pure_Administrative_Region_Total"
    ]
    add(
        "QA-ADM-01",
        "entity",
        "A pure administrative region total can neither anchor nor carry mass.",
        not bool(
            (
                pure_regions["Eligible_For_Anchor_Detection"]
                | pure_regions["Eligible_For_Local_Mass"]
            ).any()
        )
        or config.allow_pure_region_total_mass,
        "blocking",
        f"{len(pure_regions)} pure region totals.",
    )
    city_regions = nodes.loc[
        nodes["Administrative_Unit_Class"] == "Metro_Relevant_City_Region"
    ]
    silenced = city_regions.loc[
        ~city_regions["Eligible_For_Anchor_Detection"]
        & ~city_regions["Eligible_For_Metro_Assignment"]
    ]
    add(
        "QA-ADM-02",
        "entity",
        "A reviewed metro-relevant city-region is not removed from every "
        "modelling role.",
        silenced.empty,
        "high",
        f"{len(city_regions)} declared city-regions, "
        f"{int(city_regions['Eligible_For_Anchor_Detection'].sum())} still "
        "anchor-eligible.",
    )
    unresolved_units = nodes.loc[
        nodes["Administrative_Unit_Class"] == "Unresolved_Geographic_Unit"
    ]
    add(
        "QA-ADM-03",
        "entity",
        "Unresolved geographic units are held back and queued, not silently kept.",
        bool((unresolved_units["Review_Disposition"] == "Pending_Review").all()),
        "medium",
        f"{len(unresolved_units)} unresolved units awaiting review.",
        open_items=len(unresolved_units),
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
            {"Higher_Confidence_Non_Metro_Label", "Missing_Label"}.issubset(
                set(records["Traditional_MSA_Validation_Status"].unique())
            )
        ),
        "medium",
        f"{int(records['Traditional_MSA_Non_Metro'].sum())} non-metro labels, "
        f"{int((~records['Traditional_MSA_Present']).sum())} missing labels.",
    )

    # -------------------------------------------------------- international
    source_countries = set(records["Country_Match"].unique())
    node_countries = set(nodes["Country_Match"].unique())
    profiled = records["Country_Sample_Support_Tier"].notna().sum()
    add(
        "QA-INT-01",
        "international",
        "Every country has a sample-support assessment.",
        profiled == len(records),
        "high",
        f"{len(source_countries)} canonical countries profiled.",
    )
    # Compare the two *layers*, not one layer with itself: a country can only
    # be lost between the standardized records and the model nodes.
    lost = sorted(source_countries - node_countries)
    add(
        "QA-INT-02",
        "international",
        "No country present in the source is missing from the model nodes.",
        not lost,
        "high",
        f"{len(source_countries)} source countries, {len(node_countries)} in the "
        f"model node table" + (f"; lost: {lost}" if lost else "."),
    )

    frame = pd.DataFrame([check.__dict__ for check in checks])
    blocking_failures = frame.loc[~frame["passed"] & (frame["severity"] == "blocking")]
    with_exceptions = frame.loc[frame["status"] == STATUS_PASS_WITH_EXCEPTIONS]

    artifacts.report("qa_checks.csv", frame)
    artifacts.text(
        "qa_acceptance_report.md",
        _acceptance_report(frame, records, nodes, config),
    )

    log.record(
        stage=9,
        rule_id="",
        decision=(
            f"{int(frame['passed'].sum())}/{len(frame)} acceptance checks passed "
            f"({len(with_exceptions)} with documented exceptions); "
            f"{len(blocking_failures)} blocking failure(s)."
        ),
        rationale=(
            "Acceptance gates are evaluated on the produced artefacts only. "
            "Passing the structural gates does not certify that the remaining "
            "semantic review items have been resolved."
        ),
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
    exceptions = checks.loc[checks["status"] == STATUS_PASS_WITH_EXCEPTIONS]
    pending = int((records["Review_Disposition"] == "Pending_Review").sum())
    lines = [
        "# MSA Cleaning - Acceptance Report",
        "",
        f"- Variant: `{config.variant}`",
        f"- Source records: {len(records):,}",
        f"- Model nodes: {len(nodes):,}",
        f"- Acceptance checks passed: {passed}/{len(checks)}"
        f" ({len(exceptions)} with documented exceptions)",
        f"- Blocking failures: {len(blocking)}",
        f"- Records still awaiting human review: {pending:,}",
        "",
        "> These gates test the implemented structural and policy criteria. "
        "They do not certify that the open semantic questions below have been "
        "answered, so this output is an exploratory modelling baseline rather "
        "than an approved final model input.",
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
        result = {
            STATUS_PASS: "PASS",
            STATUS_PASS_WITH_EXCEPTIONS: "PASS (exceptions)",
            STATUS_FAIL: "FAIL",
        }[row["status"]]
        lines.append(
            f"| {row['check_id']} {row['description']} | {row['group']} | {result} "
            f"| {row['severity']} | {row['detail']} |"
        )

    lines += ["", "## Review dispositions", "", "| Disposition | Records |",
              "|---|---:|"]
    for disposition, count in records["Review_Disposition"].value_counts().items():
        lines.append(f"| {disposition} | {int(count):,} |")

    lines += [
        "",
        "## Open issues carried into modelling",
        "",
        f"- {pending:,} record(s) still marked `Pending_Review` "
        "(see `manual_review_queue.csv`).",
        f"- {int(records['Population_Double_Count_Risk'].sum()):,} record(s) with "
        "suppressed population mass pending an entity decision.",
        f"- {int((records['Administrative_Unit_Class'] == 'Unresolved_Geographic_Unit').sum()):,} "
        "geographic unit(s) that could be either a regional total or a "
        "city-region; the baseline holds their population back and the "
        "`inclusive_population` variant admits it.",
        f"- {int(records['Country_Centroid_Plausibility_Flag'].sum()):,} record(s) "
        "flagged by the country-centroid plausibility screen. That screen is a "
        "weak sanity check, not boundary validation: zero flags would not mean "
        "country assignments are verified.",
        "- The Traditional MSA benchmark is higher-confidence, not ground truth; "
        "it cannot detect a wrong match inside the correct state.",
        "- Population imputation deliberately deferred (Roadmap 3).",
    ]
    return "\n".join(lines) + "\n"
