# =====================================================================
# 2. Metropolitan-Area Modelling - run the model, read the result,
#    and verify the delivered file.
#
# The implementation lives in src/msa_modelling/; this cell only calls
# its public entry point, run_modelling().
#
# ROOT, PROCESSED_DIR, REPORT_DIR, raw, show() and counts() come from the
# data-cleaning cell above.
# =====================================================================

from msa_modelling.config import ModellingConfig
from msa_modelling.pipeline import run_modelling

OUTPUT_DIR = ROOT / "data" / "output"


def readable(value: float) -> str:
    """Counts as whole numbers, shares and scores to 4 dp, never 2.5385e+04."""
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.4f}"


def thousands(values: pd.Series) -> pd.Series:
    """Population columns with separators and no trailing `.0`."""
    return values.map("{:,.0f}".format)


# ---------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------
# An interpretable operating point, not a fitted optimum. Every value the
# model can be moved on is listed here; the sensitivity table further
# down shows what moving each one does.

modelling_config = ModellingConfig(
    processed_dir=PROCESSED_DIR,
    output_dir=OUTPUT_DIR,
    report_dir=REPORT_DIR,
    cleaning_variant="baseline",
    run_label="baseline",
)

show(
    "Model parameters",
    # dtype="object" keeps the integer thresholds integers instead of
    # promoting the whole column to float for the sake of the weights.
    pd.Series(modelling_config.tunable_parameters(), name="Value", dtype="object")
    .rename_axis("Parameter")
    .to_frame(),
)


# ---------------------------------------------------------------------
# Run the model (Blueprint stages 2-7)
# ---------------------------------------------------------------------

modelling_result = run_modelling(modelling_config)

print()
print(modelling_result.summary())

nodes = modelling_result.nodes    # every settlement, with its assignment
hubs = modelling_result.hubs      # every generated metro
final_output = modelling_result.final


# ---------------------------------------------------------------------
# Cores and hubs
# ---------------------------------------------------------------------

print()
print(f"Candidate cores    : {int(nodes['Is_Metro_Core'].sum()):,}")
print(f"Generated metros   : {len(hubs):,}")
print(f"...polycentric     : {int(hubs['Is_Polycentric'].sum()):,}")
print(f"...cross-border    : {int(hubs['Is_Cross_Border'].sum()):,}")

show(
    "Strongest metropolitan anchors",
    nodes.loc[
        nodes["Is_Metro_Core"],
        [
            "City_Display",
            "State_Display",
            "Country_Display",
            "Population_Clean",
            "Local_Mass_15mi",
            "Regional_Prominence",
            "Anchor_Score",
        ],
    ]
    .sort_values("Anchor_Score", ascending=False)
    .head(15)
    .assign(
        Population_Clean=lambda frame: thousands(frame["Population_Clean"]),
        Local_Mass_15mi=lambda frame: thousands(frame["Local_Mass_15mi"]),
    )
    .round({"Regional_Prominence": 3, "Anchor_Score": 3}),
)

show(
    "Largest generated metros",
    hubs[
        [
            "Metro_ID",
            "Metro_Label",
            "Cluster_Population",
            "Member_Count",
            "Core_Count",
            "Hub_Span_Km",
            "Is_Polycentric",
            "Is_Cross_Border",
        ]
    ]
    .sort_values("Cluster_Population", ascending=False)
    .head(15)
    .assign(
        Cluster_Population=lambda frame: thousands(frame["Cluster_Population"]),
    )
    .round({"Hub_Span_Km": 1}),
)


# ---------------------------------------------------------------------
# Assignment
# ---------------------------------------------------------------------
# Non_Metro is a decision, not a residue: these settlements had no hub
# close enough and heavy enough to pull them in.

show(
    "How every settlement ended up classified",
    counts(nodes, "Metro_Classification", "Classification"),
)

spokes = nodes.loc[nodes["Metro_Classification"] == "Metro_Spoke"]

confidence_bands = (
    pd.cut(
        spokes["Assignment_Confidence"],
        bins=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
        labels=["0.0 - 0.2", "0.2 - 0.4", "0.4 - 0.6", "0.6 - 0.8", "0.8 - 1.0"],
        include_lowest=True,
    )
    .value_counts()
    .sort_index()
    .rename_axis("Assignment confidence")
    .to_frame("Spokes")
)
confidence_bands["Share"] = (confidence_bands["Spokes"] / len(spokes)).map("{:.1%}".format)

show("Confidence of the metro assignments", confidence_bands)

show(
    "The weakest assignments - the ones worth inspecting first",
    spokes[
        [
            "City_Display",
            "State_Display",
            "Country_Display",
            "Metro_Label",
            "Distance_To_Hub_Centre_Km",
            "Core_Attraction",
            "Assignment_Confidence",
        ]
    ]
    .sort_values("Assignment_Confidence")
    .head(12)
    .round({"Distance_To_Hub_Centre_Km": 1, "Core_Attraction": 0}),
)


# ---------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------
# Structural metrics describe the output on its own terms and cover all
# countries. Benchmark metrics compare the US subset with the screened
# Traditional MSA reference - higher confidence, not ground truth - and
# are reported separately for the calibration regions and the held-out
# West, which no parameter choice was allowed to see.

show(
    "Structural metrics (all countries)",
    modelling_result.evaluation["structural"].assign(
        value=lambda frame: frame["value"].map(readable)
    ),
)

show(
    "US benchmark agreement, by split",
    modelling_result.evaluation["benchmark"]
    .pivot(index="metric", columns="split", values="value")
    .apply(lambda column: column.map(readable)),
)

show(
    "Single-settlement metros: a core that nothing else joined",
    modelling_result.evaluation["singletons"]
    .head(12)[
        [
            "Metro_Label",
            "Country_Display",
            "Core_Population",
            "Surrounding_Population",
            "Nearby_Nodes",
            "Nearby_Nodes_In_Other_Metros",
            "Nearby_Nodes_Non_Metro",
        ]
    ]
    .assign(
        Core_Population=lambda frame: thousands(frame["Core_Population"]),
        Surrounding_Population=lambda frame: thousands(frame["Surrounding_Population"]),
    ),
)


# ---------------------------------------------------------------------
# Sensitivity
# ---------------------------------------------------------------------
# Written by `python run_modelling.py --sensitivity`, which moves one
# parameter at a time. It describes behaviour around the chosen
# operating point; it does not declare that point optimal.

sensitivity_path = REPORT_DIR / "modelling_sensitivity_results.csv"

if sensitivity_path.exists():
    sensitivity = pd.read_csv(sensitivity_path)
    show(
        "One parameter moved at a time",
        sensitivity[
            [
                "parameter",
                "value",
                "metros_generated",
                "singleton_metros",
                "share_of_nodes_in_a_metro",
                "calibration_balanced_recall",
                "holdout_balanced_recall",
                "conditional_pairwise_f1",
            ]
        ].head(20),
    )
else:
    print(f"\nNo sensitivity report at {sensitivity_path}")
    print("Generate it with: python run_modelling.py --sensitivity")


# ---------------------------------------------------------------------
# The deliverable
# ---------------------------------------------------------------------

REQUIRED_COLUMNS = [
    "City",
    "State",
    "Latitude",
    "Longitude",
    "Population",
    "Traditional MSA",
    "Your MSA",
]

assert final_output.columns.tolist() == REQUIRED_COLUMNS, (
    f"Expected exactly {REQUIRED_COLUMNS}, got {final_output.columns.tolist()}"
)
assert len(final_output) == len(raw), (
    f"Expected one row per source record ({len(raw):,}), got {len(final_output):,}"
)
assert final_output["Your MSA"].notna().all(), "Every record must carry an MSA verdict"

show("data/output/msa_assignments.csv", final_output.head(10))

print(f"\n{len(final_output):,} rows x {len(REQUIRED_COLUMNS)} columns")
print(f"Final output written to: {modelling_result.final_path}")
