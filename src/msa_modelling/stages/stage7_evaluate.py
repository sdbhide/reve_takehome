"""Blueprint Stage 7 - evaluate the generated clusters.

Two kinds of measurement, kept separate on purpose.

**Structural metrics** describe the output on its own terms - how many metros,
how large, how far spokes travel, how much of the world is left non-metro. They
need no benchmark and apply to all 215 countries.  Every population figure among
them uses the one counted-population rule in :mod:`msa_modelling.population`.

**Benchmark agreement** compares the US subset with the cleaning phase's
higher-confidence Traditional MSA subset.  Because our labels are generated
strings they cannot be string-matched against official ones, so agreement is
measured as a *clustering* comparison: for every pair of benchmark cities, do
the two schemes agree on whether they belong together?  That yields pairwise
precision, recall, F1 and the Adjusted Rand Index without needing the label
vocabularies to match - but only over the records both schemes call
metropolitan, which is why those four are reported as *conditional* and
accompanied by the share of the benchmark they cover.

Every benchmark metric is reported three times: over the whole subset, over the
calibration regions the parameters were chosen on, and over the held-out
regions they were not.  The last is the only one that answers "does this
transfer to US geography the parameters never saw?"

The benchmark is higher confidence, not ground truth. Disagreement is a prompt
to look at a case, not proof the model is wrong.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from msa_cleaning.geo import haversine_km

from ..config import ModellingConfig
from ..population import COUNTED_POPULATION, with_counted_population
from .stage4_assignment import CLASSIFICATION_NON_METRO


def run(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> dict[str, pd.DataFrame | dict]:
    structural = _structural_metrics(nodes, hubs, config)
    benchmark = _benchmark_metrics(nodes, config)
    singletons = _singleton_metros(nodes, hubs, config)
    singleton_rows = _singleton_metrics(singletons, hubs, config)
    structural = pd.concat([structural, singleton_rows], ignore_index=True)
    return {
        "structural": structural,
        "benchmark": benchmark["summary"],
        "per_msa": benchmark["per_msa"],
        "singletons": singletons,
        "metrics": {**structural_scalars(structural), **benchmark["scalars"]},
    }


# ------------------------------------------------------------------ structural
def _structural_metrics(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> pd.DataFrame:
    assignable = with_counted_population(nodes.loc[nodes["Eligible_For_Metro_Assignment"]])
    metro = assignable.loc[assignable["Is_Metro"]]
    # One population definition across the whole evaluation, matching the one
    # Stage 6 uses for cluster totals: a nested or duplicated population that
    # the cleaning phase kept out of metropolitan mass must not reappear here
    # and inflate the share of the world reported as metropolitan.
    population = assignable[COUNTED_POPULATION]
    metro_population = metro[COUNTED_POPULATION]

    rows = [
        ("nodes_modelled", len(assignable)),
        ("metros_generated", len(hubs)),
        ("polycentric_metros", int(hubs["Is_Polycentric"].sum()) if len(hubs) else 0),
        (
            "cross_border_metros",
            int(hubs["Is_Cross_Border"].sum()) if "Is_Cross_Border" in hubs else 0,
        ),
        ("nodes_in_a_metro", len(metro)),
        ("nodes_non_metro", int((assignable["Is_Metro"] == False).sum())),  # noqa: E712
        ("share_of_nodes_in_a_metro", round(len(metro) / max(len(assignable), 1), 4)),
        ("counted_population_modelled", float(population.sum())),
        ("counted_population_in_a_metro", float(metro_population.sum())),
        (
            "share_of_population_in_a_metro",
            round(float(metro_population.sum() / max(population.sum(), 1.0)), 4),
        ),
        (
            "median_metro_member_count",
            float(hubs["Member_Count"].median()) if len(hubs) else 0.0,
        ),
        (
            "largest_metro_population",
            float(hubs["Cluster_Population"].max()) if len(hubs) else 0.0,
        ),
        (
            "small_metros",
            int((hubs["Cluster_Population"] < config.small_metro_population).sum())
            if len(hubs)
            else 0,
        ),
        (
            "max_spoke_distance_km",
            round(float(assignable["Distance_To_Hub_Centre_Km"].max(skipna=True)), 2)
            if assignable["Distance_To_Hub_Centre_Km"].notna().any()
            else 0.0,
        ),
        (
            "mean_assignment_confidence",
            round(float(metro["Assignment_Confidence"].mean()), 4) if len(metro) else 0.0,
        ),
        (
            "low_confidence_assignments",
            int((metro["Assignment_Confidence"] < 0.35).sum()),
        ),
    ]
    return pd.DataFrame(rows, columns=["metric", "value"])


def structural_scalars(structural: pd.DataFrame) -> dict[str, float]:
    return {str(row.metric): row.value for row in structural.itertuples()}


# ------------------------------------------------------------------ singletons
#: Columns of the singleton-metro report.
SINGLETON_COLUMNS = (
    "Metro_ID",
    "Hub_Key",
    "Metro_Label",
    "Country_Display",
    "Core_Population",
    "Cluster_Population",
    "Local_Mass_50mi",
    "Surrounding_Population",
    "Nearby_Nodes",
    "Nearby_Nodes_In_Other_Metros",
    "Nearby_Nodes_Non_Metro",
)


def _neighbourhood_composition(
    singletons: pd.DataFrame, nodes: pd.DataFrame, config: ModellingConfig
) -> pd.DataFrame:
    """For each singleton core, what the settlements around it ended up as.

    This is the question the singleton count cannot answer on its own.  A
    one-node metro surrounded by nothing is an isolated regional centre; one
    surrounded by settlements that all became *other* metros is a dense region
    the hub-span cap deliberately kept apart; one surrounded by settlements left
    non-metro is the assignment threshold biting.  Reporting the three counts
    separately is what makes the number interpretable instead of alarming.
    """
    empty = pd.DataFrame(
        0,
        index=singletons.index,
        columns=["Nearby_Nodes", "Nearby_Nodes_In_Other_Metros", "Nearby_Nodes_Non_Metro"],
    )
    others = nodes.loc[nodes["Eligible_For_Metro_Assignment"]]
    if singletons.empty or others.empty:  # pragma: no cover - guarded by caller
        return empty

    target_lat = others["Latitude_Clean"].to_numpy(dtype=float)
    target_lon = others["Longitude_Clean"].to_numpy(dtype=float)
    target_metro = others["Metro_ID"].astype(str).to_numpy()
    target_is_metro = others["Is_Metro"].to_numpy(dtype=bool)

    source_lat = singletons["Latitude_Clean"].to_numpy(dtype=float)
    source_lon = singletons["Longitude_Clean"].to_numpy(dtype=float)
    own_metro = singletons["Metro_ID"].astype(str).to_numpy()

    counts = np.zeros((len(singletons), 3), dtype=int)
    for start in range(0, len(singletons), 128):
        stop = min(start + 128, len(singletons))
        distances = haversine_km(
            source_lat[start:stop][:, None],
            source_lon[start:stop][:, None],
            target_lat[None, :],
            target_lon[None, :],
        )
        near = (distances <= config.max_assignment_km) & (distances > 0.0)
        elsewhere = near & (target_metro[None, :] != own_metro[start:stop][:, None])
        counts[start:stop, 0] = near.sum(axis=1)
        counts[start:stop, 1] = (elsewhere & target_is_metro[None, :]).sum(axis=1)
        counts[start:stop, 2] = (elsewhere & ~target_is_metro[None, :]).sum(axis=1)
    return pd.DataFrame(counts, index=singletons.index, columns=empty.columns)


def _singleton_metros(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> pd.DataFrame:
    """The metros that contain exactly one settlement, with their surroundings.

    A one-node metro is not by itself a defect, and the median generated metro
    is one.  It can be a genuinely isolated regional centre, a municipality
    whose boundary already contains its own suburbs, a country the sample
    covers thinly, or an assignment threshold that refused every neighbour.
    Those are different situations with different consequences downstream, and
    nothing in the headline metrics tells them apart - so the surrounding local
    mass is reported next to each one, and a reader can see which it is.
    """
    if hubs.empty or "Member_Count" not in hubs:  # pragma: no cover
        return pd.DataFrame(columns=SINGLETON_COLUMNS)

    singles = hubs.loc[hubs["Member_Count"] == 1]
    cores = nodes.loc[nodes["Core_Hub_ID"].notna()]
    joined = singles.merge(
        cores,
        left_on="Metro_ID",
        right_on="Core_Hub_ID",
        how="left",
        suffixes=("", "_node"),
    )
    if joined.empty:
        return pd.DataFrame(columns=SINGLETON_COLUMNS)

    core_population = joined["Population_Clean"].fillna(0.0)
    local_mass = joined.get("Local_Mass_50mi", pd.Series(0.0, index=joined.index))
    # Population within 50 miles that is *not* this settlement's own. It is the
    # number that separates "isolated" from "surrounded but unattached".
    joined["Core_Population"] = core_population
    joined["Surrounding_Population"] = (local_mass.fillna(0.0) - core_population).clip(
        lower=0.0
    )
    joined["Metro_Label"] = joined.get("Metro_Label", pd.Series("", index=joined.index))
    joined = joined.join(_neighbourhood_composition(joined, nodes, config))
    columns = [column for column in SINGLETON_COLUMNS if column in joined.columns]
    return (
        joined[columns]
        .sort_values("Surrounding_Population", ascending=False)
        .reset_index(drop=True)
    )


def _singleton_metrics(
    singletons: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> pd.DataFrame:
    """Headline counts for the singleton report above."""
    count = len(singletons)
    surrounded = (
        int((singletons["Surrounding_Population"] >= config.min_core_population).sum())
        if count
        else 0
    )
    rows = [
        ("singleton_metros", count),
        ("share_of_metros_that_are_singletons", round(count / max(len(hubs), 1), 4)),
        (
            "median_singleton_metro_population",
            float(singletons["Cluster_Population"].median()) if count else 0.0,
        ),
        ("singleton_metros_with_surrounding_population", surrounded),
        # The three reasons a metro ends up with one node, counted separately.
        # Only the third is the assignment threshold's doing; the first is what
        # the sample contains and the second is the hub-span cap working.
        (
            "singleton_metros_isolated",
            int((singletons["Nearby_Nodes"] == 0).sum()) if count else 0,
        ),
        (
            "singleton_metros_among_other_metros",
            int(
                (
                    (singletons["Nearby_Nodes"] > 0)
                    & (singletons["Nearby_Nodes_Non_Metro"] == 0)
                ).sum()
            )
            if count
            else 0,
        ),
        (
            "singleton_metros_with_non_metro_neighbours",
            int((singletons["Nearby_Nodes_Non_Metro"] > 0).sum()) if count else 0,
        ),
        (
            "singleton_metro_countries",
            int(singletons["Country_Display"].nunique()) if count else 0,
        ),
    ]
    return pd.DataFrame(rows, columns=["metric", "value"])


# ------------------------------------------------------------------- benchmark
#: The four US census regions, used to split the benchmark deterministically.
#: Any US state not listed here falls to the calibration side rather than
#: silently enlarging the holdout.
US_CENSUS_REGIONS: dict[str, tuple[str, ...]] = {
    "Northeast": (
        "connecticut", "maine", "massachusetts", "new hampshire", "new jersey",
        "new york", "pennsylvania", "rhode island", "vermont",
    ),
    "Midwest": (
        "illinois", "indiana", "iowa", "kansas", "michigan", "minnesota",
        "missouri", "nebraska", "north dakota", "ohio", "south dakota",
        "wisconsin",
    ),
    "South": (
        "alabama", "arkansas", "delaware", "district of columbia", "florida",
        "georgia", "kentucky", "louisiana", "maryland", "mississippi",
        "north carolina", "oklahoma", "south carolina", "tennessee", "texas",
        "virginia", "washington d c", "west virginia",
    ),
    "West": (
        "alaska", "arizona", "california", "colorado", "hawaii", "idaho",
        "montana", "nevada", "new mexico", "oregon", "utah", "washington",
        "wyoming",
    ),
}

_REGION_OF_STATE = {
    state: region for region, states in US_CENSUS_REGIONS.items() for state in states
}

SPLIT_ALL = "all"
SPLIT_CALIBRATION = "calibration"
SPLIT_EVALUATION = "evaluation"


def benchmark_split(benchmark: pd.DataFrame, config: ModellingConfig) -> pd.Series:
    """Which side of the calibration / holdout line each benchmark record is on.

    The split is by census region and fixed in configuration, so it is the same
    on every run and can be stated in the write-up.  It is deliberately *not*
    random: neighbouring settlements of one metropolitan area would land on both
    sides of a random split, and a held-out suburb whose core was used for
    tuning is not held out in any useful sense.
    """
    region = benchmark["State_Match"].map(_REGION_OF_STATE)
    held_out = region.isin(config.benchmark_holdout_regions).to_numpy()
    return pd.Series(
        np.where(held_out, SPLIT_EVALUATION, SPLIT_CALIBRATION),
        index=benchmark.index,
        dtype="object",
    )


def _benchmark_metrics(nodes: pd.DataFrame, config: ModellingConfig) -> dict:
    benchmark = nodes.loc[nodes["Eligible_For_Validation"]].copy()
    if benchmark.empty:  # pragma: no cover - the sample always has US records
        empty = pd.DataFrame(columns=["split", "metric", "value"])
        return {"summary": empty, "per_msa": empty, "scalars": {}}

    benchmark["Benchmark_Split"] = benchmark_split(benchmark, config)
    splits = {
        SPLIT_ALL: benchmark,
        SPLIT_CALIBRATION: benchmark.loc[
            benchmark["Benchmark_Split"] == SPLIT_CALIBRATION
        ],
        SPLIT_EVALUATION: benchmark.loc[
            benchmark["Benchmark_Split"] == SPLIT_EVALUATION
        ],
    }

    summaries: list[pd.DataFrame] = []
    scalars: dict[str, float] = {}
    per_msa = pd.DataFrame()
    for split, frame in splits.items():
        rows, paired = _split_metrics(frame)
        summaries.append(rows.assign(split=split)[["split", "metric", "value"]])
        prefix = "" if split == SPLIT_ALL else f"{split}_"
        scalars.update(
            {f"{prefix}{row.metric}": row.value for row in rows.itertuples()}
        )
        if split == SPLIT_ALL:
            per_msa = _per_traditional_msa(paired)

    return {
        "summary": pd.concat(summaries, ignore_index=True),
        "per_msa": per_msa,
        "scalars": scalars,
    }


def _split_metrics(benchmark: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Agreement metrics for one benchmark subset, plus its conditional subset.

    Two families live here and they measure different things.

    *Classification* metrics cover every record in the subset: does the model
    agree with the benchmark about metropolitan versus not?

    *Conditional clustering* metrics - pairwise precision, recall, F1 and the
    Adjusted Rand Index - are computed only over the records that **both**
    schemes call metropolitan.  They answer "when both schemes place a city in
    some metro, do they place the same cities together?", which is a real
    question but a narrower one: every metro/non-metro disagreement is dropped
    before they are computed.  The names carry the word ``conditional`` so that
    an F1 of 0.85 cannot be read as a whole-pipeline score, and the share of
    the subset they cover is reported alongside them.
    """
    if benchmark.empty:  # pragma: no cover - guarded by the caller
        return pd.DataFrame(columns=["metric", "value"]), benchmark

    traditional_is_metro = ~benchmark["Traditional_MSA_Normalized"].str.contains(
        "NONMETROPOLITAN", na=False
    )
    generated_is_metro = benchmark["Is_Metro"].to_numpy(dtype=bool)

    agree_metro = traditional_is_metro.to_numpy() & generated_is_metro
    agree_non_metro = ~traditional_is_metro.to_numpy() & ~generated_is_metro
    classification_agreement = float(
        (agree_metro | agree_non_metro).sum() / len(benchmark)
    )

    paired = benchmark.loc[traditional_is_metro.to_numpy() & generated_is_metro]
    pairwise = _pairwise_scores(
        paired["Traditional_MSA_Normalized"].to_numpy(),
        paired["Metro_ID"].astype(str).to_numpy(),
    )

    rows = pd.DataFrame(
        [
            ("benchmark_records", len(benchmark)),
            ("traditional_metro_records", int(traditional_is_metro.sum())),
            ("traditional_non_metro_records", int((~traditional_is_metro).sum())),
            ("metro_classification_agreement", round(classification_agreement, 4)),
            (
                "recall_of_traditional_metro",
                round(
                    float(agree_metro.sum() / max(int(traditional_is_metro.sum()), 1)), 4
                ),
            ),
            (
                "recall_of_traditional_non_metro",
                round(
                    float(
                        agree_non_metro.sum() / max(int((~traditional_is_metro).sum()), 1)
                    ),
                    4,
                ),
            ),
            ("conditional_clustering_records", len(paired)),
            (
                "conditional_share_of_benchmark",
                round(float(len(paired) / max(len(benchmark), 1)), 4),
            ),
            ("conditional_pairwise_precision", round(pairwise["precision"], 4)),
            ("conditional_pairwise_recall", round(pairwise["recall"], 4)),
            ("conditional_pairwise_f1", round(pairwise["f1"], 4)),
            ("conditional_adjusted_rand_index", round(pairwise["ari"], 4)),
        ],
        columns=["metric", "value"],
    )
    return rows, paired


def _pairwise_scores(truth: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    """Pairwise precision/recall/F1 and ARI from a contingency table.

    Both schemes partition the same records; comparing partitions sidesteps the
    fact that our labels and the official ones are different strings.
    """
    if truth.size < 2:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0, "ari": 0.0}

    table = pd.crosstab(pd.Series(truth), pd.Series(predicted)).to_numpy()
    row_sums = table.sum(axis=1)
    column_sums = table.sum(axis=0)
    total = table.sum()

    def pairs(values: np.ndarray) -> float:
        return float((values * (values - 1) / 2).sum())

    both = pairs(table.ravel())
    same_truth = pairs(row_sums)
    same_predicted = pairs(column_sums)
    all_pairs = total * (total - 1) / 2

    precision = both / same_predicted if same_predicted else 0.0
    recall = both / same_truth if same_truth else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )

    expected = same_truth * same_predicted / all_pairs if all_pairs else 0.0
    maximum = 0.5 * (same_truth + same_predicted)
    ari = (both - expected) / (maximum - expected) if maximum != expected else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "ari": ari}


def _per_traditional_msa(paired: pd.DataFrame) -> pd.DataFrame:
    """For each official MSA, how cleanly one generated cluster covers it."""
    if paired.empty:
        return pd.DataFrame(
            columns=[
                "Traditional_MSA",
                "records",
                "generated_clusters",
                "dominant_cluster_share",
                "dominant_generated_label",
            ]
        )
    rows = []
    for name, group in paired.groupby("Traditional_MSA_Normalized"):
        counts = group["Metro_ID"].value_counts()
        dominant = counts.index[0]
        rows.append(
            {
                "Traditional_MSA": name,
                "records": len(group),
                "generated_clusters": int(counts.size),
                "dominant_cluster_share": round(float(counts.iloc[0] / len(group)), 4),
                "dominant_generated_label": group.loc[
                    group["Metro_ID"] == dominant, "Metro_Label"
                ].iloc[0],
            }
        )
    return pd.DataFrame(rows).sort_values(
        ["records", "dominant_cluster_share"], ascending=[False, True]
    )


def non_metro_share(nodes: pd.DataFrame) -> float:
    assignable = nodes.loc[nodes["Eligible_For_Metro_Assignment"]]
    if assignable.empty:  # pragma: no cover
        return 0.0
    return float(
        (assignable["Metro_Classification"] == CLASSIFICATION_NON_METRO).mean()
    )
