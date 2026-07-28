"""Behavioural tests for the cleaning rules that matter to the model."""

from __future__ import annotations

import pandas as pd

from msa_cleaning.geo import haversine_km, neighbour_pairs
from msa_cleaning.normalize import compact_key, core_key, decimal_places, display_name
from msa_cleaning.registry import RULES, RULES_BY_FLAG


def row(records: pd.DataFrame, city: str, **where) -> pd.Series:
    subset = records.loc[records["City_Match"] == city]
    for column, value in where.items():
        subset = subset.loc[subset[column] == value]
    assert len(subset) == 1, f"expected one {city!r} row, found {len(subset)}"
    return subset.iloc[0]


# --------------------------------------------------------------- normalisation
def test_matching_keys_fold_articles_diacritics_and_separators():
    assert core_key("The Bronx") == "bronx"
    assert core_key("City of Westminster") == "westminster"
    assert compact_key("i stanbul") == compact_key("Istanbul") == "istanbul"
    assert compact_key("Gießen") == compact_key("Giessen")


def test_display_names_stay_readable():
    assert display_name("new york") == "New York"
    assert display_name("rio de janeiro") == "Rio de Janeiro"
    assert display_name("winston-salem") == "Winston-Salem"


def test_decimal_places_measures_coordinate_precision():
    assert decimal_places(-22.0) == 0
    assert decimal_places(39.5) == 1
    assert decimal_places(41.37232) == 5


# ------------------------------------------------------------------- geography
def test_haversine_matches_known_distance():
    # New York to London, roughly 5,570 km.
    distance = haversine_km(40.7128, -74.0060, 51.5074, -0.1278)
    assert 5500 < distance < 5620


def test_neighbour_pairs_finds_each_close_pair_once():
    latitudes = [0.0, 0.05, 10.0]
    longitudes = [0.0, 0.05, 10.0]
    pairs = list(neighbour_pairs(latitudes, longitudes, radius_km=25.0))
    assert [(i, j) for i, j, _ in pairs] == [(0, 1)]


# ---------------------------------------------------------------- Stage 0 / 1
def test_every_source_record_keeps_a_stable_id_and_destination(result):
    records = result.records
    assert records["Source_Record_ID"].is_unique
    assert records["Record_Destination"].notna().all()
    crosswalk = result.written["source_to_node_crosswalk.csv"]
    assert len(pd.read_csv(crosswalk)) == len(records)


def test_zero_population_is_unknown_not_literal(records):
    riverton = row(records, "riverton")
    assert riverton["Population_Zero"]
    assert pd.isna(riverton["Population_Clean"])
    assert riverton["Population_Status"] == "Zero_Reported"
    assert not riverton["Eligible_For_Anchor_Detection"]
    assert not riverton["Eligible_For_Local_Mass"]
    assert riverton["Eligible_For_Metro_Assignment"]  # still placed geographically


def test_placeholder_city_names_are_kept_but_cannot_name_a_metro(records):
    comune = row(records, "none")
    assert comune["Placeholder_City_Name"]
    assert not comune["Missing_City"]
    assert comune["Record_Destination"] == "Model_Node"
    assert comune["Eligible_For_Local_Mass"]        # valid geography and population
    assert not comune["Eligible_For_Metro_Label"]   # but never names a cluster
    assert comune["Manual_Review_Required"]

    placeholder = row(records, "unknown")
    assert placeholder["Placeholder_City_Name"]
    assert placeholder["Eligible_For_Metro_Assignment"]
    assert not placeholder["Eligible_For_Metro_Label"]


# ------------------------------------------------------------------- Stage 2
def test_country_spelling_variants_canonicalise(records):
    brno = row(records, "brno")
    ostrava = row(records, "ostrava")
    assert brno["Country_Match"] == ostrava["Country_Match"] == "czechia"
    assert brno["Country_Raw"] == "czech republic"  # source wording preserved
    assert brno["Ambiguous_Country_Name"]


# ------------------------------------------------------------------- Stage 3
def test_administrative_total_is_detected_and_barred_from_mass(records):
    admin = row(records, "sao paulo", State_Match="sao paulo")
    assert admin["Administrative_Unit_Class"] == "Pure_Administrative_Region_Total"
    assert admin["Population_Possible_Administrative_Total"]
    assert admin["Population_Status"] == "Suspected_Administrative_Total"
    assert not admin["Eligible_For_Local_Mass"]
    assert not admin["Eligible_For_Anchor_Detection"]
    assert admin["Eligible_For_Final_Output"]


def test_real_city_inside_that_region_keeps_its_population(records):
    city = row(records, "sao paulo", State_Match="sao paulo state")
    assert city["Population_Clean"] == 10021295
    assert city["Eligible_For_Local_Mass"]


# ------------------------------------------------------------------- Stage 4
def test_precise_coordinates_are_not_treated_as_centroids(records):
    assert not row(records, "springfield", Population_Raw="116250")[
        "Possible_Region_Centroid"
    ]


def test_co_located_records_are_flagged_but_not_merged(records):
    temperley = row(records, "temperley")
    llavallol = row(records, "llavallol")
    assert temperley["Exact_Coordinate_Duplicate"]
    assert llavallol["Exact_Coordinate_Duplicate"]
    assert temperley["Entity_Relationship"] == "Co_Located_Distinct_Settlement"
    assert temperley["Primary_Model_Node"] and llavallol["Primary_Model_Node"]


# ------------------------------------------------------------------- Stage 5
def test_exact_duplicate_merges_and_keeps_the_larger_population(result):
    springfields = result.records.loc[
        (result.records["City_Match"] == "springfield")
        & (result.records["State_Match"] == "illinois")
    ]
    assert len(springfields) == 2
    assert springfields["Alias_Record"].sum() == 1
    primary = springfields.loc[springfields["Primary_Model_Node"]].iloc[0]
    assert primary["Population_Clean"] == 121000
    assert springfields["Duplicate_Group_ID"].nunique() == 1


def test_same_name_in_a_different_state_is_not_merged(records):
    missouri = row(records, "springfield", State_Match="missouri")
    assert missouri["Primary_Model_Node"]
    assert not missouri["Alias_Record"]
    assert missouri["Manual_Entity_Review_Required"]


def test_region_spelling_variants_merge_into_one_settlement(result):
    morelia = result.records.loc[result.records["City_Match"] == "morelia"]
    assert morelia["Alias_Record"].sum() == 1
    assert morelia.loc[morelia["Primary_Model_Node"], "Population_Clean"].iloc[0] == 784776


def test_aliases_never_contribute_separate_mass(result):
    aliases = result.records.loc[result.records["Alias_Record"]]
    assert not aliases["Eligible_For_Local_Mass"].any()
    assert not aliases["Model_Node_ID"].notna().any()


# ------------------------------------------------------------------- Stage 6
def test_traditional_msa_is_quarantined_from_features(nodes):
    from msa_cleaning.model_input import MODEL_FEATURE_COLUMNS, model_features

    features = model_features(nodes)
    assert list(features.columns) == list(MODEL_FEATURE_COLUMNS)
    assert not any("msa" in column.lower() for column in features.columns)


def test_non_us_records_with_us_labels_leave_the_benchmark(records):
    rialto = row(records, "rialto")
    assert rialto["Traditional_MSA_Non_US"]
    assert rialto["Traditional_MSA_Validation_Status"] == "Non_US_Label"
    assert not rialto["Eligible_For_Validation"]


def test_label_state_mismatch_is_flagged(records):
    manhattan = row(records, "manhattan")
    assert manhattan["Traditional_MSA_Suspected_Error"]
    assert manhattan["Traditional_MSA_Validation_Status"] == "Suspected_Name_Match_Error"
    assert not manhattan["Eligible_For_Validation"]


def test_non_metro_labels_stay_distinct_from_missing(records):
    kanab = row(records, "kanab")
    assert kanab["Traditional_MSA_Non_Metro"]
    assert kanab["Traditional_MSA_Validation_Status"] == (
        "Higher_Confidence_Non_Metro_Label"
    )
    assert kanab["Eligible_For_Validation"]


# ------------------------------------------------------------------- Stage 8/9
def test_model_node_table_has_the_required_shape(result, nodes):
    from msa_cleaning.model_input import MODEL_NODE_COLUMNS

    assert list(nodes.columns) == list(MODEL_NODE_COLUMNS)
    assert nodes["Model_Node_ID"].is_unique
    assert nodes["Latitude_Clean"].between(-90, 90).all()
    assert nodes["Longitude_Clean"].between(-180, 180).all()


def test_acceptance_gates_pass(result):
    assert result.blocking_failures.empty, result.blocking_failures.to_dict("records")
    assert result.qa_checks["passed"].all()


def test_every_registered_flag_is_materialised(result):
    missing = [flag for flag in RULES_BY_FLAG if flag not in result.records.columns]
    assert not missing, f"registry flags never written to the data: {missing}"
    assert len({rule.rule_id for rule in RULES}) == len(RULES)


def test_decision_log_records_each_stage(result):
    stages = set(result.decision_log["stage"])
    assert {0, 1, 2, 3, 4, 5, 6, 7, 8, 9} <= stages


def test_loader_round_trips_the_written_model_input(result):
    """The published CSV, re-read through the handoff API, is model-ready."""
    from msa_cleaning.model_input import (
        anchor_candidates,
        assignable_nodes,
        label_candidates,
        load_model_nodes,
        local_mass_nodes,
        validation_subset,
    )

    reloaded = load_model_nodes(result.written["msa_model_nodes.csv"])
    assert len(reloaded) == len(result.model_nodes)
    assert reloaded["Eligible_For_Anchor_Detection"].dtype == bool
    # A settlement called "None" must survive the CSV round trip as a name.
    assert (reloaded["City_Display"] == "None").sum() == 1
    assert reloaded["City_Display"].notna().all()

    assert len(anchor_candidates(reloaded)) == int(
        result.model_nodes["Eligible_For_Anchor_Detection"].sum()
    )
    for subset in (local_mass_nodes, assignable_nodes, label_candidates,
                   validation_subset):
        assert len(subset(reloaded)) <= len(reloaded)


def test_crosswalk_maps_every_source_record_to_a_node_or_exclusion(result):
    from msa_cleaning.model_input import expand_to_source_records, load_crosswalk

    crosswalk = load_crosswalk(result.written["source_to_node_crosswalk.csv"])
    assert len(crosswalk) == len(result.records)
    aliases = crosswalk.loc[crosswalk["Record_Destination"] == "Alias_Mapped_To_Primary_Node"]
    assert aliases["Resolved_Model_Node_ID"].notna().all()

    nodes = result.model_nodes.copy()
    nodes["Your MSA"] = "Example MSA"
    expanded = expand_to_source_records(nodes, crosswalk)
    modelled = expanded.loc[expanded["Resolved_Model_Node_ID"].notna()]
    assert modelled["Your MSA"].notna().all()
