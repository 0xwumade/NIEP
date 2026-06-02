# src/ingestion/normalizers/state_lga.py
"""
State and LGA name normalisation for Nigeria.

Raw data from ACLED, GTD, and news sources uses inconsistent spellings,
abbreviations, and casing for Nigerian states and LGAs.  This module
provides a canonical lookup that maps raw strings to the official names
used in the ncip.boundaries table.

Design:
  - All lookups are case-insensitive and strip punctuation.
  - Aliases are maintained in the STATE_ALIASES and LGA_ALIASES dicts.
  - Returns None when no match is found (caller decides how to handle).
  - No external API calls — fully offline.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Internal helper — defined FIRST so module-level code below can use it
# ---------------------------------------------------------------------------

def _normalise_key(raw: str) -> str:
    """Lowercase, strip accents, collapse whitespace, remove punctuation."""
    nfd = unicodedata.normalize("NFD", raw)
    ascii_str = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    cleaned = re.sub(r"[^a-z0-9 ]", " ", ascii_str.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


# ---------------------------------------------------------------------------
# Canonical state names (36 states + FCT)
# ---------------------------------------------------------------------------
CANONICAL_STATES: list[str] = [
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa",
    "Benue", "Borno", "Cross River", "Delta", "Ebonyi", "Edo",
    "Ekiti", "Enugu", "FCT", "Gombe", "Imo", "Jigawa",
    "Kaduna", "Kano", "Katsina", "Kebbi", "Kogi", "Kwara",
    "Lagos", "Nasarawa", "Niger", "Ogun", "Ondo", "Osun",
    "Oyo", "Plateau", "Rivers", "Sokoto", "Taraba", "Yobe", "Zamfara",
]

# Geopolitical zone mapping
_STATE_TO_ZONE: dict[str, str] = {
    "Borno": "NORTH_EAST", "Yobe": "NORTH_EAST", "Adamawa": "NORTH_EAST",
    "Gombe": "NORTH_EAST", "Bauchi": "NORTH_EAST", "Taraba": "NORTH_EAST",
    "Sokoto": "NORTH_WEST", "Zamfara": "NORTH_WEST", "Katsina": "NORTH_WEST",
    "Kano": "NORTH_WEST", "Jigawa": "NORTH_WEST", "Kaduna": "NORTH_WEST",
    "Kebbi": "NORTH_WEST",
    "Niger": "NORTH_CENTRAL", "Kwara": "NORTH_CENTRAL", "Kogi": "NORTH_CENTRAL",
    "Benue": "NORTH_CENTRAL", "Plateau": "NORTH_CENTRAL", "Nasarawa": "NORTH_CENTRAL",
    "FCT": "NORTH_CENTRAL",
    "Enugu": "SOUTH_EAST", "Anambra": "SOUTH_EAST", "Imo": "SOUTH_EAST",
    "Abia": "SOUTH_EAST", "Ebonyi": "SOUTH_EAST",
    "Rivers": "SOUTH_SOUTH", "Bayelsa": "SOUTH_SOUTH", "Delta": "SOUTH_SOUTH",
    "Edo": "SOUTH_SOUTH", "Cross River": "SOUTH_SOUTH", "Akwa Ibom": "SOUTH_SOUTH",
    "Lagos": "SOUTH_WEST", "Ogun": "SOUTH_WEST", "Oyo": "SOUTH_WEST",
    "Osun": "SOUTH_WEST", "Ondo": "SOUTH_WEST", "Ekiti": "SOUTH_WEST",
}

# Alias → canonical state name
STATE_ALIASES: dict[str, str] = {
    "abuja":                     "FCT",
    "federal capital territory": "FCT",
    "fct":                       "FCT",
    "akwa-ibom":                 "Akwa Ibom",
    "akwaibom":                  "Akwa Ibom",
    "cross-river":               "Cross River",
    "crossriver":                "Cross River",
    "rivers state":              "Rivers",
    "borno state":               "Borno",
    "kaduna state":              "Kaduna",
    "kano state":                "Kano",
    "zamfara state":             "Zamfara",
    "niger state":               "Niger",
    "nassarawa":                 "Nasarawa",
    "nassarawa state":           "Nasarawa",
    "nasarawa state":            "Nasarawa",
    "plateau state":             "Plateau",
    "lagos state":               "Lagos",
}

# Build fast lookup: normalised_key → canonical name
# _normalise_key is defined above so this is safe
_STATE_LOOKUP: dict[str, str] = {}
for _s in CANONICAL_STATES:
    _STATE_LOOKUP[_normalise_key(_s)] = _s
for _alias, _canonical in STATE_ALIASES.items():
    _STATE_LOOKUP[_normalise_key(_alias)] = _canonical


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def normalize_state_name(raw: str) -> Optional[str]:
    """
    Map a raw state string to the canonical Nigerian state name.
    Returns None if no match is found.
    """
    if not raw or not isinstance(raw, str):
        return None
    return _STATE_LOOKUP.get(_normalise_key(raw))


def normalize_lga_name(raw_lga: str, state_name: str) -> Optional[str]:
    """
    Map a raw LGA string to a normalised form within a given state.
    Falls back to title-cased raw value if config is absent.
    """
    if not raw_lga or not isinstance(raw_lga, str):
        return None

    cleaned    = _normalise_key(raw_lga)
    state_lgas = _get_state_lgas(state_name)

    if state_lgas is None:
        return raw_lga.strip().title()

    # Exact match
    for canonical_lga in state_lgas:
        if _normalise_key(canonical_lga) == cleaned:
            return canonical_lga

    # Partial match
    for canonical_lga in state_lgas:
        if cleaned in _normalise_key(canonical_lga):
            return canonical_lga

    return raw_lga.strip().title()


def get_geopolitical_zone(state_name: str) -> Optional[str]:
    """Return the geopolitical zone code for a canonical state name."""
    return _STATE_TO_ZONE.get(state_name)


# ---------------------------------------------------------------------------
# LGA reference data (lazy-loaded from config/lga_reference.json)
# ---------------------------------------------------------------------------

_LGA_REFERENCE: Optional[dict[str, list[str]]] = None
_LGA_REF_PATH  = Path("config/lga_reference.json")


def _get_state_lgas(state_name: str) -> Optional[list[str]]:
    """Return canonical LGA names for a state, or None if config unavailable."""
    global _LGA_REFERENCE
    if _LGA_REFERENCE is None:
        if _LGA_REF_PATH.exists():
            with open(_LGA_REF_PATH, encoding="utf-8") as f:
                _LGA_REFERENCE = json.load(f)
        else:
            return None
    return _LGA_REFERENCE.get(state_name)
