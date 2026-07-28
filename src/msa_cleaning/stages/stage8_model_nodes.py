"""Stage 8 - construct the model-ready settlement nodes.

This stage produces the file the modelling pipeline actually consumes:
``msa_model_nodes.csv``, one row per settlement node the algorithm is permitted
to process, with eligibility separated by modelling function.  Everything else -
aliases, blocked records, unusable geography - leaves through the crosswalk and
the exception tables, so every source record has a documented destination.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts
from ..reference import (
    ADMIN_CLASS_CITY_REGION,
    ADMIN_CLASS_PURE_REGION,
    ADMIN_CLASS_UNRESOLVED,
)
from ..registry import QUALITY_FLAGS, RULES_BY_FLAG, DecisionLog, worst_severity

MODEL_NODE_COLUMNS: tuple[str, ...] = (
    # identity
    "Model_Node_ID",
    "Source_Record_ID",
    "Duplicate_Group_ID",
    "City_Raw",
    "City_Display",
    "City_Match",
    "State_Raw",
    "State_Display",
    "State_Match",
    "Country_Raw",
    "Country_Display",
    "Country_Match",
    "Alias_Names",
    # geography
    "Latitude_Raw",
    "Longitude_Raw",
    "Latitude_Clean",
    "Longitude_Clean",
    "Coordinate_Quality_Status",
    "Coordinate_Precision_Status",
    # population
    "Population_Raw",
    "Population_Clean",
    "Population_Status",
    "Population_Overlap_Status",
    "Administrative_Unit_Class",
    "Boundary_Definition_Warning",
    "Population_Eligible_For_Model",
    "Population_Double_Count_Risk",
    # eligibility
    "Eligible_For_Anchor_Detection",
    "Eligible_For_Local_Mass",
    "Eligible_For_Metro_Assignment",
    "Eligible_For_Metro_Label",
    "Eligible_For_Validation",
    "Eligible_For_Final_Output",
    # country context
    "Country_Sample_Support_Tier",
    "Country_Relative_Statistics_Eligible",
    # quality
    "Entity_Relationship",
    "Overall_Data_Quality_Status",
    "Manual_Review_Required",
    "Review_Disposition",
    "Quality_Flag_Count",
    "Cleaning_Action_Summary",
    # validation only - never a model feature
    "Traditional_MSA_Raw",
    "Traditional_MSA_Normalized",
    "Traditional_MSA_Validation_Status",
)

COORDINATE_VALID = "Valid"
COORDINATE_CENTROID = "Valid_Suspected_Centroid"
COORDINATE_PLACEHOLDER = "Placeholder_Zero_Zero"
COORDINATE_INVALID = "Invalid"
COORDINATE_MISSING = "Missing"

#: Review dispositions (Roadmap Stage 9: a check passes only when its criterion
#: was actually met, so detection and classification are distinguished from
#: resolution).
DISPOSITION_NOT_REQUIRED = "Not_Required"
DISPOSITION_AUTO_RESOLVED = "Auto_Resolved"
DISPOSITION_ACCEPTED = "Accepted_For_Baseline"
DISPOSITION_PENDING = "Pending_Review"

EXCLUSION_ALIAS = "Alias_Mapped_To_Primary_Node"
EXCLUSION_BLOCKING = "Blocked_Missing_City_Or_Country"
EXCLUSION_GEOGRAPHY = "Excluded_Unusable_Coordinates"
DESTINATION_NODE = "Model_Node"


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    out = frame.copy()

    out["Coordinate_Quality_Status"] = _coordinate_status(out)
    out = _quality_summary(out)
    out = _eligibility(out, config)

    blocked = (out["Missing_City"] | out["Missing_Country"]).to_numpy()
    unusable = ~out["Coordinate_Eligible_For_Model"].to_numpy() & ~blocked
    alias = out["Alias_Record"].to_numpy() & ~blocked & ~unusable
    is_node = ~blocked & ~unusable & ~alias

    out["Model_Node_ID"] = pd.Series([pd.NA] * len(out), dtype="object")
    node_ids = [f"NODE-{n:06d}" for n in range(1, int(is_node.sum()) + 1)]
    out.loc[is_node, "Model_Node_ID"] = node_ids

    out["Alias_Names"] = _alias_names(out)

    destination = np.full(len(out), DESTINATION_NODE, dtype=object)
    destination[alias] = EXCLUSION_ALIAS
    destination[unusable] = EXCLUSION_GEOGRAPHY
    destination[blocked] = EXCLUSION_BLOCKING
    out["Record_Destination"] = destination

    nodes = out.loc[is_node, list(MODEL_NODE_COLUMNS)].reset_index(drop=True)
    crosswalk = _crosswalk(out)

    artifacts.output("msa_model_nodes.csv", nodes)
    artifacts.output("source_to_node_crosswalk.csv", crosswalk)
    artifacts.output("standardized_records.csv", _standardized(out))
    artifacts.output(
        "exceptions_blocked_records.csv",
        out.loc[blocked, _exception_columns(out)],
    )
    artifacts.output(
        "exceptions_unusable_geography.csv",
        out.loc[unusable, _exception_columns(out)],
    )
    artifacts.output(
        "assignment_only_nodes.csv",
        nodes.loc[
            nodes["Eligible_For_Metro_Assignment"]
            & ~nodes["Eligible_For_Local_Mass"],
            [
                "Model_Node_ID",
                "City_Display",
                "State_Display",
                "Country_Display",
                "Population_Status",
                "Population_Overlap_Status",
                "Administrative_Unit_Class",
                "Entity_Relationship",
                "Coordinate_Precision_Status",
            ],
        ],
    )
    artifacts.report("eligibility_summary.csv", _eligibility_summary(out, nodes))
    artifacts.report("manual_review_queue.csv", _review_queue(out, config))

    log.record(
        stage=8,
        rule_id="S8.06",
        decision=(
            f"{len(nodes)} model node(s) built from {len(out)} source record(s): "
            f"{int(alias.sum())} alias(es) mapped to a primary node, "
            f"{int(unusable.sum())} record(s) held in the geography exception "
            f"table and {int(blocked.sum())} blocked record(s)."
        ),
        rationale=(
            "One row per distinct settlement node the algorithm may process. "
            "Every other source record keeps a documented destination in the "
            "crosswalk, so the reconciliation in Stage 9 is exact."
        ),
        rows_affected=len(out),
    )
    return out, nodes


# --------------------------------------------------------------------- helpers
def _coordinate_status(frame: pd.DataFrame) -> np.ndarray:
    status = np.full(len(frame), COORDINATE_VALID, dtype=object)
    status[frame["Possible_Region_Centroid"].to_numpy()] = COORDINATE_CENTROID
    status[frame["Zero_Zero_Coordinates"].to_numpy()] = COORDINATE_PLACEHOLDER
    status[
        (frame["Invalid_Latitude"] | frame["Invalid_Longitude"]).to_numpy()
    ] = COORDINATE_INVALID
    status[frame["Missing_Coordinates"].to_numpy()] = COORDINATE_MISSING
    return status


def _quality_summary(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    present = [flag for flag in QUALITY_FLAGS if flag in out.columns]
    raised = out[present].to_numpy(dtype=bool)

    out["Quality_Flag_Count"] = raised.sum(axis=1)
    out["Overall_Data_Quality_Status"] = [
        worst_severity([present[i] for i in np.flatnonzero(row)]) for row in raised
    ]
    out["Cleaning_Action_Summary"] = [
        "; ".join(
            f"{RULES_BY_FLAG[present[i]].rule_id}:{present[i]}"
            for i in np.flatnonzero(row)
        )
        for row in raised
    ]
    out["Manual_Review_Required"] = (
        out["Manual_Entity_Review_Required"].to_numpy()
        | out["Population_Possible_Administrative_Total"].to_numpy()
        | out["Possible_Region_Centroid"].to_numpy()
        | out["Traditional_MSA_Suspected_Error"].to_numpy()
        | out["Placeholder_City_Name"].to_numpy()
    )
    out["Review_Disposition"] = _review_disposition(out)
    return out


def _review_disposition(frame: pd.DataFrame) -> np.ndarray:
    """What actually happened to each flagged record.

    A passing QA gate should mean the roadmap criterion was met, so "detected"
    and "classified" are not allowed to masquerade as "resolved".  Every record
    that raised a flag ends in one of these states, and the ones that still need
    a human say so.
    """
    disposition = np.full(len(frame), DISPOSITION_NOT_REQUIRED, dtype=object)

    # Decided by an evidence-backed rule: merged away, or containment declared.
    resolved = (
        frame["Alias_Record"].to_numpy()
        | np.isin(
            frame["Entity_Relationship"].to_numpy(),
            ["Exact_Duplicate", "Alias_Of_Same_Settlement", "Parent_Child_Geography"],
        )
        | (frame["Population_Overlap_Status"].to_numpy() == "Independent_Populations")
    )
    # Flagged, but accepted under a documented default rather than a human call.
    accepted = (
        frame["Population_Extreme"].to_numpy()
        | frame["Low_Coordinate_Precision"].to_numpy()
        | frame["Population_Unknown"].to_numpy()
        | frame["Missing_Administrative_Region"].to_numpy()
    )
    disposition[accepted] = DISPOSITION_ACCEPTED
    disposition[resolved] = DISPOSITION_AUTO_RESOLVED
    disposition[frame["Manual_Review_Required"].to_numpy()] = DISPOSITION_PENDING
    return disposition


def _eligibility(frame: pd.DataFrame, config: CleaningConfig) -> pd.DataFrame:
    out = frame.copy()
    coordinate_ok = out["Coordinate_Eligible_For_Model"].to_numpy()
    primary = out["Primary_Model_Node"].to_numpy()
    valid_population = out["Population_Clean"].notna().to_numpy()
    unit_class = out["Administrative_Unit_Class"].to_numpy()
    pure_region = unit_class == ADMIN_CLASS_PURE_REGION
    city_region = unit_class == ADMIN_CLASS_CITY_REGION
    unresolved_unit = unit_class == ADMIN_CLASS_UNRESOLVED
    double_count = out["Population_Double_Count_Risk"].to_numpy()
    centroid = out["Possible_Region_Centroid"].to_numpy()
    nested = out["Nested_Geography"].to_numpy()

    # Administrative form decides mass, not merely "looks administrative": a
    # declared metro-relevant city-region keeps its population because it is the
    # only record representing that metro.
    population_ok = valid_population.copy()
    if not config.allow_pure_region_total_mass:
        population_ok &= ~pure_region
    if not config.allow_city_region_mass:
        population_ok &= ~city_region
    if not config.allow_unresolved_unit_mass:
        population_ok &= ~unresolved_unit
    if config.suppress_unresolved_overlap_mass:
        population_ok &= ~double_count
    out["Population_Eligible_For_Model"] = population_ok

    # A rounded coordinate lowers confidence but must not, on its own, delete a
    # declared city-region from anchor detection.
    anchor = primary & coordinate_ok & ~(centroid & ~city_region)
    anchor &= population_ok | (
        config.allow_unknown_population_anchors & ~valid_population
    )
    if config.require_precise_coordinates_for_anchors:
        anchor &= ~out["Low_Coordinate_Precision"].to_numpy()

    out["Eligible_For_Anchor_Detection"] = anchor
    out["Eligible_For_Local_Mass"] = primary & coordinate_ok & population_ok
    out["Eligible_For_Metro_Assignment"] = primary & coordinate_ok
    out["Eligible_For_Metro_Label"] = (
        primary
        & coordinate_ok
        & population_ok
        & ~pure_region
        & ~unresolved_unit
        & ~nested
        & ~(centroid & ~city_region)
        & ~out["Placeholder_City_Name"].to_numpy()
    )
    out["Eligible_For_Validation"] = (
        out["Traditional_MSA_Validation_Eligible"].to_numpy() & coordinate_ok
    )
    out["Eligible_For_Final_Output"] = np.ones(len(out), dtype=bool)
    return out


def _alias_names(frame: pd.DataFrame) -> pd.Series:
    """Alternative display names a metro label may use for a node."""
    aliases = frame.loc[frame["Alias_Record"], ["Mapped_To_Source_Record_ID", "City_Display"]]
    if aliases.empty:
        return pd.Series([""] * len(frame), index=frame.index, dtype="object")
    grouped = (
        aliases.groupby("Mapped_To_Source_Record_ID")["City_Display"]
        .apply(lambda names: "|".join(sorted(set(names))))
    )
    return frame["Source_Record_ID"].map(grouped).fillna("")


def _standardized(frame: pd.DataFrame) -> pd.DataFrame:
    drop = {"Row_Number", "city", "state", "country", "latitude", "longitude",
            "population", "msa", "Unnamed: 0"}
    columns = [column for column in frame.columns if column not in drop]
    return frame[columns]


def _exception_columns(frame: pd.DataFrame) -> list[str]:
    wanted = [
        "Source_Record_ID",
        "Record_Destination",
        "City_Raw",
        "City_Display",
        "State_Raw",
        "Country_Raw",
        "Latitude_Raw",
        "Longitude_Raw",
        "Coordinate_Quality_Status",
        "Population_Raw",
        "Population_Status",
        "Overall_Data_Quality_Status",
        "Cleaning_Action_Summary",
        "Traditional_MSA_Raw",
    ]
    return [column for column in wanted if column in frame.columns]


def _crosswalk(frame: pd.DataFrame) -> pd.DataFrame:
    node_by_source = frame.set_index("Source_Record_ID")["Model_Node_ID"]
    mapped = frame["Mapped_To_Source_Record_ID"].map(node_by_source)
    resolved = frame["Model_Node_ID"].astype("object").fillna(mapped)
    return pd.DataFrame(
        {
            "Source_Record_ID": frame["Source_Record_ID"],
            "Source_Index_Raw": frame["Source_Index_Raw"],
            "Record_Destination": frame["Record_Destination"],
            "Model_Node_ID": frame["Model_Node_ID"],
            "Resolved_Model_Node_ID": resolved,
            "Mapped_To_Source_Record_ID": frame["Mapped_To_Source_Record_ID"],
            "Duplicate_Group_ID": frame["Duplicate_Group_ID"],
            "City_Display": frame["City_Display"],
            "State_Display": frame["State_Display"],
            "Country_Display": frame["Country_Display"],
            "Overall_Data_Quality_Status": frame["Overall_Data_Quality_Status"],
        }
    )


def _eligibility_summary(frame: pd.DataFrame, nodes: pd.DataFrame) -> pd.DataFrame:
    rows = [
        {"measure": "source_records", "records": len(frame)},
        {"measure": "model_nodes", "records": len(nodes)},
    ]
    for destination, count in frame["Record_Destination"].value_counts().items():
        rows.append({"measure": f"destination_{destination}", "records": int(count)})
    for column in (
        "Eligible_For_Anchor_Detection",
        "Eligible_For_Local_Mass",
        "Eligible_For_Metro_Assignment",
        "Eligible_For_Metro_Label",
        "Eligible_For_Validation",
    ):
        rows.append({"measure": column, "records": int(nodes[column].sum())})
    summary = pd.DataFrame(rows)
    summary["share_of_nodes"] = (summary["records"] / max(len(nodes), 1)).round(4)
    return summary


def _review_queue(frame: pd.DataFrame, config: CleaningConfig) -> pd.DataFrame:
    """Manual-review queue ordered by expected modelling impact (Roadmap 9)."""
    columns = [
        "Source_Record_ID",
        "Model_Node_ID",
        "City_Display",
        "State_Display",
        "Country_Display",
        "Population_Raw",
        "Population_Status",
        "Entity_Relationship",
        "Population_Overlap_Status",
        "Administrative_Unit_Class",
        "Administrative_Unit_Rationale",
        "Coordinate_Quality_Status",
        "Overall_Data_Quality_Status",
        "Review_Disposition",
        "Cleaning_Action_Summary",
    ]
    queue = frame.loc[frame["Manual_Review_Required"], columns].copy()
    population = pd.to_numeric(queue["Population_Raw"], errors="coerce")

    entity_or_geography = frame.loc[
        frame["Manual_Review_Required"],
        [
            "Manual_Entity_Review_Required",
            "Population_Possible_Administrative_Total",
            "Possible_Region_Centroid",
        ],
    ].to_numpy(dtype=bool).any(axis=1)
    msa_issue = frame.loc[
        frame["Manual_Review_Required"], "Traditional_MSA_Suspected_Error"
    ].to_numpy(dtype=bool)

    high_impact = entity_or_geography & (
        population.fillna(0).to_numpy() >= config.manual_review_population
    )
    tier = np.where(high_impact, 1, np.where(msa_issue, 2, 3))
    reason = np.where(
        high_impact,
        "Tier 1 - high-population entity or geography risk",
        np.where(
            msa_issue,
            "Tier 2 - Traditional MSA label implausible for the record's state",
            "Tier 3 - lower-impact naming, region or duplicate question",
        ),
    )
    queue["Review_Tier"] = tier
    queue["Review_Reason"] = reason
    queue["_sort_population"] = population.fillna(-1.0)
    return queue.sort_values(
        ["Review_Tier", "_sort_population"], ascending=[True, False]
    ).drop(columns="_sort_population")
