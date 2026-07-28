"""String normalization helpers.

Roadmap Stage 2 requires three parallel representations of every geographic
string:

``raw``
    Exactly as supplied.
``display``
    Readable, diacritic-preserving, used in metro labels.
``match``
    Diacritic-insensitive, punctuation-insensitive, used for joins and
    duplicate detection.

Two further matching keys are derived from ``match`` and used *only* for
duplicate-candidate generation:

``core``
    ``match`` with leading articles and generic settlement prefixes removed,
    so that "the bronx" and "bronx" become comparable.
``compact``
    ``core`` with all separators removed, so that a broken transliteration
    such as "i stanbul" becomes comparable with "istanbul".
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .reference import (
    ADMINISTRATIVE_NAME_PREFIXES,
    ADMINISTRATIVE_NAME_SUFFIXES,
    COUNTRY_ALIASES,
    GENERIC_NAME_PREFIXES,
    LEADING_ARTICLES,
)

_WHITESPACE_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^0-9a-z]+")
_DECIMAL_RE = re.compile(r"^-?\d+\.(\d*?)0*$")

#: Words kept lowercase inside a display name unless they start it.
_DISPLAY_SMALL_WORDS = frozenset(
    {
        "a", "an", "and", "as", "at", "by", "da", "das", "de", "del", "della",
        "der", "des", "di", "do", "dos", "du", "e", "el", "en", "for", "in",
        "la", "las", "le", "les", "los", "nad", "of", "on", "or", "the", "und",
        "van", "von", "y", "zu",
    }
)

#: Words always upper-cased in a display name.
_DISPLAY_UPPER_WORDS = frozenset({"us", "usa", "uk", "uae", "dc", "ii", "iii", "iv"})


def is_blank(value: object, null_tokens: tuple[str, ...] = ()) -> bool:
    """True when ``value`` is missing, whitespace-only or a null placeholder."""
    if value is None:
        return True
    text = str(value).strip()
    if text == "" or text.lower() == "nan":
        return True
    return text.lower() in {token.lower() for token in null_tokens}


def match_key(value: object) -> str:
    """Diacritic- and punctuation-insensitive matching key."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("ß", "ss").replace("ł", "l").replace("ø", "o")
    text = text.casefold()
    text = _NON_ALNUM_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def core_key(value: object) -> str:
    """Matching key with leading articles and generic settlement prefixes removed."""
    text = match_key(value)
    if not text:
        return ""
    for prefix in GENERIC_NAME_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    parts = text.split(" ")
    while len(parts) > 1 and parts[0] in LEADING_ARTICLES:
        parts = parts[1:]
    return " ".join(parts).strip()


def compact_key(value: object) -> str:
    """Separator-free matching key used for candidate generation only."""
    return core_key(value).replace(" ", "")


def display_name(value: object) -> str:
    """Readable form of a geographic string, preserving diacritics."""
    if value is None:
        return ""
    text = _WHITESPACE_RE.sub(" ", unicodedata.normalize("NFC", str(value))).strip()
    if not text:
        return ""
    if text != text.lower():
        # The source already carries casing information; do not overwrite it.
        return text

    def cap_token(token: str, first: bool) -> str:
        if not token:
            return token
        bare = token.strip("'-.")
        if bare in _DISPLAY_UPPER_WORDS:
            return token.upper()
        if not first and bare in _DISPLAY_SMALL_WORDS:
            return token
        if token.startswith("mc") and len(token) > 2:
            return "Mc" + token[2].upper() + token[3:]
        if token.startswith("o'") and len(token) > 2:
            return "O'" + token[2].upper() + token[3:]
        return token[0].upper() + token[1:]

    out_words: list[str] = []
    for word_index, word in enumerate(text.split(" ")):
        pieces = re.split(r"([-/])", word)
        rebuilt = "".join(
            piece
            if piece in {"-", "/"}
            else cap_token(piece, first=(word_index == 0 and idx == 0))
            for idx, piece in enumerate(pieces)
        )
        out_words.append(rebuilt)
    return " ".join(out_words)


def canonical_country(value: object) -> str:
    """Canonical country matching key after alias resolution."""
    key = match_key(value)
    return COUNTRY_ALIASES.get(key, key)


def has_administrative_name_pattern(value: object) -> bool:
    """True when a name explicitly denotes an administrative unit."""
    key = match_key(value)
    if not key:
        return False
    padded = f"{key} "
    if any(padded.startswith(prefix) for prefix in ADMINISTRATIVE_NAME_PREFIXES):
        return True
    return any(key.endswith(suffix.strip()) and " " in key
               for suffix in ADMINISTRATIVE_NAME_SUFFIXES)


def name_similarity(left: str, right: str) -> float:
    """Similarity ratio between two matching keys (0.0 - 1.0)."""
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    return SequenceMatcher(None, left, right).ratio()


def decimal_places(value: object) -> int:
    """Number of significant decimal places in a coordinate."""
    if value is None:
        return 0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if number != number:  # NaN
        return 0
    match = _DECIMAL_RE.match(f"{number:.10f}".rstrip("0").rstrip("."))
    if match is None:
        return 0
    return len(match.group(1))
