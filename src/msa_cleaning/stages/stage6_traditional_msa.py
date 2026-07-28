"""Stage 6 - isolate and prepare the Traditional MSA field.

The supplied ``msa`` column is a US-specific, noisy benchmark.  It is preserved
verbatim, normalised into a comparable label, and given a validation-confidence
status - but it never touches identity, geography, population or duplicate
decisions (Roadmap 4.6).  The pipeline enforces that quarantine in Stage 9.

The retained subset is *higher confidence*, not ground truth.  Matching the
record's state against the state codes carried in the label removes obvious
name-match errors; it cannot detect a wrong match inside the right state, a
stale MSA definition, or an incorrect non-metro label.  The model should not be
tuned against this subset alone.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts
from ..normalize import is_blank
from ..reference import BENCHMARK_COUNTRY, US_STATE_ABBREVIATIONS
from ..registry import DecisionLog

STATUS_TRUSTED_METRO = "Higher_Confidence_Metro_Label"
STATUS_TRUSTED_NON_METRO = "Higher_Confidence_Non_Metro_Label"
STATUS_MISSING = "Missing_Label"
STATUS_NAME_MATCH_ERROR = "Suspected_Name_Match_Error"
STATUS_GEOGRAPHIC_MISMATCH = "Suspected_Geographic_Mismatch"
STATUS_NON_US = "Non_US_Label"
STATUS_AMBIGUOUS = "Ambiguous_Label"
STATUS_EXCLUDED = "Excluded_From_Validation"

_NON_METRO_RE = re.compile(r"NON\s*-?\s*METROPOLITAN", re.IGNORECASE)
_STATE_CODES_RE = re.compile(
    r"\b([A-Z]{2}(?:-[A-Z]{2})*)\b(?=\s+(?:MSA|MICROPOLITAN|NONMETROPOLITAN)|\s*$)"
)


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()
    raw = out["Traditional_MSA_Raw"].fillna("")

    present = raw.map(lambda v: not is_blank(v, config.null_tokens)).to_numpy()
    normalized = raw.map(_normalize_label)
    non_metro = np.array([bool(_NON_METRO_RE.search(v)) for v in raw]) & present
    is_us = (out["Country_Match"] == BENCHMARK_COUNTRY).to_numpy()

    label_states = raw.map(_label_state_codes)
    record_state = out["State_Match"].map(US_STATE_ABBREVIATIONS.get)
    checkable = present & is_us & record_state.notna().to_numpy() & (
        label_states.map(len).to_numpy() > 0
    )
    mismatch = checkable & np.array(
        [
            abbreviation not in codes
            for abbreviation, codes in zip(record_state.fillna(""), label_states)
        ]
    )

    out["Traditional_MSA_Normalized"] = normalized.where(pd.Series(present, index=out.index), "")
    out["Traditional_MSA_Label_States"] = label_states.map(
        lambda codes: "-".join(sorted(codes))
    )
    out["Traditional_MSA_Present"] = present
    out["Traditional_MSA_Non_Metro"] = non_metro
    out["Traditional_MSA_Non_US"] = present & ~is_us
    out["Traditional_MSA_Suspected_Error"] = mismatch

    status = np.full(len(out), STATUS_MISSING, dtype=object)
    status[present & ~is_us] = STATUS_NON_US
    status[present & is_us & non_metro] = STATUS_TRUSTED_NON_METRO
    status[present & is_us & ~non_metro] = STATUS_TRUSTED_METRO
    status[present & is_us & ~checkable] = STATUS_AMBIGUOUS
    status[mismatch & non_metro] = STATUS_GEOGRAPHIC_MISMATCH
    status[mismatch & ~non_metro] = STATUS_NAME_MATCH_ERROR

    usable_geography = out["Coordinate_Eligible_For_Model"].to_numpy()
    eligible = (
        np.isin(status, [STATUS_TRUSTED_METRO, STATUS_TRUSTED_NON_METRO])
        & usable_geography
    )
    status[~eligible & np.isin(status, [STATUS_TRUSTED_METRO, STATUS_TRUSTED_NON_METRO])] = (
        STATUS_EXCLUDED
    )

    out["Traditional_MSA_Validation_Status"] = status
    out["Traditional_MSA_Validation_Eligible"] = eligible

    validation_columns = [
        "Source_Record_ID",
        "City_Display",
        "State_Display",
        "Country_Display",
        "Latitude_Clean",
        "Longitude_Clean",
        "Traditional_MSA_Raw",
        "Traditional_MSA_Normalized",
        "Traditional_MSA_Label_States",
        "Traditional_MSA_Non_Metro",
        "Traditional_MSA_Validation_Status",
        "Traditional_MSA_Validation_Eligible",
    ]
    artifacts.output("traditional_msa_validation.csv", out[validation_columns])
    artifacts.output(
        "us_higher_confidence_benchmark.csv",
        out.loc[out["Traditional_MSA_Validation_Eligible"], validation_columns],
    )
    artifacts.report(
        "traditional_msa_exceptions.csv",
        out.loc[
            out["Traditional_MSA_Non_US"] | out["Traditional_MSA_Suspected_Error"],
            validation_columns + ["Country_Raw", "State_Raw"],
        ],
    )
    artifacts.report(
        "traditional_msa_status_summary.csv",
        pd.Series(status).value_counts().rename_axis(
            "validation_status"
        ).reset_index(name="records"),
    )

    log.record(
        stage=6,
        rule_id="S6.03",
        decision=(
            f"{int(out['Traditional_MSA_Non_US'].sum())} non-US record(s) carry a US "
            "MSA label and are excluded from benchmarking."
        ),
        rationale=(
            "A US MSA label on a settlement outside the US is a city-name matching "
            "artefact, not a metropolitan fact."
        ),
        rows_affected=int(out["Traditional_MSA_Non_US"].sum()),
    )
    log.record(
        stage=6,
        rule_id="S6.04",
        decision=(
            f"{int(mismatch.sum())} US record(s) carry an MSA label whose state "
            "codes do not include the record's own state."
        ),
        rationale=(
            "The state codes embedded in the supplied label are compared with "
            "the record's state. These records stay in the dataset but leave "
            "the benchmark subset. The check is one-sided: passing it raises "
            "confidence but does not prove the MSA assignment is correct."
        ),
        rows_affected=int(mismatch.sum()),
    )
    log.record(
        stage=6,
        rule_id="S6.01",
        decision="Traditional MSA quarantined from every cleaning decision.",
        rationale=(
            "No identity, coordinate, population or duplicate rule in Stages 1-5 "
            "reads the msa column; Stage 9 asserts it is absent from model features."
        ),
        rows_affected=int(present.sum()),
    )
    return out


def _normalize_label(value: str) -> str:
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return ""
    return text.upper()


def _label_state_codes(value: str) -> frozenset[str]:
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return frozenset()
    match = _STATE_CODES_RE.search(text)
    if match is None:
        return frozenset()
    return frozenset(match.group(1).split("-"))
