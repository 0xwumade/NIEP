# src/ingestion/normalizers/category.py
"""
Incident category classification.

Maps raw event_type / sub_event_type strings from ACLED, GTD, and
news sources to the canonical category_code values in
ncip.incident_categories.

Design:
  - Rule-based keyword matching (no ML at this stage).
  - Priority order: exact code match → alias match → keyword match → None.
  - Returns (category_code, sub_type) tuple.
  - sub_type preserves the original source classification for audit.
  - Caller decides how to handle None (validator will reject the record).
"""

from __future__ import annotations

import re
from typing import Optional


# ---------------------------------------------------------------------------
# Canonical category codes (must match incident_categories.category_code)
# ---------------------------------------------------------------------------
VALID_CATEGORY_CODES: set[str] = {
    "BOKO_HARAM",
    "ISWAP",
    "KIDNAPPING",
    "SCHOOL_ABDUCTION",
    "BANDITRY",
    "HIGHWAY_ATTACK",
    "CIVILIAN_ATTACK",
    "ARMED_CLASH",
    "INFRASTRUCTURE",
}

# ---------------------------------------------------------------------------
# Alias map: raw string (lowercased) → category_code
# Covers ACLED event_type, GTD attack_type, and common news phrases.
# ---------------------------------------------------------------------------
_ALIASES: dict[str, str] = {
    # --- Boko Haram ---
    "boko haram":               "BOKO_HARAM",
    "jas":                      "BOKO_HARAM",
    "jamatu ahlis sunna":       "BOKO_HARAM",
    "jama'atu ahlis sunna":     "BOKO_HARAM",

    # --- ISWAP ---
    "iswap":                    "ISWAP",
    "islamic state west africa":"ISWAP",
    "isis west africa":         "ISWAP",
    "iswa":                     "ISWAP",

    # --- School abduction (must come before generic kidnapping) ---
    "school abduction":         "SCHOOL_ABDUCTION",
    "mass abduction":           "SCHOOL_ABDUCTION",
    "students abducted":        "SCHOOL_ABDUCTION",
    "schoolgirls abducted":     "SCHOOL_ABDUCTION",
    "chibok":                   "SCHOOL_ABDUCTION",
    "leah sharibu":             "SCHOOL_ABDUCTION",

    # --- Kidnapping ---
    "kidnapping":               "KIDNAPPING",
    "abduction":                "KIDNAPPING",
    "hostage":                  "KIDNAPPING",
    "ransom":                   "KIDNAPPING",
    "kidnap":                   "KIDNAPPING",

    # --- Banditry ---
    "banditry":                 "BANDITRY",
    "bandits":                  "BANDITRY",
    "cattle rustling":          "BANDITRY",
    "armed robbery":            "BANDITRY",
    "rural bandit":             "BANDITRY",
    "zamfara bandit":           "BANDITRY",

    # --- Highway attack ---
    "highway attack":           "HIGHWAY_ATTACK",
    "road ambush":              "HIGHWAY_ATTACK",
    "convoy attack":            "HIGHWAY_ATTACK",
    "roadside attack":          "HIGHWAY_ATTACK",
    "highway robbery":          "HIGHWAY_ATTACK",
    "road block":               "HIGHWAY_ATTACK",

    # --- Civilian attack ---
    "civilian attack":          "CIVILIAN_ATTACK",
    "attack on civilians":      "CIVILIAN_ATTACK",
    "village attack":           "CIVILIAN_ATTACK",
    "community attack":         "CIVILIAN_ATTACK",
    "massacre":                 "CIVILIAN_ATTACK",

    # --- Armed clash ---
    "armed clash":              "ARMED_CLASH",
    "battle":                   "ARMED_CLASH",
    "military operation":       "ARMED_CLASH",
    "counter-insurgency":       "ARMED_CLASH",
    "gun battle":               "ARMED_CLASH",
    "firefight":                "ARMED_CLASH",
    "clash":                    "ARMED_CLASH",

    # --- Infrastructure ---
    "infrastructure attack":    "INFRASTRUCTURE",
    "pipeline attack":          "INFRASTRUCTURE",
    "pipeline vandalism":       "INFRASTRUCTURE",
    "power line attack":        "INFRASTRUCTURE",
    "bridge attack":            "INFRASTRUCTURE",
    "school attack":            "INFRASTRUCTURE",
    "hospital attack":          "INFRASTRUCTURE",
    "oil facility":             "INFRASTRUCTURE",
}

# ---------------------------------------------------------------------------
# Keyword rules (ordered — first match wins)
# Each entry: (regex_pattern, category_code)
# Applied when alias lookup fails.
# ---------------------------------------------------------------------------
_KEYWORD_RULES: list[tuple[re.Pattern, str]] = [
    # Terrorism / insurgency
    (re.compile(r"\bboko\s*haram\b",        re.I), "BOKO_HARAM"),
    (re.compile(r"\biswap\b",               re.I), "ISWAP"),
    (re.compile(r"\bislamic\s+state\b",     re.I), "ISWAP"),

    # School abduction (before generic kidnap)
    (re.compile(r"\bschool\b.{0,30}\babduct", re.I), "SCHOOL_ABDUCTION"),
    (re.compile(r"\bstudent\b.{0,30}\babduct", re.I), "SCHOOL_ABDUCTION"),
    (re.compile(r"\bchibok\b",              re.I), "SCHOOL_ABDUCTION"),

    # Kidnapping
    (re.compile(r"\bkidnap",               re.I), "KIDNAPPING"),
    (re.compile(r"\babduct",               re.I), "KIDNAPPING"),
    (re.compile(r"\bhostage\b",            re.I), "KIDNAPPING"),

    # Banditry
    (re.compile(r"\bbandit",               re.I), "BANDITRY"),
    (re.compile(r"\bcattle\s+rustl",       re.I), "BANDITRY"),

    # Highway
    (re.compile(r"\bhighway\b",            re.I), "HIGHWAY_ATTACK"),
    (re.compile(r"\broad\s+ambush\b",      re.I), "HIGHWAY_ATTACK"),
    (re.compile(r"\bconvoy\b",             re.I), "HIGHWAY_ATTACK"),

    # Infrastructure
    (re.compile(r"\bpipeline\b",           re.I), "INFRASTRUCTURE"),
    (re.compile(r"\bpower\s+(line|grid)\b",re.I), "INFRASTRUCTURE"),
    (re.compile(r"\bbridge\b.{0,20}\battack", re.I), "INFRASTRUCTURE"),

    # Civilian attack
    (re.compile(r"\bvillage\b.{0,20}\battack", re.I), "CIVILIAN_ATTACK"),
    (re.compile(r"\bmassacre\b",           re.I), "CIVILIAN_ATTACK"),

    # Armed clash (broad — keep last)
    (re.compile(r"\bclash\b",              re.I), "ARMED_CLASH"),
    (re.compile(r"\bbattle\b",             re.I), "ARMED_CLASH"),
    (re.compile(r"\bgunfight\b",           re.I), "ARMED_CLASH"),
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_category(
    raw_category: Optional[str],
    description:  Optional[str] = None,
) -> tuple[Optional[str], Optional[str]]:
    """
    Map a raw category string (and optionally a description) to a
    canonical category_code.

    Returns:
        (category_code, sub_type)
        category_code is None if classification fails.
        sub_type is the original raw_category string (for audit).

    Priority:
        1. Exact match against VALID_CATEGORY_CODES (already canonical)
        2. Alias lookup on raw_category
        3. Keyword scan on raw_category
        4. Keyword scan on description (fallback)
    """
    sub_type = raw_category.strip() if raw_category else None

    # 1. Already a valid code
    if raw_category and raw_category.strip().upper() in VALID_CATEGORY_CODES:
        return raw_category.strip().upper(), sub_type

    # 2. Alias lookup
    if raw_category:
        key = raw_category.strip().lower()
        if key in _ALIASES:
            return _ALIASES[key], sub_type

    # 3. Keyword scan on raw_category
    if raw_category:
        code = _keyword_scan(raw_category)
        if code:
            return code, sub_type

    # 4. Keyword scan on description
    if description:
        code = _keyword_scan(description)
        if code:
            return code, sub_type

    return None, sub_type


def _keyword_scan(text: str) -> Optional[str]:
    """Apply ordered keyword rules to text. Returns first matching code."""
    for pattern, code in _KEYWORD_RULES:
        if pattern.search(text):
            return code
    return None


def is_valid_category_code(code: str) -> bool:
    """Return True if code is a recognised category_code."""
    return code in VALID_CATEGORY_CODES
