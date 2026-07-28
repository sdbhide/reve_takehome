# MSA Generation - Modelling Report

- Run label: `baseline`
- Cleaning variant consumed: `baseline`
- Settlement nodes: 25,385
- Metros generated: 2,420

## Structural metrics

| Metric | Value |
|---|---:|
| nodes_modelled | 25,385 |
| metros_generated | 2,420 |
| polycentric_metros | 452 |
| cross_border_metros | 90 |
| nodes_in_a_metro | 19,524 |
| nodes_non_metro | 5,861 |
| share_of_nodes_in_a_metro | 0.7691 |
| share_of_population_in_a_metro | 0.9524 |
| median_metro_member_count | 1 |
| largest_metro_population | 36,346,820 |
| small_metros | 0 |
| max_spoke_distance_km | 104.61 |
| mean_assignment_confidence | 0.8301 |
| low_confidence_assignments | 57 |

## US benchmark agreement

The Traditional MSA subset is *higher confidence*, not ground truth, and generated labels are new strings - so agreement is measured as a clustering comparison rather than a string match.

| Metric | Value |
|---|---:|
| benchmark_records | 6,025 |
| traditional_metro_records | 4,473 |
| traditional_non_metro_records | 1,552 |
| metro_classification_agreement | 0.8511 |
| recall_of_traditional_metro | 0.8426 |
| recall_of_traditional_non_metro | 0.8756 |
| clustering_comparable_records | 3,769 |
| pairwise_precision | 0.7653 |
| pairwise_recall | 0.9421 |
| pairwise_f1 | 0.8446 |
| adjusted_rand_index | 0.8399 |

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
