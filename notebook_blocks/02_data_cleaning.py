# =====================================================================
# 1. Data Cleaning - run the pipeline and read the result
#
# The implementation lives in src/msa_cleaning/; this cell only calls its
# public entry point, run_cleaning(), and reports what came back.
# =====================================================================

from pathlib import Path
import sys

import pandas as pd
from IPython.display import display

pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 140)


def find_repo_root(start: Path) -> Path:
    """Walk up from `start` until the directory holding src/msa_cleaning is found.

    Lets the notebook run from the repository root or from any subfolder.
    """
    for candidate in [start, *start.parents]:
        if (candidate / "src" / "msa_cleaning").is_dir():
            return candidate
    raise FileNotFoundError(f"No repository root (with src/msa_cleaning) above {start}")


def show(caption: str, frame: pd.DataFrame) -> None:
    """Display a table under a caption, so every output says what it is."""
    print(f"\n{caption}")
    display(frame)


def counts(frame: pd.DataFrame, column: str, label: str) -> pd.DataFrame:
    """Value counts as a captioned one-column table."""
    return (
        frame[column]
        .value_counts(dropna=False)
        .rename_axis(label)
        .to_frame("Records")
    )


ROOT = find_repo_root(Path.cwd().resolve())
sys.path.insert(0, str(ROOT / "src"))

from msa_cleaning.config import CleaningConfig      # noqa: E402
from msa_cleaning.pipeline import run_cleaning      # noqa: E402

RAW_PATH = ROOT / "data" / "raw" / "RevelioLabs_LocationSample_Nov22.csv"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORT_DIR = ROOT / "data" / "reports"


# ---------------------------------------------------------------------
# The supplied file, before anything is decided about it
# ---------------------------------------------------------------------
# keep_default_na=False stops pandas reading city names such as "NA"
# (Namibia's code, and a real place name) as missing values.

raw = pd.read_csv(RAW_PATH, keep_default_na=False, na_values=[""])
raw_population = pd.to_numeric(raw["population"], errors="coerce")

print(f"Source records         : {len(raw):,}")
print(f"Countries              : {raw['country'].nunique():,}")
print(f"Zero population        : {int((raw_population == 0).sum()):,}")
print(f"Missing population     : {int(raw_population.isna().sum()):,}")
print(f"Traditional MSA present: {int(raw['msa'].notna().sum()):,}")

show("The supplied file", raw.head())


# ---------------------------------------------------------------------
# Run the cleaning pipeline (Roadmap stages 0-9)
# ---------------------------------------------------------------------

cleaning_config = CleaningConfig(
    input_path=RAW_PATH,
    processed_dir=PROCESSED_DIR,
    report_dir=REPORT_DIR,
    variant="baseline",
)

cleaning_result = run_cleaning(cleaning_config)

print()
print(cleaning_result.summary())

records = cleaning_result.records          # every source record, standardised
model_nodes = cleaning_result.model_nodes  # the settlements handed to the model


# ---------------------------------------------------------------------
# What the pipeline decided
# ---------------------------------------------------------------------
# Four independent readings of the same records. None of them deletes a
# row - each one only constrains what that row is allowed to do next.

show(
    "Population: zero is read as unknown, never as an empty settlement",
    counts(records, "Population_Status", "Population status"),
)

show(
    "Administrative units: a region total is not a settlement",
    counts(records, "Administrative_Unit_Class", "Administrative unit class"),
)

show(
    "Population overlap: whose residents are already counted somewhere else",
    counts(records, "Population_Overlap_Status", "Population overlap status"),
)

show(
    "Traditional MSA: screened for use as a reference, and for nothing else",
    counts(records, "Traditional_MSA_Validation_Status", "Validation status"),
)


# ---------------------------------------------------------------------
# QA gates
# ---------------------------------------------------------------------
# Unresolved cases are surfaced as pass_with_exceptions rather than
# quietly absorbed, so the count of things still in doubt stays visible.

show(
    "Acceptance checks",
    cleaning_result.qa_checks[["check_id", "group", "status", "severity", "detail"]],
)


# ---------------------------------------------------------------------
# The handoff to modelling
# ---------------------------------------------------------------------
# Five separate permissions, one per modelling function. A settlement can
# be assignable to a metro without being allowed to anchor one, or carry
# population mass without being trusted to name the result.

ELIGIBILITY_COLUMNS = [
    "Eligible_For_Anchor_Detection",
    "Eligible_For_Local_Mass",
    "Eligible_For_Metro_Assignment",
    "Eligible_For_Metro_Label",
    "Eligible_For_Validation",
]

eligibility = pd.DataFrame(
    {
        "Nodes": [int(model_nodes[column].sum()) for column in ELIGIBILITY_COLUMNS],
        "Share": [
            f"{model_nodes[column].mean():.1%}" for column in ELIGIBILITY_COLUMNS
        ],
    },
    index=[
        column.replace("Eligible_For_", "").replace("_", " ")
        for column in ELIGIBILITY_COLUMNS
    ],
).rename_axis("Eligible for")

show(f"Eligibility of the {len(model_nodes):,} settlement nodes", eligibility)

show(
    "The handoff table (a readable subset of its columns)",
    model_nodes[
        [
            "Model_Node_ID",
            "City_Display",
            "State_Display",
            "Country_Display",
            "Latitude_Clean",
            "Longitude_Clean",
            "Population_Clean",
            "Population_Status",
            "Eligible_For_Anchor_Detection",
            "Eligible_For_Metro_Assignment",
        ]
    ].head(),
)

print(f"\nWritten for the modelling phase: {cleaning_result.model_node_path}")
