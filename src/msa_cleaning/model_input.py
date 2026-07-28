"""The handoff contract between cleaning and modelling.

The modelling phase starts here and nowhere else::

    from msa_cleaning.model_input import load_model_nodes, anchor_candidates

    nodes = load_model_nodes()                 # data/processed/msa_model_nodes.csv
    anchors = anchor_candidates(nodes)         # Blueprint Stage 2
    mass = local_mass_nodes(nodes)             # Blueprint Stage 2 local mass
    spokes = assignable_nodes(nodes)           # Blueprint Stage 4
    benchmark = validation_subset(nodes)       # Blueprint Stage 7

Each helper answers one of the handoff questions in Roadmap section 12: which
records may become anchors, which contribute population mass, which may only be
assigned, which may name a cluster, and which are suitable for validation.

:func:`model_features` returns the only columns that may be used as model
inputs.  The Traditional MSA columns travel with the data but are not in that
set, which is how the roadmap's quarantine is enforced in code.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .config import DEFAULT_PROCESSED_DIR, MODEL_NODE_FILENAME
from .stages.stage8_model_nodes import MODEL_NODE_COLUMNS
from .stages.stage9_qa import MODEL_FEATURE_COLUMNS, VALIDATION_ONLY_COLUMNS

__all__ = [
    "MODEL_NODE_COLUMNS",
    "MODEL_FEATURE_COLUMNS",
    "VALIDATION_ONLY_COLUMNS",
    "default_model_node_path",
    "default_crosswalk_path",
    "default_standardized_records_path",
    "load_model_nodes",
    "load_crosswalk",
    "load_standardized_records",
    "model_features",
    "anchor_candidates",
    "local_mass_nodes",
    "assignable_nodes",
    "label_candidates",
    "validation_subset",
    "expand_to_source_records",
    "FINAL_OUTPUT_COLUMNS",
]

#: Column order required of the modelling phase's own deliverable (Blueprint 4).
FINAL_OUTPUT_COLUMNS: tuple[str, ...] = (
    "City",
    "State",
    "Latitude",
    "Longitude",
    "Population",
    "Traditional MSA",
    "Your MSA",
)

_BOOLEAN_COLUMNS = (
    "Population_Eligible_For_Model",
    "Population_Double_Count_Risk",
    "Eligible_For_Anchor_Detection",
    "Eligible_For_Local_Mass",
    "Eligible_For_Metro_Assignment",
    "Eligible_For_Metro_Label",
    "Eligible_For_Validation",
    "Eligible_For_Final_Output",
    "Country_Relative_Statistics_Eligible",
    "Manual_Review_Required",
    "Boundary_Definition_Warning",
)


def _variant_path(
    filename: str, variant: str, directory: Path | str | None
) -> Path:
    """Where a cleaning run of ``variant`` writes ``filename``.

    ``directory`` names the cleaning run's processed directory; it defaults to
    the repository's own, which is what a plain ``run_cleaning.py`` produces.
    Passing it is what lets a modelling run consume a cleaning run that lives
    somewhere else, without any caller reassigning a module-level default.
    """
    suffix = "" if variant == "baseline" else f"__{variant}"
    stem, _, extension = filename.rpartition(".")
    root = Path(directory) if directory is not None else DEFAULT_PROCESSED_DIR
    return root / f"{stem}{suffix}.{extension}"


def default_model_node_path(
    variant: str = "baseline", directory: Path | str | None = None
) -> Path:
    return _variant_path(MODEL_NODE_FILENAME, variant, directory)


def default_crosswalk_path(
    variant: str = "baseline", directory: Path | str | None = None
) -> Path:
    return _variant_path("source_to_node_crosswalk.csv", variant, directory)


def default_standardized_records_path(
    variant: str = "baseline", directory: Path | str | None = None
) -> Path:
    return _variant_path("standardized_records.csv", variant, directory)


def _read_csv(path: Path) -> pd.DataFrame:
    """Read a cleaned CSV without letting pandas reinterpret settlement names.

    Default NA parsing would turn the Piedmont comune "None" - and any city
    called "NA" or "Nan" - into a missing value on the way into the model.
    Only genuinely empty fields are treated as missing here; numeric and boolean
    columns are converted explicitly by the callers below.

    ``low_memory=False`` types each column from the whole file rather than
    chunk by chunk, which is what the free-text columns need to come back as
    one dtype instead of raising a mixed-type warning.
    """
    return pd.read_csv(path, keep_default_na=False, na_values=[""], low_memory=False)


def _as_bool(values: pd.Series) -> pd.Series:
    """Coerce an eligibility column to real booleans.

    Depending on the pandas version a boolean CSV column comes back either as a
    bool dtype or as the strings "True"/"False"; both must land on the same
    answer, because a silent all-True column would quietly make every record
    anchor-eligible.
    """
    if pd.api.types.is_bool_dtype(values):
        return values.astype(bool)
    normalised = values.astype("string").str.strip().str.lower()
    unknown = set(normalised.dropna().unique()) - {"true", "false", "1", "0", ""}
    if unknown:
        raise ValueError(f"{values.name}: unexpected boolean values {sorted(unknown)}")
    return normalised.isin({"true", "1"}).to_numpy()


def load_model_nodes(
    path: Path | str | None = None,
    variant: str = "baseline",
    directory: Path | str | None = None,
) -> pd.DataFrame:
    """Load the cleaned settlement nodes with modelling-ready dtypes."""
    resolved = (
        Path(path)
        if path is not None
        else default_model_node_path(variant, directory)
    )
    if not resolved.exists():
        raise FileNotFoundError(
            f"{resolved} not found - run `python run_cleaning.py` first."
        )
    nodes = _read_csv(resolved)
    missing = [column for column in MODEL_NODE_COLUMNS if column not in nodes.columns]
    if missing:
        raise ValueError(f"{resolved} is missing required columns: {missing}")
    for column in _BOOLEAN_COLUMNS:
        nodes[column] = _as_bool(nodes[column])
    for column in ("Latitude_Clean", "Longitude_Clean", "Population_Clean"):
        nodes[column] = pd.to_numeric(nodes[column], errors="coerce")
    nodes["Quality_Flag_Count"] = pd.to_numeric(
        nodes["Quality_Flag_Count"], errors="coerce"
    ).astype("Int64")
    return nodes


def load_crosswalk(
    path: Path | str | None = None,
    variant: str = "baseline",
    directory: Path | str | None = None,
) -> pd.DataFrame:
    """Load the source-record to model-node crosswalk."""
    resolved = (
        Path(path) if path is not None else default_crosswalk_path(variant, directory)
    )
    if not resolved.exists():
        raise FileNotFoundError(
            f"{resolved} not found - run `python run_cleaning.py` first."
        )
    return _read_csv(resolved)


def load_standardized_records(
    path: Path | str | None = None,
    variant: str = "baseline",
    directory: Path | str | None = None,
) -> pd.DataFrame:
    """Load every source record with its raw values and cleaning flags.

    The model works on settlement nodes, but the delivered file needs one row
    per *source* record - including the aliases that were merged away - so the
    raw city, coordinates and population of each original row are needed too.
    """
    resolved = (
        Path(path)
        if path is not None
        else default_standardized_records_path(variant, directory)
    )
    if not resolved.exists():
        raise FileNotFoundError(
            f"{resolved} not found - run `python run_cleaning.py` first."
        )
    return _read_csv(resolved)


def model_features(nodes: pd.DataFrame) -> pd.DataFrame:
    """The only columns permitted as model inputs (Traditional MSA excluded)."""
    return nodes[list(MODEL_FEATURE_COLUMNS)].copy()


def anchor_candidates(nodes: pd.DataFrame) -> pd.DataFrame:
    """Nodes allowed to become metropolitan cores (Blueprint Stage 2)."""
    return nodes.loc[nodes["Eligible_For_Anchor_Detection"]].copy()


def local_mass_nodes(nodes: pd.DataFrame) -> pd.DataFrame:
    """Nodes whose population may contribute to surrounding mass."""
    return nodes.loc[nodes["Eligible_For_Local_Mass"]].copy()


def assignable_nodes(nodes: pd.DataFrame) -> pd.DataFrame:
    """Nodes that may be assigned to a metro or declared non-metro."""
    return nodes.loc[nodes["Eligible_For_Metro_Assignment"]].copy()


def label_candidates(nodes: pd.DataFrame) -> pd.DataFrame:
    """Nodes whose name may appear in a generated metro label (Blueprint Stage 6)."""
    return nodes.loc[nodes["Eligible_For_Metro_Label"]].copy()


def validation_subset(nodes: pd.DataFrame) -> pd.DataFrame:
    """Higher-confidence US benchmark rows for Blueprint Stage 7.

    Screened for non-US labels and for labels naming a state the record is not
    in.  It is not ground truth: a wrong match inside the correct state passes
    the screen, so the model should not be tuned against this subset alone.
    """
    return nodes.loc[nodes["Eligible_For_Validation"]].copy()


def expand_to_source_records(
    nodes: pd.DataFrame,
    crosswalk: pd.DataFrame,
    node_columns: tuple[str, ...] = ("Your MSA",),
) -> pd.DataFrame:
    """Map per-node modelling results back onto every source record.

    Aliases and excluded records inherit the result of the node they resolve to,
    so the modelling phase can deliver a row for every record in the supplied
    file while still having modelled one node per settlement.
    """
    available = [column for column in node_columns if column in nodes.columns]
    keyed = nodes.set_index("Model_Node_ID")[available]
    return crosswalk.join(keyed, on="Resolved_Model_Node_ID")
