"""Cleaning-rule registry and decision log (Roadmap Stage 0).

Every flag raised by the pipeline is backed by a rule in :data:`RULES`, and every
judgement call made during a run is appended to a :class:`DecisionLog`.  Together
they satisfy the roadmap's auditability requirement: the cleaned dataset can be
reproduced from the raw file plus this registry, and no rule exists only as an
undocumented manual action.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

import pandas as pd

#: Severity levels, ordered from least to most serious (Roadmap Stage 0).
SEVERITY_ORDER: tuple[str, ...] = (
    "informational",
    "low",
    "medium",
    "high",
    "blocking",
)
SEVERITY_RANK: dict[str, int] = {name: i for i, name in enumerate(SEVERITY_ORDER)}


@dataclass(frozen=True)
class CleaningRule:
    """One documented cleaning rule."""

    rule_id: str
    stage: int
    flag: str
    title: str
    severity: str
    action: str
    description: str

    def __post_init__(self) -> None:
        if self.severity not in SEVERITY_RANK:
            raise ValueError(f"{self.rule_id}: unknown severity {self.severity!r}")


RULES: tuple[CleaningRule, ...] = (
    # ---------------------------------------------------------------- Stage 0
    CleaningRule(
        "S0.01", 0, "", "Assign stable source record identifier", "informational",
        "derive",
        "Every source row receives Source_Record_ID. The supplied 'Unnamed: 0' "
        "column is retained as Source_Index_Raw metadata and never modelled.",
    ),
    CleaningRule(
        "S0.02", 0, "", "Freeze and fingerprint the source file", "informational",
        "record",
        "File name, size, SHA-256, row count and column count are written to the "
        "dataset version record so a future extract can be compared with this one.",
    ),
    # ---------------------------------------------------------------- Stage 1
    CleaningRule(
        "S1.01", 1, "Missing_City", "City is missing or a null placeholder", "blocking",
        "flag+exclude",
        "A record without a usable settlement name cannot be a model node; it is "
        "routed to the blocking exception table.",
    ),
    CleaningRule(
        "S1.02", 1, "Missing_Country", "Country is missing or a null placeholder",
        "blocking", "flag+exclude",
        "Country drives national baselines; without it the record cannot enter the "
        "model node table.",
    ),
    CleaningRule(
        "S1.03", 1, "Missing_State", "Administrative region is missing", "low", "flag",
        "Retained and flagged. The region is never inferred from the city name "
        "(Roadmap 2, safeguards).",
    ),
    CleaningRule(
        "S1.04", 1, "Missing_Latitude", "Latitude is missing or non-numeric", "high",
        "flag+exclude",
        "Excluded from geographic modelling; retained in the exception layer.",
    ),
    CleaningRule(
        "S1.05", 1, "Missing_Longitude", "Longitude is missing or non-numeric", "high",
        "flag+exclude",
        "Excluded from geographic modelling; retained in the exception layer.",
    ),
    CleaningRule(
        "S1.06", 1, "Missing_Population", "Population is missing", "medium",
        "flag+unknown",
        "Population is treated as unknown, never as zero (Roadmap 4.4).",
    ),
    CleaningRule(
        "S1.07", 1, "Invalid_Population_Type", "Population is not numeric", "medium",
        "flag+unknown",
        "The raw value is preserved; the cleaned value is set to unknown.",
    ),
    CleaningRule(
        "S1.08", 1, "Negative_Population", "Population is negative", "high",
        "flag+unknown",
        "Negative population never enters the model (Roadmap Stage 9).",
    ),
    CleaningRule(
        "S1.09", 1, "Unexpected_Schema_Field", "Unexpected source column present",
        "informational", "flag",
        "Columns outside the expected schema are recorded and excluded from the "
        "model node table.",
    ),
    CleaningRule(
        "S1.10", 1, "Placeholder_City_Name", "City name looks like a null placeholder",
        "medium", "flag+review",
        "Values such as 'none' or 'unknown' in the city field. Real settlements "
        "share these names ('None' is a comune in Piedmont), so the record is "
        "retained with its geography but may not name a metro, and is queued for "
        "manual review.",
    ),
    # ---------------------------------------------------------------- Stage 2
    CleaningRule(
        "S2.01", 2, "City_Name_Normalized", "City matching key derived", "informational",
        "derive",
        "Raw, display and matching forms of the city name are stored separately.",
    ),
    CleaningRule(
        "S2.02", 2, "Region_Name_Normalized", "Region matching key derived",
        "informational", "derive",
        "'state' is treated as a generic administrative-region field.",
    ),
    CleaningRule(
        "S2.03", 2, "Country_Name_Normalized", "Country canonicalised", "informational",
        "derive",
        "Country spelling variants are resolved through the declared alias table; "
        "the source wording is preserved in Country_Raw.",
    ),
    CleaningRule(
        "S2.04", 2, "Ambiguous_Country_Name", "Country name resolved via alias", "low",
        "flag+standardise",
        "The raw country name differs from its canonical form (for example "
        "'czech republic' -> 'czechia'); grouping uses the canonical value.",
    ),
    CleaningRule(
        "S2.05", 2, "Missing_Administrative_Region", "No usable administrative region",
        "low", "flag",
        "Equivalent to Missing_State, surfaced under the roadmap's Stage 2 name.",
    ),
    CleaningRule(
        "S2.06", 2, "Nonstandard_Administrative_Level",
        "Region value repeats the city or names a non-state unit", "informational",
        "flag",
        "Local administrative terminology is preserved; the flag only marks the "
        "record for reviewers.",
    ),
    # ---------------------------------------------------------------- Stage 3
    CleaningRule(
        "S3.01", 3, "Population_Zero", "Population reported as zero", "medium",
        "flag+unknown",
        "Zero is treated as unknown: excluded from anchor detection and local mass, "
        "still assignable to a metro (Roadmap 3, default treatment).",
    ),
    CleaningRule(
        "S3.02", 3, "Population_Unknown", "Population unusable for modelling", "medium",
        "flag+unknown",
        "Covers zero, missing, invalid and negative populations. No imputation is "
        "performed in this cleaning version (Roadmap 3, imputation policy).",
    ),
    CleaningRule(
        "S3.03", 3, "Population_Extreme", "Population is an outlier for review",
        "informational", "flag+review",
        "Top-N globally, top-N within country, or a country-relative modified "
        "z-score above threshold. Review only - never an automatic exclusion.",
    ),
    CleaningRule(
        "S3.04", 3, "Population_Possible_Administrative_Total",
        "Population looks like a region total", "high", "flag+exclude_mass",
        "Name patterns and rounded coordinates raise a candidate; the class is "
        "then decided by declared overrides and by the settlement structure "
        "around the coordinate. A Pure_Administrative_Region_Total and an "
        "Unresolved_Geographic_Unit lose anchor, mass and label eligibility; a "
        "declared Metro_Relevant_City_Region keeps them.",
    ),
    CleaningRule(
        "S3.08", 3, "Boundary_Definition_Warning",
        "Population uses a broad municipal boundary", "medium", "flag+review",
        "Set on a declared metro-relevant city-region. The record keeps its "
        "anchor and mass eligibility because it is the only representation of "
        "that metro, but its population covers more than the built-up area.",
    ),
    CleaningRule(
        "S3.05", 3, "Population_Possible_Duplicate",
        "Population may be counted by another record", "high", "flag+exclude_mass",
        "Set from Stage 5 entity resolution for alias and unresolved same-name "
        "overlap groups.",
    ),
    CleaningRule(
        "S3.06", 3, "Population_Possible_Nested_Geography",
        "Population may be nested inside another record", "high", "flag+exclude_mass",
        "Parent/child settlements and administrative units that contain other "
        "records in the file.",
    ),
    CleaningRule(
        "S3.07", 3, "Population_Eligible_For_Model",
        "Population may contribute settlement mass", "informational", "derive",
        "True only for a valid positive population with no overriding quality issue.",
    ),
    # ---------------------------------------------------------------- Stage 4
    CleaningRule(
        "S4.01", 4, "Invalid_Latitude", "Latitude outside [-90, 90]", "high",
        "flag+exclude",
        "Coordinates are never silently corrected (Roadmap 4, corrections).",
    ),
    CleaningRule(
        "S4.02", 4, "Invalid_Longitude", "Longitude outside [-180, 180]", "high",
        "flag+exclude",
        "Coordinates are never silently corrected.",
    ),
    CleaningRule(
        "S4.03", 4, "Missing_Coordinates", "One or both coordinates unusable", "high",
        "flag+exclude",
        "Record is retained in the standardized layer and the exception table but "
        "excluded from geographic modelling.",
    ),
    CleaningRule(
        "S4.04", 4, "Zero_Zero_Coordinates", "Coordinates are exactly (0, 0)", "high",
        "flag+exclude",
        "Treated as a placeholder rather than a location in the Gulf of Guinea.",
    ),
    CleaningRule(
        "S4.05", 4, "Exact_Coordinate_Duplicate", "Coordinates shared with another row",
        "medium", "flag+review",
        "Classified in Stage 5; co-located distinct settlements are not merged.",
    ),
    CleaningRule(
        "S4.06", 4, "Low_Coordinate_Precision", "Coordinate rounded to <=1 decimal",
        "medium", "flag",
        "About 11 km of positional uncertainty, material at a 15-50 mile band.",
    ),
    CleaningRule(
        "S4.07", 4, "Possible_Region_Centroid",
        "Large settlement sitting on a round coordinate grid node", "high",
        "flag+review",
        "Strong evidence that the coordinate is an administrative centroid rather "
        "than a settlement location.",
    ),
    CleaningRule(
        "S4.08", 4, "Country_Centroid_Plausibility_Flag",
        "Record far from the centre of its stated country", "low", "flag+review",
        "A weak plausibility screen, not boundary validation: it compares a "
        "record with the median coordinate of its own country and skips "
        "countries with dispersed territories. Zero flags would not mean country "
        "assignments are verified, and the flag never changes eligibility.",
    ),
    CleaningRule(
        "S4.09", 4, "Coordinate_Eligible_For_Model", "Coordinates usable for distance",
        "informational", "derive",
        "True when both coordinates are present, in bounds and not (0, 0).",
    ),
    # ---------------------------------------------------------------- Stage 5
    CleaningRule(
        "S5.01", 5, "Duplicate_Candidate", "Record participates in a duplicate pair",
        "low", "flag",
        "Candidate generation is deliberately broad; merging is conservative "
        "(Roadmap 5).",
    ),
    CleaningRule(
        "S5.02", 5, "Exact_Duplicate", "Same name, same region, <=1 km apart", "high",
        "merge",
        "Merged into one model node. The highest population is retained as "
        "authoritative and the other record becomes an alias.",
    ),
    CleaningRule(
        "S5.03", 5, "Alias_Of_Same_Settlement",
        "Equivalent name within alias radius and consistent population", "high",
        "merge",
        "Covers transliteration splits such as 'i stanbul' / 'istanbul'.",
    ),
    CleaningRule(
        "S5.04", 5, "Co_Located_Distinct_Settlement",
        "Different names sharing one coordinate", "medium", "flag+review",
        "Never merged automatically: two valid municipalities may share a rounded "
        "coordinate (Roadmap 5, merge policy).",
    ),
    CleaningRule(
        "S5.05", 5, "Parent_Child_Geography",
        "Curated parent settlement / constituent borough pair", "high",
        "flag+exclude_mass",
        "The child population is suppressed from local mass while the parent is "
        "present, preventing double counting.",
    ),
    CleaningRule(
        "S5.06", 5, "Nested_Administrative_Geography",
        "Administrative record containing other records", "high", "flag+exclude_mass",
        "The administrative record keeps its identity but contributes no mass.",
    ),
    CleaningRule(
        "S5.07", 5, "Ambiguous_Relationship", "Duplicate candidate needing review",
        "high", "flag+review",
        "Same name across different regions, or similar names close together. Not "
        "merged; the largest record keeps the population when the overlap is "
        "same-name (Roadmap 5, population aggregation policy).",
    ),
    CleaningRule(
        "S5.08", 5, "Adjacent_Distinct_Cities", "Nearby but distinct settlements",
        "informational", "flag",
        "Explicitly retained as separate nodes.",
    ),
    CleaningRule(
        "S5.09", 5, "Population_Double_Count_Risk",
        "Population overlaps another record's population", "high",
        "flag+exclude_mass",
        "Suppresses local-mass and anchor eligibility for the non-authoritative "
        "member of an overlap group.",
    ),
    CleaningRule(
        "S5.10", 5, "Manual_Entity_Review_Required",
        "Entity relationship needs a human decision", "medium", "flag+review",
        "Prioritised by population so review effort follows modelling impact.",
    ),
    CleaningRule(
        "S5.11", 5, "Alias_Record", "Record mapped onto another model node", "medium",
        "map",
        "Alias records leave the model node table but remain in the crosswalk and "
        "alias table so labels can still use their names.",
    ),
    # ---------------------------------------------------------------- Stage 6
    CleaningRule(
        "S6.01", 6, "Traditional_MSA_Present", "Traditional MSA label supplied",
        "informational", "quarantine",
        "Carried through the pipeline for validation only; never a model feature "
        "(Roadmap 4.6).",
    ),
    CleaningRule(
        "S6.02", 6, "Traditional_MSA_Non_Metro", "Explicit non-metropolitan label",
        "informational", "quarantine",
        "Kept distinct from a missing label so validation can tell them apart.",
    ),
    CleaningRule(
        "S6.03", 6, "Traditional_MSA_Non_US", "MSA label on a non-US record", "medium",
        "flag+exclude_validation",
        "US MSA labels attached to foreign settlements are name-match artefacts and "
        "are excluded from benchmarking.",
    ),
    CleaningRule(
        "S6.04", 6, "Traditional_MSA_Suspected_Error",
        "MSA label inconsistent with the record's state", "medium",
        "flag+exclude_validation",
        "The state codes carried in the label are compared with the record's state; "
        "mismatches are excluded from the trusted benchmark subset.",
    ),
    CleaningRule(
        "S6.05", 6, "Traditional_MSA_Validation_Eligible",
        "Record may be used to benchmark generated clusters", "informational",
        "derive",
        "US record, plausible label, and usable geography.",
    ),
    # ---------------------------------------------------------------- Stage 7
    CleaningRule(
        "S7.01", 7, "Country_Sparse_Sample", "Too few records for stable statistics",
        "medium", "flag",
        "Country-relative thresholds are unstable below the configured minimum.",
    ),
    CleaningRule(
        "S7.02", 7, "Country_High_Zero_Population_Rate",
        "Country has many unknown populations", "medium", "flag",
        "Local mass is systematically understated for these countries.",
    ),
    CleaningRule(
        "S7.03", 7, "Country_Low_Coordinate_Precision",
        "Country has many coarse coordinates", "medium", "flag",
        "Distance-based assignment is less reliable for these countries.",
    ),
    CleaningRule(
        "S7.04", 7, "Country_Relative_Statistics_Eligible",
        "Country supports percentile-based modelling context", "informational",
        "derive",
        "Consumed by the blueprint's country-relative anchor context.",
    ),
    # ---------------------------------------------------------------- Stage 8
    CleaningRule(
        "S8.01", 8, "Eligible_For_Anchor_Detection", "May become a metropolitan core",
        "informational", "derive",
        "Primary node, usable coordinates, and a model-eligible population.",
    ),
    CleaningRule(
        "S8.02", 8, "Eligible_For_Local_Mass", "May contribute population mass",
        "informational", "derive",
        "Excludes unknown, administrative-total and double-counted populations.",
    ),
    CleaningRule(
        "S8.03", 8, "Eligible_For_Metro_Assignment", "May be assigned to a metro",
        "informational", "derive",
        "Requires usable coordinates only, so unknown-population settlements are "
        "still placed geographically.",
    ),
    CleaningRule(
        "S8.04", 8, "Eligible_For_Metro_Label", "May name a generated metro",
        "informational", "derive",
        "Requires a credible settlement-level population.",
    ),
    CleaningRule(
        "S8.05", 8, "Eligible_For_Validation", "May be compared with Traditional MSA",
        "informational", "derive",
        "Trusted US benchmark subset only.",
    ),
    CleaningRule(
        "S8.06", 8, "Eligible_For_Final_Output", "Appears in the delivered dataset",
        "informational", "derive",
        "Every retained record, including assignment-only and exception records.",
    ),
)

RULES_BY_ID: dict[str, CleaningRule] = {rule.rule_id: rule for rule in RULES}
RULES_BY_FLAG: dict[str, CleaningRule] = {
    rule.flag: rule for rule in RULES if rule.flag
}

#: Flags that describe a data *problem*, as opposed to a derived eligibility
#: field or an informational observation.  These drive ``Quality_Flag_Count``,
#: ``Overall_Data_Quality_Status`` and ``Cleaning_Action_Summary``, so a record
#: with nothing wrong with it comes out of the pipeline marked ``clean``.
QUALITY_FLAGS: tuple[str, ...] = tuple(
    rule.flag
    for rule in RULES
    if rule.flag and rule.action != "derive" and rule.severity != "informational"
)


def rules_frame() -> pd.DataFrame:
    """The cleaning-rule registry as a table."""
    return pd.DataFrame([asdict(rule) for rule in RULES])


@dataclass
class DecisionLog:
    """Append-only log of the judgement calls made during a run."""

    entries: list[dict] = field(default_factory=list)

    def record(
        self,
        stage: int,
        decision: str,
        rationale: str,
        rows_affected: int | None = None,
        rule_id: str = "",
    ) -> None:
        self.entries.append(
            {
                "logged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "stage": stage,
                "rule_id": rule_id,
                "decision": decision,
                "rationale": rationale,
                "rows_affected": rows_affected,
            }
        )

    def to_frame(self) -> pd.DataFrame:
        if not self.entries:
            return pd.DataFrame(
                columns=[
                    "logged_at",
                    "stage",
                    "rule_id",
                    "decision",
                    "rationale",
                    "rows_affected",
                ]
            )
        return pd.DataFrame(self.entries)


def severity_of(flag: str) -> str:
    rule = RULES_BY_FLAG.get(flag)
    return rule.severity if rule else "informational"


def worst_severity(flags: list[str]) -> str:
    """Highest severity among ``flags``; ``'clean'`` when none were raised."""
    if not flags:
        return "clean"
    return max((severity_of(flag) for flag in flags), key=SEVERITY_RANK.__getitem__)
