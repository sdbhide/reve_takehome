"""Regression cases for the semantic cleaning decisions.

These tests protect metropolitan concepts rather than pipeline mechanics: a
polycentric metro must keep both of its cores, a province total must not become
a metro, and a declared containment must not be re-derived from population size.
"""

from __future__ import annotations

import pandas as pd
import pytest

from msa_cleaning.config import CleaningConfig
from msa_cleaning.io_utils import Artifacts
from msa_cleaning.registry import DecisionLog
from msa_cleaning.stages import stage9_qa


def where(records: pd.DataFrame, city: str, **filters) -> pd.Series:
    subset = records.loc[records["City_Match"] == city]
    for column, value in filters.items():
        subset = subset.loc[subset[column] == value]
    assert len(subset) == 1, f"expected one {city!r}{filters}, found {len(subset)}"
    return subset.iloc[0]


# ------------------------------------------------- identity vs. overlap (P0)
def test_same_name_across_jurisdictions_keeps_both_populations(records):
    """Kansas City MO and Kansas City KS are one metro with two cores."""
    missouri = where(records, "kansas city", State_Match="missouri")
    kansas = where(records, "kansas city", State_Match="kansas")

    for side in (missouri, kansas):
        assert side["Primary_Model_Node"]
        assert not side["Alias_Record"]
        assert side["Population_Overlap_Status"] == "Independent_Populations"
        assert not side["Population_Double_Count_Risk"]
        assert side["Eligible_For_Local_Mass"], "polycentric core lost its mass"
        assert side["Eligible_For_Anchor_Detection"]


def test_cross_border_twin_cities_both_contribute_mass(records):
    """Bristol VA and Bristol TN sit 150 m apart and are still two cities."""
    virginia = where(records, "bristol", State_Match="virginia")
    tennessee = where(records, "bristol", State_Match="tennessee")

    assert virginia["Population_Overlap_Status"] == "Independent_Populations"
    assert tennessee["Population_Overlap_Status"] == "Independent_Populations"
    assert virginia["Eligible_For_Local_Mass"]
    assert tennessee["Eligible_For_Local_Mass"]


def test_one_region_spelt_twice_still_suppresses_the_duplicate(records):
    """The protection above must not reopen genuine double counting."""
    santiago = records.loc[records["City_Match"] == "santiago"]
    assert len(santiago) == 2
    assert set(santiago["Population_Overlap_Status"]) == {"Unresolved_Overlap"}
    # Exactly one authoritative population survives.
    assert int(santiago["Eligible_For_Local_Mass"].sum()) == 1
    keeper = santiago.loc[santiago["Eligible_For_Local_Mass"]].iloc[0]
    assert keeper["Population_Clean"] == santiago["Population_Clean"].max()
    assert santiago["Manual_Entity_Review_Required"].all()


def test_verified_aliases_still_yield_one_population_bearing_node(result):
    springfields = result.records.loc[
        (result.records["City_Match"] == "springfield")
        & (result.records["State_Match"] == "illinois")
    ]
    assert springfields["Alias_Record"].sum() == 1
    assert int(springfields["Eligible_For_Local_Mass"].sum()) == 1
    assert set(springfields["Population_Overlap_Status"]) == {"Duplicate_Population"}


# ------------------------------------------ administrative taxonomy (P0)
def test_pure_region_total_cannot_anchor_or_carry_mass(records):
    queensland = where(records, "state of queensland")
    assert queensland["Administrative_Unit_Class"] == "Pure_Administrative_Region_Total"
    assert not queensland["Eligible_For_Anchor_Detection"]
    assert not queensland["Eligible_For_Local_Mass"]
    assert not queensland["Eligible_For_Metro_Label"]
    assert queensland["Eligible_For_Final_Output"]


def test_declared_city_region_stays_a_metropolitan_anchor(records):
    """A broad municipal boundary is not a reason to delete a capital metro."""
    hanoi = where(records, "hanoi")
    assert hanoi["Administrative_Unit_Class"] == "Metro_Relevant_City_Region"
    assert hanoi["Eligible_For_Anchor_Detection"], "declared city-region lost anchoring"
    assert hanoi["Eligible_For_Local_Mass"]
    assert hanoi["Boundary_Definition_Warning"]
    assert hanoi["Manual_Review_Required"]


def test_unresolved_unit_is_held_back_and_queued(records):
    balikesir = where(records, "balikesir")
    assert balikesir["Administrative_Unit_Class"] == "Unresolved_Geographic_Unit"
    assert not balikesir["Eligible_For_Local_Mass"]
    assert balikesir["Eligible_For_Metro_Assignment"]
    assert balikesir["Review_Disposition"] == "Pending_Review"


def test_inclusive_variant_admits_unresolved_unit_population(sample_csv, tmp_path):
    config = CleaningConfig(
        input_path=sample_csv,
        processed_dir=tmp_path / "processed",
        report_dir=tmp_path / "reports",
    ).with_variant("inclusive_population")
    from msa_cleaning.pipeline import run_cleaning

    inclusive = run_cleaning(config).records
    balikesir = where(inclusive, "balikesir")
    assert balikesir["Eligible_For_Local_Mass"], "sensitivity variant had no effect"


def test_rounded_coordinate_alone_does_not_decide_administrative_identity(records):
    """Precision affects confidence; it is not proof that a record is a region."""
    hanoi = where(records, "hanoi")
    assert hanoi["Possible_Region_Centroid"]  # the coordinate really is rounded
    assert hanoi["Administrative_Unit_Class"] == "Metro_Relevant_City_Region"
    assert hanoi["Eligible_For_Anchor_Detection"]


# ------------------------------------------- parent/child direction (P0)
def test_declared_child_stays_nested_even_when_it_reports_more_people(records):
    """Shanghai reports 4.0 M here and Pudong 5.2 M; containment is declared."""
    shanghai = where(records, "shanghai")
    pudong = where(records, "pudong")

    assert pudong["Population_Clean"] > shanghai["Population_Clean"]
    assert pudong["Nested_Geography"], "declared child was not treated as nested"
    assert not pudong["Eligible_For_Local_Mass"]
    assert not shanghai["Nested_Geography"], "declared parent was suppressed"
    assert shanghai["Eligible_For_Local_Mass"]
    assert shanghai["Population_Overlap_Status"] == "Nested_Population"


# --------------------------------------------------- substantive QA (P0)
def test_country_retention_check_compares_the_two_layers(result, tmp_path):
    """Dropping a country's nodes must fail the retention gate."""
    nodes = result.model_nodes
    survivors = nodes.loc[nodes["Country_Match"] != "italy"]
    assert len(survivors) < len(nodes)

    checks = stage9_qa.run(
        result.records, survivors, result.config, Artifacts(), DecisionLog()
    )
    retention = checks.loc[checks["check_id"] == "QA-INT-02"].iloc[0]
    assert not retention["passed"]
    assert "italy" in retention["detail"]


def test_ambiguous_candidates_are_not_reported_as_resolved(result):
    entity_check = result.qa_checks.loc[
        result.qa_checks["check_id"] == "QA-ENT-01"
    ].iloc[0]
    ambiguous = result.records.loc[
        result.records["Entity_Relationship"] == "Ambiguous_Relationship"
    ]
    if not ambiguous.empty:
        assert entity_check["status"] == "pass_with_exceptions"
        assert "ambiguous" in entity_check["detail"]


def test_every_flagged_record_carries_a_disposition(result):
    flagged = result.records.loc[result.records["Quality_Flag_Count"] > 0]
    assert (flagged["Review_Disposition"] != "Not_Required").any()
    assert result.records["Review_Disposition"].isin(
        ["Not_Required", "Auto_Resolved", "Accepted_For_Baseline", "Pending_Review"]
    ).all()


def test_independent_populations_are_never_suppressed(result):
    independent = result.records.loc[
        result.records["Population_Overlap_Status"] == "Independent_Populations"
    ]
    assert not independent["Population_Double_Count_Risk"].any()
    gate = result.qa_checks.loc[result.qa_checks["check_id"] == "QA-ENT-04"].iloc[0]
    assert gate["passed"]


# ------------------------------------------------- benchmark confidence (P1)
def test_benchmark_is_labelled_higher_confidence_not_trusted(records, result):
    kanab = where(records, "kanab")
    assert kanab["Traditional_MSA_Validation_Status"] == (
        "Higher_Confidence_Non_Metro_Label"
    )
    assert "us_higher_confidence_benchmark.csv" in result.written


def test_a_wrong_match_inside_the_right_state_is_not_detectable(records):
    """Documents the known limit of the state-code screen.

    Springfield IL carries a Springfield IL label, so the screen passes it.  A
    label naming the wrong metro *within* the correct state would pass too - the
    reason the subset is 'higher confidence' rather than ground truth.
    """
    springfield = records.loc[
        (records["City_Match"] == "springfield")
        & (records["State_Match"] == "illinois")
        & records["Primary_Model_Node"]
    ].iloc[0]
    assert springfield["Traditional_MSA_Validation_Status"] == (
        "Higher_Confidence_Metro_Label"
    )
    assert not springfield["Traditional_MSA_Suspected_Error"]


# ----------------------------------------------- sample support naming (P1)
def test_country_tiers_describe_sample_support(nodes):
    assert "Country_Sample_Support_Tier" in nodes.columns
    assert nodes["Country_Sample_Support_Tier"].str.contains("Sample_Support").any()
    assert not any("Coverage" in column for column in nodes.columns)


def test_country_centroid_screen_is_named_as_a_plausibility_flag(records):
    assert "Country_Centroid_Plausibility_Flag" in records.columns
    assert "Possible_Country_Mismatch" not in records.columns


@pytest.mark.parametrize(
    "variant,expectation",
    [
        ("conservative_entity", "fewer merges"),
        ("aggressive_entity", "more merges"),
    ],
)
def test_entity_variants_move_the_merge_count(sample_csv, tmp_path, variant, expectation):
    from msa_cleaning.pipeline import run_cleaning

    def merges(name: str) -> int:
        config = CleaningConfig(
            input_path=sample_csv,
            processed_dir=tmp_path / name / "processed",
            report_dir=tmp_path / name / "reports",
        )
        config = config if name == "baseline" else config.with_variant(name)
        return int(run_cleaning(config).records["Alias_Record"].sum())

    baseline = merges("baseline")
    changed = merges(variant)
    if expectation == "fewer merges":
        assert changed <= baseline
    else:
        assert changed >= baseline
