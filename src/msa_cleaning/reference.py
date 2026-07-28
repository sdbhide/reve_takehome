"""Static reference data used by the cleaning stages.

Everything here is a *declared* mapping rather than an inferred one, so each
entry can be reviewed independently of the code (Roadmap 2, 4.8 and 5.3).

Nothing in this module is derived from the ``msa`` column: the Traditional MSA
field is quarantined from every identity, geography and population decision
(Roadmap 4.6).  The US state-abbreviation table below is used *only* inside the
Stage 6 validation layer.
"""

from __future__ import annotations

# ---------------------------------------------------------------- countries
#: Country spelling variants -> canonical country name (Roadmap 2, "Country
#: standardization").  Keys and values are given in normalized (lowercase,
#: punctuation-free) form; :mod:`msa_cleaning.normalize` produces that form.
#: Only genuine identity equivalences belong here - territories with separate
#: settlement systems (e.g. Puerto Rico, Reunion) are deliberately *not*
#: collapsed into their sovereign state, because the model treats each as its
#: own national baseline.
COUNTRY_ALIASES: dict[str, str] = {
    # Renamed states -------------------------------------------------------
    "czech republic": "czechia",
    "macedonia": "north macedonia",
    "former yugoslav republic of macedonia": "north macedonia",
    "swaziland": "eswatini",
    "cape verde": "cabo verde",
    "burma": "myanmar",
    "east timor": "timor leste",
    "turkiye": "turkey",
    "holland": "netherlands",
    # Long / official forms ------------------------------------------------
    "republic of the congo": "congo",
    "congo brazzaville": "congo",
    "congo kinshasa": "democratic republic of the congo",
    "dr congo": "democratic republic of the congo",
    "drc": "democratic republic of the congo",
    "zaire": "democratic republic of the congo",
    "russian federation": "russia",
    "republic of korea": "south korea",
    "korea republic of": "south korea",
    "korea south": "south korea",
    "democratic peoples republic of korea": "north korea",
    "korea north": "north korea",
    "syrian arab republic": "syria",
    "lao peoples democratic republic": "laos",
    "viet nam": "vietnam",
    "brunei darussalam": "brunei",
    "cote d ivoire": "ivory coast",
    "cote divoire": "ivory coast",
    "vatican city": "vatican",
    "holy see": "vatican",
    "palestine": "palestinian territory",
    "state of palestine": "palestinian territory",
    "bolivia plurinational state of": "bolivia",
    "venezuela bolivarian republic of": "venezuela",
    "iran islamic republic of": "iran",
    "tanzania united republic of": "tanzania",
    "moldova republic of": "moldova",
    "micronesia federated states of": "micronesia",
    "guinea bissau": "guinea bissau",
    # Abbreviations --------------------------------------------------------
    "usa": "united states",
    "u s a": "united states",
    "u s": "united states",
    "us": "united states",
    "united states of america": "united states",
    "u s virgin islands": "us virgin islands",
    "uk": "united kingdom",
    "great britain": "united kingdom",
    "united kingdom of great britain and northern ireland": "united kingdom",
    "uae": "united arab emirates",
}

#: Countries whose settlements legitimately span very large distances, so the
#: Stage 4 country-centroid outlier screen is not informative for them.
WIDE_TERRITORY_COUNTRIES: frozenset[str] = frozenset(
    {
        "united states",
        "france",
        "netherlands",
        "united kingdom",
        "denmark",
        "norway",
        "russia",
        "china",
        "chile",
        "ecuador",
        "portugal",
        "spain",
        "australia",
        "new zealand",
        "canada",
    }
)

# ------------------------------------------------------------ name handling
#: Leading articles stripped when building the *matching* key only.  Display
#: names keep the article (Roadmap 2, "Important safeguards").
LEADING_ARTICLES: frozenset[str] = frozenset(
    {"the", "la", "le", "les", "el", "los", "las", "il", "lo", "de", "den", "het"}
)

#: Generic prefixes that denote a settlement type rather than an identity.
GENERIC_NAME_PREFIXES: tuple[str, ...] = (
    "city of ",
    "town of ",
    "borough of ",
    "municipality of ",
    "ciudad de ",
    "villa de ",
)

#: Word patterns that mark a record as an administrative unit rather than a
#: settlement (Roadmap 3, "Suspected_Administrative_Total").
ADMINISTRATIVE_NAME_PREFIXES: tuple[str, ...] = (
    "estado de ",
    "estado do ",
    "state of ",
    "province of ",
    "provincia de ",
    "provincie ",
    "region of ",
    "regione ",
    "departamento de ",
    "department of ",
    "prefecture of ",
    "governorate of ",
    "district of ",
    "county of ",
    "canton of ",
    "oblast of ",
    "provinsi ",
    "propinsi ",
    "comunidad ",
    "comunitat ",
    "wilayah ",
)

ADMINISTRATIVE_NAME_SUFFIXES: tuple[str, ...] = (
    " governorate",
    " prefecture",
    " oblast",
    " province",
    " region",
    " state",
    " district",
    " county",
    " metropolitan area",
    " urban agglomeration",
)

#: Curated parent/child settlement relationships whose populations are known to
#: overlap.  Keys are ``(country_match, parent_name)``; values are child names.
#: Names are compared against ``City_Match`` (normalized but not prefix-stripped)
#: so that "city of london" is recognised as a constituent district rather than
#: as London itself.  This registry is deliberately short: it covers only cases
#: large enough to distort a metropolitan core (Roadmap 5, "Required
#: manual-review priority").
PARENT_CHILD_SETTLEMENTS: dict[tuple[str, str], tuple[str, ...]] = {
    ("united states", "new york"): (
        "brooklyn",
        "queens",
        "manhattan",
        "bronx",
        "the bronx",
        "staten island",
    ),
    ("united kingdom", "london"): (
        "city of london",
        "westminster",
        "city of westminster",
        "camden",
        "islington",
        "southwark",
        "lambeth",
        "hackney",
        "tower hamlets",
    ),
    ("japan", "tokyo"): ("shinjuku", "shibuya", "chiyoda", "minato", "toshima"),
    ("china", "shanghai"): ("pudong",),
    ("australia", "sydney"): ("parramatta",),
}

# ------------------------------------------- Stage 6 validation layer only
#: US state / district names as they appear in the ``state`` column, mapped to
#: the postal abbreviations used inside Traditional MSA labels.  Used solely to
#: test whether a supplied MSA label is geographically plausible.
US_STATE_ABBREVIATIONS: dict[str, str] = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "district of columbia": "DC",
    "washington d c": "DC",
    "washington dc": "DC",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    "puerto rico": "PR",
}

#: Canonical country name for the Traditional MSA benchmark (US-specific field).
BENCHMARK_COUNTRY = "united states"

# --------------------------------------------------------- data dictionary
#: Meaning and intended use of every source column (Roadmap Stage 0).
SOURCE_DATA_DICTIONARY: tuple[dict[str, str], ...] = (
    {
        "source_column": "Unnamed: 0",
        "description": "Positional index inherited from the upstream extract.",
        "type": "integer",
        "modelling_use": "Metadata only - retained as Source_Index_Raw, never a feature.",
    },
    {
        "source_column": "city",
        "description": "Settlement name, supplied lowercased and ASCII folded.",
        "type": "string",
        "modelling_use": "Identity, duplicate matching and metro labelling.",
    },
    {
        "source_column": "state",
        "description": "Administrative region (state, province, county, region...).",
        "type": "string",
        "modelling_use": "Labelling, geographic grouping, duplicate evidence.",
    },
    {
        "source_column": "country",
        "description": "Country or territory name.",
        "type": "string",
        "modelling_use": "National baselines and country-relative statistics.",
    },
    {
        "source_column": "latitude",
        "description": "Decimal degrees, WGS84 assumed.",
        "type": "float",
        "modelling_use": "Haversine distance for local mass and gravity.",
    },
    {
        "source_column": "longitude",
        "description": "Decimal degrees, WGS84 assumed.",
        "type": "float",
        "modelling_use": "Haversine distance for local mass and gravity.",
    },
    {
        "source_column": "population",
        "description": "Reported settlement population; 0 is used for unknown.",
        "type": "integer",
        "modelling_use": "Mass variable for anchor detection and gravity.",
    },
    {
        "source_column": "msa",
        "description": "Traditional US MSA / non-metropolitan-area label.",
        "type": "string",
        "modelling_use": "VALIDATION ONLY - quarantined from all model features.",
    },
)
