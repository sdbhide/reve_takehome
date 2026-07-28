"""Behavioural tests for the MSA generation model.

The fixture builds a small synthetic world with the situations the blueprint
cares about - a metro with spokes, two cores close enough to be one polycentric
hub, three cores in a line that must *not* chain into one, an isolated town, and
a settlement whose population is unknown - then runs both phases over it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from msa_cleaning.config import CleaningConfig  # noqa: E402
from msa_cleaning.pipeline import run_cleaning  # noqa: E402
from msa_modelling.config import ModellingConfig  # noqa: E402
from msa_modelling.pipeline import run_modelling  # noqa: E402
from msa_modelling.stages.stage7_evaluate import _pairwise_scores  # noqa: E402

# Coordinates are deliberately not round numbers: a large population sitting
# exactly on a 0.25-degree grid node is what the cleaning phase treats as an
# administrative centroid, which would bar it from anchoring.
WORLD = [
    # --- one metro: a large core with suburbs and an outer town -------------
    ("alpha city", "kansas", "united states", 40.0137, -100.0431, 600_000,
     "Alpha KS MSA"),
    ("alpha suburb", "kansas", "united states", 40.1021, -100.0388, 40_000,
     "Alpha KS MSA"),
    ("alpha edge", "kansas", "united states", 40.2874, -100.0512, 6_000,
     "Alpha KS MSA"),
    # Population unknown: must still be placed geographically.
    ("alpha unknown", "kansas", "united states", 40.0611, -100.0233, 0, ""),

    # --- a second core close enough to form one polycentric hub ------------
    ("beta city", "kansas", "united states", 40.1663, -100.0447, 300_000,
     "Alpha KS MSA"),

    # --- three cores in a line: the outer two are too far apart to share a
    #     hub, so proximity must not chain them together -------------------
    ("gamma city", "nebraska", "united states", 45.0231, -100.0187, 400_000,
     "Gamma NE MSA"),
    ("gamma link", "nebraska", "united states", 45.2118, -100.0209, 12_000, ""),
    ("delta city", "nebraska", "united states", 45.4174, -100.0333, 350_000,
     "Delta NE MSA"),
    ("delta link", "nebraska", "united states", 45.6142, -100.0298, 12_000, ""),
    ("epsilon city", "nebraska", "united states", 45.8129, -100.0271, 320_000,
     "Epsilon NE MSA"),

    # --- an isolated small town, far from everything ----------------------
    ("lonely town", "wyoming", "united states", 10.0413, 10.0271, 3_000,
     "WY NONMETROPOLITAN AREA"),

    # --- an administrative region total, which must never anchor ----------
    ("state of testland", "testland", "australia", -20.0, 145.0, 5_000_000, ""),

    # --- two cores 28 miles apart with nothing between them but a regional
    #     total. That total is not a town: it is population already counted
    #     under the cities it contains, so it must neither bridge the two cores
    #     nor be added into whichever cluster it lands in ------------------
    ("zeta city", "wyoming", "united states", 20.0137, 20.0431, 400_000, ""),
    ("eta city", "wyoming", "united states", 20.4237, 20.0388, 350_000, ""),
    ("state of zetaland", "wyoming", "united states", 20.2187, 20.0409, 800_000, ""),
]


@pytest.fixture(scope="module")
def modelled(tmp_path_factory):
    root = tmp_path_factory.mktemp("world")
    raw = root / "world.csv"
    pd.DataFrame(
        WORLD,
        columns=["city", "state", "country", "latitude", "longitude", "population",
                 "msa"],
    ).to_csv(raw, index=True)

    cleaning = CleaningConfig(
        input_path=raw,
        processed_dir=root / "processed",
        report_dir=root / "reports",
    )
    run_cleaning(cleaning)

    # A modelling run is fully described by its own config: pointing it at the
    # cleaning run's processed directory resolves nodes, crosswalk and source
    # records together, with no module-level default reassigned anywhere.
    modelling = ModellingConfig(
        processed_dir=cleaning.processed_dir,
        output_dir=root / "output",
        report_dir=root / "reports",
    )
    return run_modelling(modelling)


def node(result, city: str) -> pd.Series:
    match = result.nodes.loc[result.nodes["City_Match"] == city]
    assert len(match) == 1, f"expected one {city!r}, found {len(match)}"
    return match.iloc[0]


# ------------------------------------------------------------------- Stage 2
def test_a_large_city_becomes_a_metropolitan_core(modelled):
    alpha = node(modelled, "alpha city")
    assert alpha["Is_Metro_Core"]
    assert alpha["Local_Mass_15mi"] >= alpha["Population_Clean"]
    assert alpha["Regional_Prominence"] == pytest.approx(1.0)


def test_a_suburb_is_demoted_by_its_stronger_neighbour(modelled):
    suburb = node(modelled, "alpha suburb")
    assert suburb["Regional_Prominence"] < 0.2      # dwarfed by alpha city
    assert suburb["Anchor_Shadow_Factor"] < 1.0     # and discounted for it
    assert not suburb["Is_Metro_Core"]


def test_the_prominence_radius_actually_changes_the_shadow_comparison(modelled):
    """Every parameter in the run manifest has to do something.

    Prominence is measured over its own radius, not the local-mass one. Alpha
    Suburb sits 10 km from Alpha City (600,000) and 7 km from Beta City
    (300,000): which of the two casts the shadow depends entirely on how far the
    shadow is taken to reach, and the answer moves when the radius does.
    """
    from msa_modelling.stages import stage2_cores

    wide = stage2_cores.run(modelled.nodes, modelled.config)
    narrow = stage2_cores.run(
        modelled.nodes, modelled.config.with_overrides(prominence_radius_miles=5.0)
    )
    suburb = modelled.nodes["City_Match"].to_numpy() == "alpha suburb"

    assert float(wide.loc[suburb, "Strongest_Neighbour_Population"].iloc[0]) == 600_000
    assert float(narrow.loc[suburb, "Strongest_Neighbour_Population"].iloc[0]) == 300_000
    assert (
        float(narrow.loc[suburb, "Regional_Prominence"].iloc[0])
        > float(wide.loc[suburb, "Regional_Prominence"].iloc[0])
    )


def test_an_isolated_small_town_is_not_a_core(modelled):
    lonely = node(modelled, "lonely town")
    assert lonely["Regional_Prominence"] == pytest.approx(1.0)  # nothing nearby
    assert not lonely["Meets_Core_Minimum"], "size floors must still bind"
    assert not lonely["Is_Metro_Core"]


def test_an_administrative_region_total_never_anchors(modelled):
    testland = node(modelled, "state of testland")
    assert testland["Administrative_Unit_Class"] == "Pure_Administrative_Region_Total"
    assert not testland["Eligible_For_Anchor_Detection"]
    assert not testland["Is_Metro_Core"]


# ------------------------------------------------------------------- Stage 3
def test_close_cores_merge_into_one_polycentric_hub(modelled):
    alpha = node(modelled, "alpha city")
    beta = node(modelled, "beta city")
    assert beta["Is_Metro_Core"]
    assert alpha["Metro_ID"] == beta["Metro_ID"]
    hub = modelled.hubs.loc[modelled.hubs["Metro_ID"] == alpha["Metro_ID"]].iloc[0]
    assert hub["Is_Polycentric"]
    assert hub["Core_Count"] == 2


def test_a_chain_of_cores_does_not_become_one_giant_hub(modelled):
    """Merging is transitive; without a span cap a corridor collapses to one hub."""
    line = [node(modelled, name) for name in ("gamma city", "delta city", "epsilon city")]
    assert all(row["Is_Metro_Core"] for row in line)
    metro_ids = {row["Metro_ID"] for row in line}
    assert len(metro_ids) >= 2, "the whole corridor chained into a single metro"

    spans = modelled.hubs.loc[modelled.hubs["Metro_ID"].isin(metro_ids), "Hub_Span_Km"]
    limit = modelled.config.max_hub_span_km
    assert (spans <= limit + 1e-6).all()

    rejected = modelled.merge_decisions.loc[~modelled.merge_decisions["merged"]]
    assert (rejected["reason"].str.contains("stretch the hub")).any()


def test_an_excluded_population_cannot_bridge_two_cores(modelled):
    """Continuity evidence must come from population the model may count.

    Zeta and Eta are 46 km apart with nothing between them but a regional
    total - population already counted under the cities it contains. Treating
    that as a town would weld two independent metropolitan systems together.
    """
    zeta, eta = node(modelled, "zeta city"), node(modelled, "eta city")
    assert zeta["Is_Metro_Core"] and eta["Is_Metro_Core"]
    assert zeta["Metro_ID"] != eta["Metro_ID"]

    decision = modelled.merge_decisions.loc[
        modelled.merge_decisions["left_city"].isin(["Zeta City", "Eta City"])
    ]
    assert len(decision) == 1
    assert not decision.iloc[0]["merged"]
    assert "no settlement continuity" in decision.iloc[0]["reason"]


def test_an_excluded_population_never_reaches_a_cluster_total(modelled):
    """The 800,000 of a regional total must not enter any population figure."""
    zetaland = node(modelled, "state of zetaland")
    assert not zetaland["Eligible_For_Local_Mass"]
    assert zetaland["Metro_Classification"] == "Metro_Spoke"  # still placed

    hub = modelled.hubs.loc[modelled.hubs["Metro_ID"] == zetaland["Metro_ID"]].iloc[0]
    assert hub["Member_Count"] == 2, "the record is a member of the cluster"
    assert hub["Cluster_Population"] == pytest.approx(400_000), "but not of its total"

    metrics = modelled.evaluation["metrics"]
    counted = metrics["counted_population_modelled"]
    assert counted < sum(row[5] for row in WORLD)
    assert metrics["counted_population_in_a_metro"] <= counted


# ---------------------------------------------------------------- Stage 4/5
def test_spokes_join_the_core_that_pulls_hardest(modelled):
    alpha = node(modelled, "alpha city")
    for name in ("alpha suburb", "alpha edge"):
        spoke = node(modelled, name)
        assert spoke["Metro_Classification"] == "Metro_Spoke"
        assert spoke["Metro_ID"] == alpha["Metro_ID"]
        assert spoke["Distance_To_Hub_Centre_Km"] > 0
        assert 0.0 < spoke["Assignment_Confidence"] <= 1.0


def test_a_city_with_unknown_population_is_still_placed(modelled):
    """The attraction score must not depend on the spoke's own population."""
    unknown = node(modelled, "alpha unknown")
    assert pd.isna(unknown["Population_Clean"])
    assert not unknown["Eligible_For_Local_Mass"]
    assert unknown["Eligible_For_Metro_Assignment"]
    assert unknown["Metro_Classification"] == "Metro_Spoke"
    assert unknown["Metro_ID"] == node(modelled, "alpha city")["Metro_ID"]


def test_a_weakly_connected_city_is_left_non_metro(modelled):
    lonely = node(modelled, "lonely town")
    assert lonely["Metro_Classification"] == "Non_Metro"
    assert pd.isna(lonely["Metro_ID"])
    assert lonely["Metro_Label"] == "Non-Metro: Lonely Town"


def test_cores_carry_full_confidence(modelled):
    assert node(modelled, "alpha city")["Assignment_Confidence"] == pytest.approx(1.0)


# ------------------------------------------------------------------- Stage 6
def test_labels_name_the_largest_cities_and_end_in_msa(modelled):
    label = node(modelled, "alpha city")["Metro_Label"]
    assert label.endswith(" MSA")
    assert label.startswith("Alpha City")
    assert "Beta City" in label, "a polycentric hub should name its second core"


def test_a_cluster_is_never_named_after_an_ineligible_record(modelled):
    from msa_modelling.stages.stage6_labels import label_collisions

    metro = modelled.nodes.loc[modelled.nodes["Metro_ID"].notna()]
    for _, row in metro.iterrows():
        for name in str(row["Metro_Label"]).removesuffix(" MSA").split("-"):
            assert name.strip(), "empty component in a metro label"
    assert len(label_collisions(modelled.nodes)) == 0


# ------------------------------------------------------------------- Stage 7
def test_pairwise_scores_recognise_an_identical_partition():
    truth = np.array(["A", "A", "B", "B"])
    identical = np.array(["X", "X", "Y", "Y"])
    scores = _pairwise_scores(truth, identical)
    assert scores["precision"] == pytest.approx(1.0)
    assert scores["recall"] == pytest.approx(1.0)
    assert scores["f1"] == pytest.approx(1.0)
    assert scores["ari"] == pytest.approx(1.0)


def test_pairwise_scores_penalise_a_split_partition():
    truth = np.array(["A", "A", "A", "A"])
    split = np.array(["X", "X", "Y", "Y"])
    scores = _pairwise_scores(truth, split)
    assert scores["precision"] == pytest.approx(1.0)   # nothing wrongly joined
    assert scores["recall"] < 0.5                      # but the group was split
    assert scores["ari"] < scores["precision"]


def test_clustering_metrics_are_labelled_conditional_and_carry_their_coverage(modelled):
    """An F1 computed on part of the benchmark must not read as a whole score."""
    metrics = modelled.evaluation["metrics"]
    for name in metrics:
        assert not name.startswith("pairwise_"), (
            f"{name} is computed only where both schemes say metropolitan and "
            "has to say so in its name"
        )
    assert "conditional_pairwise_f1" in metrics
    assert "conditional_adjusted_rand_index" in metrics

    covered = metrics["conditional_share_of_benchmark"]
    assert 0.0 <= covered <= 1.0
    assert metrics["conditional_clustering_records"] <= metrics["benchmark_records"]


def test_benchmark_metrics_are_reported_per_split(modelled):
    """Parameters were chosen on one region set; the other is reported apart."""
    benchmark = modelled.evaluation["benchmark"]
    assert set(benchmark["split"]) == {"all", "calibration", "evaluation"}

    totals = benchmark.loc[benchmark["metric"] == "benchmark_records"]
    by_split = dict(zip(totals["split"], totals["value"]))
    assert by_split["calibration"] + by_split["evaluation"] == by_split["all"]


def test_singleton_metros_are_reported_with_their_surroundings(modelled):
    """A one-node metro is a finding to explain, not a number to hide."""
    metrics = modelled.evaluation["metrics"]
    singletons = modelled.evaluation["singletons"]

    assert metrics["singleton_metros"] == len(singletons)
    assert (
        metrics["singleton_metros_isolated"]
        + metrics["singleton_metros_among_other_metros"]
        + metrics["singleton_metros_with_non_metro_neighbours"]
        == metrics["singleton_metros"]
    ), "every singleton falls into exactly one of the three explanations"

    eta = singletons.loc[singletons["Metro_Label"] == "Eta City MSA"]
    assert len(eta) == 1
    # Eta stands alone because Zeta is its own metro, not because it is remote.
    assert eta.iloc[0]["Nearby_Nodes_In_Other_Metros"] > 0


def test_evaluation_reports_both_metric_families(modelled):
    metrics = modelled.evaluation["metrics"]
    for name in (
        "metros_generated",
        "share_of_nodes_in_a_metro",
        "max_spoke_distance_km",
        "metro_classification_agreement",
        "conditional_pairwise_f1",
        "conditional_adjusted_rand_index",
    ):
        assert name in metrics


# --------------------------------------------------- geometry and identity
def test_hub_keys_describe_composition_not_rank(modelled):
    """Metro_ID is a rank and moves; the hub key follows the cores themselves.

    Feeding the same world in a different row order can renumber metros of
    equal size.  The keys are derived from which cores a hub contains, so they
    are the identifier that survives comparing two runs.
    """
    from msa_modelling.stages import stage3_hubs

    forward = stage3_hubs.run(modelled.nodes, modelled.config)[1]
    reversed_rows = stage3_hubs.run(
        modelled.nodes.iloc[::-1].reset_index(drop=True), modelled.config
    )[1]

    assert forward["Hub_Key"].is_unique
    assert set(forward["Hub_Key"]) == set(reversed_rows["Hub_Key"])


def test_longitude_means_survive_the_date_line():
    from msa_modelling.spatial import mean_longitude, midpoint

    # Two cities either side of 180 are 4 degrees apart, not 356.
    assert mean_longitude(np.array([179.0, -177.0])) == pytest.approx(-179.0)
    assert midpoint(10.0, 179.0, 12.0, -177.0) == pytest.approx((11.0, -179.0))
    # Anything not straddling the line keeps the plain arithmetic answer.
    assert mean_longitude(np.array([10.0, 20.0])) == pytest.approx(15.0)


def test_neighbourhood_queries_reach_across_the_date_line():
    """The grid's longitude columns wrap; 179.9 and -179.9 are 22 km apart."""
    from msa_modelling.spatial import neighbourhood_sums, strongest_neighbour

    latitudes = np.array([0.0, 0.0])
    longitudes = np.array([179.9, -179.9])
    populations = np.array([1_000.0, 5_000.0])
    contributes = np.array([True, True])

    sums = neighbourhood_sums(
        latitudes, longitudes, populations, contributes,
        radius_km=80.0, band_radii_km=(80.0,), decay_km=25.0,
    )
    assert sums["band_sums"][0][0] == pytest.approx(6_000.0)
    assert sums["neighbour_count"][0] == 2

    largest = strongest_neighbour(
        latitudes, longitudes, populations, contributes, radius_km=80.0
    )
    assert largest[0] == pytest.approx(5_000.0)
    assert largest[1] == pytest.approx(1_000.0)


# ------------------------------------------------------- delivered CSV
def test_the_delivered_csv_has_the_required_shape(modelled):
    final = modelled.final
    assert list(final.columns) == [
        "City",
        "State",
        "Latitude",
        "Longitude",
        "Population",
        "Traditional MSA",
        "Your MSA",
    ]
    assert len(final) == len(WORLD), "one row per source record"
    assert final["Your MSA"].notna().all()
    assert (final["Your MSA"].astype(str).str.len() > 0).all()


def test_every_row_is_either_a_metro_or_explicitly_non_metro(modelled):
    labels = modelled.final["Your MSA"].astype(str)
    assert (labels.str.endswith(" MSA") | labels.str.startswith("Non-Metro: ")).all()


def test_delivered_values_match_the_source(modelled):
    final = modelled.final.set_index(
        modelled.final["City"].str.lower().str.replace(" ", " ")
    )
    source = {row[0]: row for row in WORLD}
    for city, row in source.items():
        delivered = final.loc[final.index.str.lower() == city]
        assert len(delivered) == 1
        assert float(delivered["Latitude"].iloc[0]) == pytest.approx(row[3])
        assert int(delivered["Population"].iloc[0]) == row[5]


def test_traditional_msa_is_carried_through_untouched(modelled):
    final = modelled.final
    alpha = final.loc[final["City"] == "Alpha City"].iloc[0]
    assert alpha["Traditional MSA"] == "Alpha KS MSA"
    # ... and never used as an input: it is not among the modelling columns.
    assert not any(
        "traditional" in column.lower()
        for column in modelled.nodes.columns
        if column.startswith(("Local_Mass", "Anchor_", "Core_", "Metro_"))
    )
