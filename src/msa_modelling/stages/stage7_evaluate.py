"""Blueprint Stage 7 - evaluate the generated clusters.

Two kinds of measurement, kept separate on purpose.

**Structural metrics** describe the output on its own terms - how many metros,
how large, how far spokes travel, how much of the world is left non-metro. They
need no benchmark and apply to all 215 countries.

**Benchmark agreement** compares the US subset with the cleaning phase's
higher-confidence Traditional MSA subset.  Because our labels are generated
strings they cannot be string-matched against official ones, so agreement is
measured as a *clustering* comparison: for every pair of benchmark cities, do
the two schemes agree on whether they belong together?  That yields pairwise
precision, recall, F1 and the Adjusted Rand Index without needing the label
vocabularies to match.

The benchmark is higher confidence, not ground truth. Disagreement is a prompt
to look at a case, not proof the model is wrong.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import ModellingConfig
from .stage4_assignment import CLASSIFICATION_NON_METRO


def run(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> dict[str, pd.DataFrame | dict]:
    structural = _structural_metrics(nodes, hubs, config)
    benchmark = _benchmark_metrics(nodes)
    return {
        "structural": structural,
        "benchmark": benchmark["summary"],
        "per_msa": benchmark["per_msa"],
        "metrics": {**structural_scalars(structural), **benchmark["scalars"]},
    }


# ------------------------------------------------------------------ structural
def _structural_metrics(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> pd.DataFrame:
    assignable = nodes.loc[nodes["Eligible_For_Metro_Assignment"]]
    metro = assignable.loc[assignable["Is_Metro"]]
    population = assignable["Population_Clean"].fillna(0.0)
    metro_population = metro["Population_Clean"].fillna(0.0)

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
            round(float(assignable["Distance_To_Core_Km"].max(skipna=True)), 2)
            if assignable["Distance_To_Core_Km"].notna().any()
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


# ------------------------------------------------------------------- benchmark
def _benchmark_metrics(nodes: pd.DataFrame) -> dict:
    benchmark = nodes.loc[nodes["Eligible_For_Validation"]].copy()
    if benchmark.empty:  # pragma: no cover - the sample always has US records
        empty = pd.DataFrame(columns=["metric", "value"])
        return {"summary": empty, "per_msa": empty, "scalars": {}}

    traditional_is_metro = ~benchmark["Traditional_MSA_Normalized"].str.contains(
        "NONMETROPOLITAN", na=False
    )
    generated_is_metro = benchmark["Is_Metro"].to_numpy(dtype=bool)

    agree_metro = traditional_is_metro.to_numpy() & generated_is_metro
    agree_non_metro = ~traditional_is_metro.to_numpy() & ~generated_is_metro
    classification_agreement = float(
        (agree_metro | agree_non_metro).sum() / len(benchmark)
    )

    # Clustering agreement is measured only where both schemes name a metro.
    paired = benchmark.loc[traditional_is_metro.to_numpy() & generated_is_metro]
    pairwise = _pairwise_scores(
        paired["Traditional_MSA_Normalized"].to_numpy(),
        paired["Metro_ID"].astype(str).to_numpy(),
    )

    summary = pd.DataFrame(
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
            ("clustering_comparable_records", len(paired)),
            ("pairwise_precision", round(pairwise["precision"], 4)),
            ("pairwise_recall", round(pairwise["recall"], 4)),
            ("pairwise_f1", round(pairwise["f1"], 4)),
            ("adjusted_rand_index", round(pairwise["ari"], 4)),
        ],
        columns=["metric", "value"],
    )

    per_msa = _per_traditional_msa(paired)
    scalars = {str(row.metric): row.value for row in summary.itertuples()}
    return {"summary": summary, "per_msa": per_msa, "scalars": scalars}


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
