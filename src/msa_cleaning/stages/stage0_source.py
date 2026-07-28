"""Stage 0 - freeze the source and establish governance.

Creates the immutable raw snapshot, the stable ``Source_Record_ID``, the data
dictionary, the dataset version record and the cleaning-rule registry.  No value
is modified in this stage.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts, file_fingerprint
from ..reference import SOURCE_DATA_DICTIONARY
from ..registry import DecisionLog, rules_frame

SOURCE_INDEX_COLUMN = "Unnamed: 0"


def run(
    config: CleaningConfig, artifacts: Artifacts, log: DecisionLog
) -> tuple[pd.DataFrame, dict]:
    """Read the raw file and attach governance metadata."""
    raw = pd.read_csv(config.input_path, dtype=str, keep_default_na=False, na_values=[])
    fingerprint = file_fingerprint(config.input_path)

    index_column = SOURCE_INDEX_COLUMN if SOURCE_INDEX_COLUMN in raw.columns else None
    if index_column is None:
        # Some exports drop the leading blank header instead of naming it.
        blank = [c for c in raw.columns if c.strip() == "" or c.startswith("Unnamed")]
        index_column = blank[0] if blank else None

    frame = raw.copy()
    frame.insert(0, "Row_Number", range(1, len(frame) + 1))

    source_index = pd.Series(pd.NA, index=frame.index, dtype="object")
    index_is_usable = False
    if index_column is not None:
        numeric_index = pd.to_numeric(raw[index_column], errors="coerce")
        index_is_usable = bool(
            numeric_index.notna().all() and numeric_index.is_unique
        )
        source_index = numeric_index

    if index_is_usable:
        frame["Source_Record_ID"] = [
            f"SRC-{int(value):07d}" for value in source_index
        ]
        id_basis = (
            f"source column '{index_column}' (unique, integer, "
            f"range {int(source_index.min())}-{int(source_index.max())})"
        )
    else:
        frame["Source_Record_ID"] = [f"SRC-ROW-{n:07d}" for n in frame["Row_Number"]]
        id_basis = "row position (the supplied index was missing or not unique)"

    frame["Source_Index_Raw"] = source_index
    log.record(
        stage=0,
        rule_id="S0.01",
        decision=f"Source_Record_ID derived from {id_basis}.",
        rationale=(
            "The supplied index is retained as external metadata only. It is "
            "non-contiguous, which indicates the sample was drawn from a larger "
            "extract, so it is never used as a modelling feature."
        ),
        rows_affected=len(frame),
    )
    log.record(
        stage=0,
        rule_id="S0.02",
        decision="Source file fingerprinted and frozen.",
        rationale=(
            f"sha256={fingerprint['sha256'][:16]}..., "
            f"{len(raw)} rows x {len(raw.columns)} columns. The raw file is read "
            "as text and never written back to."
        ),
        rows_affected=len(raw),
    )

    version_record = {
        **fingerprint,
        "read_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "row_count": int(len(raw)),
        "column_count": int(len(raw.columns)),
        "columns": list(raw.columns),
        "source_index_column": index_column,
        "source_index_usable": index_is_usable,
        "cleaning_variant": config.variant,
    }

    artifacts.text("dataset_version.json", json.dumps(version_record, indent=2))
    artifacts.report("data_dictionary.csv", pd.DataFrame(list(SOURCE_DATA_DICTIONARY)))
    artifacts.report("cleaning_rule_registry.csv", rules_frame())
    return frame, version_record
