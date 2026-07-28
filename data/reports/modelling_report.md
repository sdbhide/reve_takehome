# MSA Generation - Modelling Report

- Run label: `baseline`
- Cleaning variant consumed: `baseline`
- Settlement nodes: 25,385
- Metros generated: 2,421

## Structural metrics

| Metric | Value |
|---|---:|
| nodes_modelled | 25,385 |
| metros_generated | 2,421 |
| polycentric_metros | 451 |
| cross_border_metros | 90 |
| nodes_in_a_metro | 19,523 |
| nodes_non_metro | 5,862 |
| share_of_nodes_in_a_metro | 0.7691 |
| counted_population_modelled | 2,413,770,354 |
| counted_population_in_a_metro | 2,338,396,101 |
| share_of_population_in_a_metro | 0.9688 |
| median_metro_member_count | 1 |
| largest_metro_population | 36,346,820 |
| small_metros | 0 |
| max_spoke_distance_km | 104.61 |
| mean_assignment_confidence | 0.8301 |
| low_confidence_assignments | 57 |
| singleton_metros | 1,240 |
| share_of_metros_that_are_singletons | 0.5122 |
| median_singleton_metro_population | 155,653 |
| singleton_metros_with_surrounding_population | 549 |
| singleton_metros_isolated | 366 |
| singleton_metros_among_other_metros | 403 |
| singleton_metros_with_non_metro_neighbours | 471 |
| singleton_metro_countries | 149 |

## US benchmark agreement

The Traditional MSA subset is *higher confidence*, not ground truth, and generated labels are new strings - so agreement is measured as a clustering comparison rather than a string match.

`calibration` is the census regions the parameters were chosen on; `evaluation` is the held-out region (West), which no parameter choice was allowed to see.  The four `conditional_*` clustering metrics are computed only over records that *both* schemes call metropolitan - `conditional_share_of_benchmark` says how much of the subset that is, and every metro/non-metro disagreement is outside them.

| Split | Metric | Value |
|---|---|---:|
| all | benchmark_records | 6,025 |
| all | traditional_metro_records | 4,473 |
| all | traditional_non_metro_records | 1,552 |
| all | metro_classification_agreement | 0.8511 |
| all | recall_of_traditional_metro | 0.8426 |
| all | recall_of_traditional_non_metro | 0.8756 |
| all | conditional_clustering_records | 3,769 |
| all | conditional_share_of_benchmark | 0.6256 |
| all | conditional_pairwise_precision | 0.7653 |
| all | conditional_pairwise_recall | 0.9421 |
| all | conditional_pairwise_f1 | 0.8446 |
| all | conditional_adjusted_rand_index | 0.8399 |
| calibration | benchmark_records | 4,939 |
| calibration | traditional_metro_records | 3,649 |
| calibration | traditional_non_metro_records | 1,290 |
| calibration | metro_classification_agreement | 0.8423 |
| calibration | recall_of_traditional_metro | 0.8342 |
| calibration | recall_of_traditional_non_metro | 0.8651 |
| calibration | conditional_clustering_records | 3,044 |
| calibration | conditional_share_of_benchmark | 0.6163 |
| calibration | conditional_pairwise_precision | 0.7761 |
| calibration | conditional_pairwise_recall | 0.9443 |
| calibration | conditional_pairwise_f1 | 0.852 |
| calibration | conditional_adjusted_rand_index | 0.8456 |
| evaluation | benchmark_records | 1,086 |
| evaluation | traditional_metro_records | 824 |
| evaluation | traditional_non_metro_records | 262 |
| evaluation | metro_classification_agreement | 0.8913 |
| evaluation | recall_of_traditional_metro | 0.8799 |
| evaluation | recall_of_traditional_non_metro | 0.9275 |
| evaluation | conditional_clustering_records | 725 |
| evaluation | conditional_share_of_benchmark | 0.6676 |
| evaluation | conditional_pairwise_precision | 0.6633 |
| evaluation | conditional_pairwise_recall | 0.9188 |
| evaluation | conditional_pairwise_f1 | 0.7704 |
| evaluation | conditional_adjusted_rand_index | 0.7529 |

## Largest generated metros

| Metro | Cluster population | Members | Cores | Max spoke km |
|---|---:|---:|---:|---:|
| Shenzhen-Hong Kong-Huizhou MSA | 36,346,820 | 24 | 2 | 79 |
| Mexico City MSA | 31,626,236 | 83 | 1 | 103 |
| Guangzhou-Foshan MSA | 30,436,636 | 6 | 2 | 76 |
| Shanghai MSA | 26,549,301 | 6 | 1 | 85 |
| Bangalore MSA | 23,185,759 | 15 | 2 | 91 |
| London MSA (England) | 22,847,336 | 441 | 1 | 103 |
| Mumbai-Navi Mumbai MSA | 22,635,257 | 41 | 2 | 102 |
| Istanbul MSA | 21,963,111 | 33 | 1 | 102 |
| Delhi MSA | 21,241,070 | 40 | 1 | 101 |
| New York City MSA | 20,622,982 | 593 | 1 | 104 |
| Quezon City-Manila-Taguig City MSA | 20,100,046 | 63 | 11 | 95 |
| Beijing MSA | 19,828,810 | 2 | 1 | 51 |
| Buenos Aires MSA | 19,127,702 | 68 | 1 | 96 |
| Tokyo-Yokohama-Kawasaki MSA | 17,563,819 | 14 | 2 | 81 |
| Lagos MSA | 17,525,088 | 21 | 1 | 78 |

## Parameters

| Parameter | Value |
|---|---:|
| local_mass_decay_km | 25 |
| local_mass_radius_miles | 50 |
| prominence_radius_miles | 50 |
| min_core_population | 50,000 |
| min_core_catchment | 250,000 |
| core_catchment_band_miles | 15 |
| weight_population | 0.45 |
| weight_local_mass | 0.4 |
| weight_country_rank | 0.15 |
| prominence_full_credit | 0.5 |
| min_shadow_factor | 0.25 |
| anchor_score_threshold | 0.35 |
| core_merge_close_miles | 15 |
| core_merge_miles | 35 |
| max_hub_span_miles | 50 |
| max_assignment_miles | 65 |
| min_attraction | 150 |

## What these numbers describe

This is a deterministic geospatial clustering and allocation algorithm. It measures settlement population, surrounding population concentration, great-circle proximity, prominence against the strongest nearby settlement, and modelled attraction `CoreMass / Distance^2`.

It does **not** measure commuting flows, travel time, transport connectivity, employment exchange, border friction, geographic barriers, official administrative definitions, or consistent urban boundaries across countries. Cross-border clusters are demographic and geographic continuity, not proven labour-market integration.

Parameter values are an operating point chosen by examining nearby alternatives, not an optimum: see `modelling_sensitivity_results.csv`. The US benchmark is higher confidence, not ground truth.
