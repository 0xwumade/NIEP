# src/ingestion/normalizers/actor.py
"""
Actor normalisation for the NCIP ingestion pipeline.

Problem:
  Raw data from ACLED, GTD, and news sources uses hundreds of different
  spellings, abbreviations, and faction names for the same armed groups.
  Boko Haram alone appears as "Boko Haram", "JAS", "JASDJ", "Jama'atu
  Ahlis Sunna", "Boko Haram (Shekau faction)", etc.  ISWAP split from
  Boko Haram in 2016 and is often still labelled "Boko Haram" in early
  post-split records.

Solution:
  1. A comprehensive alias table (config/actor_aliases.json) maps raw
     strings → canonical actor_code values from ncip.actors.
  2. A date-aware resolution layer applies the Boko Haram → ISWAP
     evolution timeline: records after 2016-08-02 attributed to generic
     "Boko Haram" are flagged for review rather than silently reclassified.
  3. Returns a list of canonical actor_codes (may be empty if no match).

Boko Haram evolution timeline (used for date-aware resolution):
  2009-07-26  Maiduguri uprising — Boko Haram (JAS) emerges
  2011-06-16  First suicide bombing (UN HQ Abuja)
  2013-05-14  JTF offensive — Boko Haram disperses into Sambisa
  2015-03-07  Boko Haram pledges allegiance to ISIS → becomes ISWAP
  2016-08-02  ISIS appoints Abu Musab al-Barnawi as ISWAP leader;
              Shekau retains JAS faction — formal split
  2021-06-01  Shekau killed; JAS largely absorbed into ISWAP

These dates inform the conflict_phase tagger (conflict_phase.py) and
are used here to flag ambiguous post-split "Boko Haram" attributions.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Optional

from src.ingestion.pipeline_logger import get_logger

log = get_logger("actor_normalizer")

# ---------------------------------------------------------------------------
# Canonical actor codes (must match ncip.actors.actor_code)
# ---------------------------------------------------------------------------
CANONICAL_ACTOR_CODES: set[str] = {
    "BOKO_HARAM_JAS",
    "ISWAP",
    "NIGERIAN_ARMY",
    "NIGERIAN_POLICE",
    "CJTF",
    "BANDITS_NW",
    "UNKNOWN_ACTOR",
}

# ---------------------------------------------------------------------------
# Boko Haram / ISWAP split date
# After this date, generic "Boko Haram" attributions are ambiguous.
# ---------------------------------------------------------------------------
_ISWAP_FORMAL_SPLIT = date(2016, 8, 2)
_SHEKAU_DEATH       = date(2021, 6, 1)   # JAS largely absorbed into ISWAP

# ---------------------------------------------------------------------------
# Built-in alias table (covers the most common variants)
# Extended by config/actor_aliases.json at runtime.
# ---------------------------------------------------------------------------
_BUILTIN_ALIASES: dict[str, str] = {
    # --- Boko Haram (JAS) ---
    "boko haram":                       "BOKO_HARAM_JAS",
    "boko-haram":                       "BOKO_HARAM_JAS",
    "bokoharam":                        "BOKO_HARAM_JAS",
    "jas":                              "BOKO_HARAM_JAS",
    "jasdj":                            "BOKO_HARAM_JAS",
    "jama'atu ahlis sunna":             "BOKO_HARAM_JAS",
    "jamatu ahlis sunna":               "BOKO_HARAM_JAS",
    "jama'atu ahlis sunna lidda'awati wal-jihad": "BOKO_HARAM_JAS",
    "people committed to the propagation of the prophet's teachings": "BOKO_HARAM_JAS",
    "shekau faction":                   "BOKO_HARAM_JAS",
    "boko haram (shekau)":              "BOKO_HARAM_JAS",
    "boko haram (jas)":                 "BOKO_HARAM_JAS",
    "boko haram - jas":                 "BOKO_HARAM_JAS",
    "boko haram faction":               "BOKO_HARAM_JAS",
    "boko haram militants":             "BOKO_HARAM_JAS",
    "boko haram insurgents":            "BOKO_HARAM_JAS",
    "boko haram terrorists":            "BOKO_HARAM_JAS",
    "boko haram gunmen":                "BOKO_HARAM_JAS",
    "boko haram fighters":              "BOKO_HARAM_JAS",
    "boko haram members":               "BOKO_HARAM_JAS",
    "boko haram sect":                  "BOKO_HARAM_JAS",
    "boko haram group":                 "BOKO_HARAM_JAS",

    # --- ISWAP ---
    "iswap":                            "ISWAP",
    "islamic state west africa":        "ISWAP",
    "islamic state west africa province": "ISWAP",
    "isis west africa":                 "ISWAP",
    "iswa":                             "ISWAP",
    "is west africa":                   "ISWAP",
    "islamic state - west africa":      "ISWAP",
    "islamic state (west africa)":      "ISWAP",
    "barnawi faction":                  "ISWAP",
    "boko haram (barnawi)":             "ISWAP",
    "boko haram - iswap":               "ISWAP",
    "boko haram (iswap)":               "ISWAP",
    "abu musab al-barnawi":             "ISWAP",

    # --- Nigerian Army ---
    "nigerian army":                    "NIGERIAN_ARMY",
    "nigeria army":                     "NIGERIAN_ARMY",
    "military (nigeria)":               "NIGERIAN_ARMY",
    "nigerian military":                "NIGERIAN_ARMY",
    "nigerian armed forces":            "NIGERIAN_ARMY",
    "nigerian troops":                  "NIGERIAN_ARMY",
    "nigerian soldiers":                "NIGERIAN_ARMY",
    "7 division nigerian army":         "NIGERIAN_ARMY",
    "operation lafiya dole":            "NIGERIAN_ARMY",
    "operation hadin kai":              "NIGERIAN_ARMY",
    "operation safe corridor":          "NIGERIAN_ARMY",
    "multinational joint task force":   "NIGERIAN_ARMY",
    "mnjtf":                            "NIGERIAN_ARMY",

    # --- Nigerian Police ---
    "nigeria police":                   "NIGERIAN_POLICE",
    "nigerian police":                  "NIGERIAN_POLICE",
    "nigeria police force":             "NIGERIAN_POLICE",
    "npf":                              "NIGERIAN_POLICE",
    "police (nigeria)":                 "NIGERIAN_POLICE",

    # --- CJTF ---
    "cjtf":                             "CJTF",
    "civilian joint task force":        "CJTF",
    "civilian jft":                     "CJTF",
    "civilian jtf":                     "CJTF",
    "vigilante (nigeria)":              "CJTF",
    "borno vigilante":                  "CJTF",
    "hunters":                          "CJTF",

    # --- North-West Bandits ---
    "bandits":                          "BANDITS_NW",
    "armed bandits":                    "BANDITS_NW",
    "northwest bandits":                "BANDITS_NW",
    "north-west bandits":               "BANDITS_NW",
    "zamfara bandits":                  "BANDITS_NW",
    "katsina bandits":                  "BANDITS_NW",
    "sokoto bandits":                   "BANDITS_NW",
    "yan bindiga":                      "BANDITS_NW",
    "yan ta'adda":                      "BANDITS_NW",
    "dogo gide":                        "BANDITS_NW",
    "turji":                            "BANDITS_NW",
    "bello turji":                      "BANDITS_NW",
    "kachalla":                         "BANDITS_NW",

    # --- Unknown ---
    "unknown":                          "UNKNOWN_ACTOR",
    "unidentified":                     "UNKNOWN_ACTOR",
    "unidentified gunmen":              "UNKNOWN_ACTOR",
    "unknown gunmen":                   "UNKNOWN_ACTOR",
    "suspected militants":              "UNKNOWN_ACTOR",
    "suspected insurgents":             "UNKNOWN_ACTOR",
    "armed men":                        "UNKNOWN_ACTOR",
    "gunmen":                           "UNKNOWN_ACTOR",
    "attackers":                        "UNKNOWN_ACTOR",
}

# ---------------------------------------------------------------------------
# Config-file alias extension (lazy-loaded)
# ---------------------------------------------------------------------------
_CONFIG_ALIASES: Optional[dict[str, str]] = None
_ALIAS_CONFIG_PATH = Path("config/actor_aliases.json")


def _load_config_aliases() -> dict[str, str]:
    global _CONFIG_ALIASES
    if _CONFIG_ALIASES is None:
        if _ALIAS_CONFIG_PATH.exists():
            with open(_ALIAS_CONFIG_PATH, encoding="utf-8") as f:
                _CONFIG_ALIASES = {k.lower(): v for k, v in json.load(f).items()}
        else:
            _CONFIG_ALIASES = {}
    return _CONFIG_ALIASES


def _get_all_aliases() -> dict[str, str]:
    """Merge built-in and config aliases. Config takes precedence."""
    merged = dict(_BUILTIN_ALIASES)
    merged.update(_load_config_aliases())
    return merged


# ---------------------------------------------------------------------------
# Keyword patterns for fuzzy matching when alias lookup fails
# ---------------------------------------------------------------------------
_KEYWORD_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\biswap\b",                   re.I), "ISWAP"),
    (re.compile(r"\bislamic\s+state\b",         re.I), "ISWAP"),
    (re.compile(r"\bbarnawi\b",                 re.I), "ISWAP"),
    (re.compile(r"\bboko\s*haram\b",            re.I), "BOKO_HARAM_JAS"),
    (re.compile(r"\bjas\b",                     re.I), "BOKO_HARAM_JAS"),
    (re.compile(r"\bnigerian\s+army\b",         re.I), "NIGERIAN_ARMY"),
    (re.compile(r"\bnigerian\s+military\b",     re.I), "NIGERIAN_ARMY"),
    (re.compile(r"\bnigerian\s+troops\b",       re.I), "NIGERIAN_ARMY"),
    (re.compile(r"\bcjtf\b",                    re.I), "CJTF"),
    (re.compile(r"\bvigilante\b",               re.I), "CJTF"),
    (re.compile(r"\bbandit",                    re.I), "BANDITS_NW"),
    (re.compile(r"\byan\s+bindiga\b",           re.I), "BANDITS_NW"),
    (re.compile(r"\bpolice\b",                  re.I), "NIGERIAN_POLICE"),
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def normalize_actor(
    raw_actor:      str,
    incident_date:  Optional[date] = None,
) -> Optional[str]:
    """
    Map a raw actor string to a canonical actor_code.

    Args:
        raw_actor:      Raw actor name from source data.
        incident_date:  Date of the incident (used for Boko Haram/ISWAP
                        split disambiguation).

    Returns:
        Canonical actor_code string, or None if no match found.

    Date-aware disambiguation:
        - Before 2016-08-02: "Boko Haram" → BOKO_HARAM_JAS (no split yet)
        - 2016-08-02 to 2021-06-01: generic "Boko Haram" is ambiguous;
          returns BOKO_HARAM_JAS but logs a warning for analyst review.
        - After 2021-06-01: generic "Boko Haram" → ISWAP (JAS absorbed)
          unless description clearly indicates Shekau/JAS remnants.
    """
    if not raw_actor or not isinstance(raw_actor, str):
        return None

    key = raw_actor.strip().lower()

    # 1. Already a canonical code
    if raw_actor.strip().upper() in CANONICAL_ACTOR_CODES:
        return raw_actor.strip().upper()

    # 2. Alias lookup
    aliases = _get_all_aliases()
    if key in aliases:
        code = aliases[key]
        return _apply_date_disambiguation(code, raw_actor, incident_date)

    # 3. Keyword scan
    for pattern, code in _KEYWORD_PATTERNS:
        if pattern.search(raw_actor):
            return _apply_date_disambiguation(code, raw_actor, incident_date)

    # 4. No match
    log.debug("Actor not recognised: '%s'", raw_actor)
    return None


def normalize_actor_list(
    raw_actors:     list[str],
    incident_date:  Optional[date] = None,
) -> list[str]:
    """
    Normalise a list of raw actor strings.
    Returns a deduplicated list of canonical actor_codes (no Nones).
    """
    seen: set[str] = set()
    result: list[str] = []
    for raw in raw_actors:
        code = normalize_actor(raw, incident_date)
        if code and code not in seen:
            seen.add(code)
            result.append(code)
    return result


# ---------------------------------------------------------------------------
# Date-aware disambiguation
# ---------------------------------------------------------------------------

def _apply_date_disambiguation(
    code:           str,
    raw_actor:      str,
    incident_date:  Optional[date],
) -> str:
    """
    Apply Boko Haram / ISWAP split logic based on incident date.

    Only modifies BOKO_HARAM_JAS codes for post-split dates.
    All other codes are returned unchanged.
    """
    if code != "BOKO_HARAM_JAS" or incident_date is None:
        return code

    # Before the formal split — unambiguously JAS
    if incident_date < _ISWAP_FORMAL_SPLIT:
        return "BOKO_HARAM_JAS"

    # After Shekau's death — JAS largely absorbed; generic attribution → ISWAP
    if incident_date >= _SHEKAU_DEATH:
        # Only reclassify if the raw string is truly generic (no JAS/Shekau hint)
        raw_lower = raw_actor.lower()
        if not any(hint in raw_lower for hint in ("shekau", "jas", "jasdj")):
            log.debug(
                "Post-Shekau generic 'Boko Haram' attribution reclassified to ISWAP "
                "(date=%s, raw='%s'). Review recommended.",
                incident_date, raw_actor,
            )
            return "ISWAP"
        return "BOKO_HARAM_JAS"

    # Ambiguous split period (2016-08-02 to 2021-06-01)
    raw_lower = raw_actor.lower()
    if any(hint in raw_lower for hint in ("barnawi", "iswap", "islamic state")):
        return "ISWAP"
    if any(hint in raw_lower for hint in ("shekau", "jas", "jasdj")):
        return "BOKO_HARAM_JAS"

    # Truly ambiguous — keep as JAS but log for analyst review
    log.warning(
        "Ambiguous Boko Haram attribution in split period "
        "(date=%s, raw='%s'). Defaulting to BOKO_HARAM_JAS. Manual review recommended.",
        incident_date, raw_actor,
    )
    return "BOKO_HARAM_JAS"
