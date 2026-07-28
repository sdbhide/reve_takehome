"""Stage 1 - validate schema and basic field integrity.

Produces typed raw columns, the Stage 1 quality flags, and global/country-level
completeness summaries.  No invalid value is coerced into a plausible one: bad
values become explicit unknowns and keep their raw form alongside.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts
from ..normalize import is_blank
from ..registry import DecisionLog

RAW_COLUMN_MAP = {
    "city": "City_Raw",
    "state": "State_Raw",
    "country": "Country_Raw",
    "latitude": "Latitude_Raw",
    "longitude": "Longitude_Raw",
    "population": "Population_Raw",
    "msa": "Traditional_MSA_Raw",
}


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    missing_columns = [c for c in config.expected_columns if c not in frame.columns]
    if missing_columns:
        raise ValueError(
            "Source file is missing required columns: " + ", ".join(missing_columns)
        )

    known = set(config.expected_columns) | {
        "Row_Number",
        "Source_Record_ID",
        "Source_Index_Raw",
        "Unnamed: 0",
    }
    unexpected = [c for c in frame.columns if c not in known]

    out = frame.copy()
    for source, target in RAW_COLUMN_MAP.items():
        out[target] = out[source].astype("string")

    # ---------------------------------------------------------------- strings
    for field, flag in (
        ("State_Raw", "Missing_State"),
        ("Country_Raw", "Missing_Country"),
    ):
        out[flag] = out[field].map(lambda v: is_blank(v, config.null_tokens))

    # Settlement names legitimately collide with placeholder words - "None" is a
    # comune in Piedmont - so only a genuinely empty city blocks a record.  A
    # placeholder-looking name is flagged for review and barred from naming a
    # metro instead of being discarded (Roadmap 4.2, flag before deleting).
    out["Missing_City"] = out["City_Raw"].map(lambda v: is_blank(v)).to_numpy()
    out["Placeholder_City_Name"] = (
        out["City_Raw"].map(lambda v: is_blank(v, config.null_tokens)).to_numpy()
        & ~out["Missing_City"].to_numpy()
    )

    # ------------------------------------------------------------ coordinates
    out["Latitude_Numeric"] = pd.to_numeric(out["Latitude_Raw"], errors="coerce")
    out["Longitude_Numeric"] = pd.to_numeric(out["Longitude_Raw"], errors="coerce")
    out["Missing_Latitude"] = out["Latitude_Numeric"].isna().to_numpy()
    out["Missing_Longitude"] = out["Longitude_Numeric"].isna().to_numpy()

    # ------------------------------------------------------------- population
    population_text = out["Population_Raw"]
    population_blank = population_text.map(lambda v: is_blank(v, config.null_tokens))
    population_numeric = pd.to_numeric(population_text, errors="coerce")

    out["Population_Numeric"] = population_numeric
    out["Missing_Population"] = population_blank.to_numpy()
    out["Invalid_Population_Type"] = (
        population_numeric.isna() & ~population_blank
    ).to_numpy()
    out["Negative_Population"] = (population_numeric.fillna(0) < 0).to_numpy()
    out["Unexpected_Schema_Field"] = np.full(len(out), bool(unexpected))

    # ------------------------------------------------------------------ audit
    schema_report = pd.DataFrame(
        [
            {
                "column": column,
                "present": column in frame.columns,
                "expected": column in config.expected_columns,
                "non_null_values": int(frame[column].map(
                    lambda v: not is_blank(v, config.null_tokens)
                ).sum())
                if column in frame.columns
                else 0,
                "distinct_values": int(frame[column].nunique())
                if column in frame.columns
                else 0,
                "resolved_type": _resolved_type(column),
            }
            for column in list(dict.fromkeys(list(config.expected_columns) + unexpected))
        ]
    )
    artifacts.report("schema_validation_report.csv", schema_report)

    completeness = _completeness(out)
    artifacts.report("field_completeness_global.csv", completeness["global"])
    artifacts.report("field_completeness_by_country.csv", completeness["by_country"])

    if unexpected:
        log.record(
            stage=1,
            rule_id="S1.09",
            decision=f"Unexpected columns retained as metadata: {', '.join(unexpected)}.",
            rationale="Unexpected fields never enter the model node table.",
            rows_affected=len(out),
        )
    log.record(
        stage=1,
        rule_id="S1.06",
        decision="Blank, placeholder and non-numeric populations recorded as unknown.",
        rationale=(
            "Roadmap 4.4 - unknown values stay unknown. Null tokens treated as "
            f"missing: {', '.join(t for t in config.null_tokens if t)}."
        ),
        rows_affected=int(out["Missing_Population"].sum()
                          + out["Invalid_Population_Type"].sum()),
    )
    blocking = int((out["Missing_City"] | out["Missing_Country"]).sum())
    log.record(
        stage=1,
        rule_id="S1.01",
        decision=f"{blocking} record(s) blocked for missing city or country.",
        rationale="A record without identity or country cannot become a model node.",
        rows_affected=blocking,
    )
    placeholder = int(out["Placeholder_City_Name"].sum())
    log.record(
        stage=1,
        rule_id="S1.10",
        decision=(
            f"{placeholder} record(s) carry a placeholder-looking city name and are "
            "retained but barred from naming a metro."
        ),
        rationale=(
            "Real settlements share names with null tokens - 'None' is a comune in "
            "Piedmont - so the name alone is not enough to discard a record with "
            "valid geography. The record is queued for manual review instead."
        ),
        rows_affected=placeholder,
    )
    return out


def _resolved_type(column: str) -> str:
    return {
        "city": "string",
        "state": "string",
        "country": "string",
        "latitude": "float64",
        "longitude": "float64",
        "population": "Int64 (unknown-preserving)",
        "msa": "string (validation only)",
    }.get(column, "string (unexpected)")


def _completeness(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    checks = {
        "city": ~frame["Missing_City"],
        "state": ~frame["Missing_State"],
        "country": ~frame["Missing_Country"],
        "latitude": ~frame["Missing_Latitude"],
        "longitude": ~frame["Missing_Longitude"],
        "population": ~(
            frame["Missing_Population"]
            | frame["Invalid_Population_Type"]
            | frame["Negative_Population"]
        ),
        "msa": frame["Traditional_MSA_Raw"].map(lambda v: not is_blank(v)),
    }
    global_rows = [
        {
            "field": field,
            "records": len(frame),
            "populated": int(np.asarray(mask).sum()),
            "populated_share": round(float(np.asarray(mask).mean()), 4),
        }
        for field, mask in checks.items()
    ]

    by_country = frame[["Country_Raw"]].copy()
    for field, mask in checks.items():
        by_country[field] = np.asarray(mask)
    grouped = by_country.groupby("Country_Raw", dropna=False).agg(["size", "sum"])
    flat = pd.DataFrame({"country": grouped.index})
    for field in checks:
        flat[f"{field}_populated"] = grouped[(field, "sum")].to_numpy()
    flat.insert(1, "records", grouped[(list(checks)[0], "size")].to_numpy())
    return {"global": pd.DataFrame(global_rows), "by_country": flat}
