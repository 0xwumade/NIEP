# src/ingestion/normalizers/conflict_phase.py
"""
Conflict phase tagger for the NCIP ingestion pipeline.

Tags each incident with the dominant conflict phase active on its date.
This enables time-series analysis that respects the structural shifts
in Nigeria's insecurity landscape from 2009 to present.

Phase definitions (based on academic and policy literature):

  EMERGENCE        2009-07-26 – 2011-12-31
    Boko Haram's armed insurgency begins with the Maiduguri uprising.
    Attacks concentrated in Borno, Yobe, Bauchi.  Relatively low
    frequency; mostly small-arms attacks on police and government targets.
    Data quality: sparse; many incidents unreported or poorly documented.

  ESCALATION       2012-01-01 – 2013-12-31
    Rapid expansion of attacks.  First major bombings (UN HQ 2011,
    Kano 2012).  Boko Haram begins targeting churches, schools, markets.
    Kidnappings increase.  JTF counter-offensive begins.
    Data quality: improving but still inconsistent.

  PEAK             2014-01-01 – 2015-05-31
    Boko Haram at maximum territorial control (~20,000 km²).
    Chibok abduction (April 2014).  Baga massacre (January 2015).
    Highest fatality counts of the conflict.
    Boko Haram pledges allegiance to ISIS (March 2015).

  FRAGMENTATION    2015-06-01 – 2016-08-01
    Multinational Joint Task Force offensive.  Boko Haram loses
    territory.  Internal tensions between Shekau and Barnawi factions.
    Attacks shift to suicide bombings and hit-and-run raids.

  ISWAP_DOMINANCE  2016-08-02 – 2021-05-31
    Formal ISWAP/JAS split.  ISWAP adopts hearts-and-minds strategy
    in Lake Chad Basin.  JAS (Shekau) continues brutal tactics in
    Sambisa.  Both factions active simultaneously.

  JAS_COLLAPSE     2021-06-01 – 2022-12-31
    Shekau killed (June 2021).  JAS largely absorbed into ISWAP.
    ISWAP expands operations.  Banditry surges in North-West.

  BANDITRY_SURGE   2020-01-01 – 2022-12-31
    North-West banditry escalates independently of North-East insurgency.
    Mass kidnappings of schoolchildren (Kankara 2020, Kagara 2021,
    Tegina 2021).  Zamfara, Katsina, Sokoto, Kaduna most affected.
    NOTE: overlaps with ISWAP_DOMINANCE and JAS_COLLAPSE — a record
    can be tagged BANDITRY_SURGE if its state is in the North-West.

  MULTI_FRONT      2023-01-01 – present
    Simultaneous insurgency (North-East), banditry (North-West),
    herder-farmer conflicts (North-Central), and kidnapping economy
    (nationwide).  No single dominant actor or geography.

Phase assignment rules:
  1. State-based override: North-West states during 2020–present
     → BANDITRY_SURGE (regardless of date-based phase).
  2. Date-based phase: primary assignment from the timeline above.
  3. MULTI_FRONT: default for 2023-01-01 onwards.

The phase is stored in NormalizedRecord.conflict_phase and written
to incidents.notes as a structured tag: "[phase:PHASE_CODE]".
It is NOT stored in a separate DB column in Phase 1 (schema extension
for a dedicated column is planned for Phase 2).
"""

from __future__ import annotations

from datetime import date
from typing import Optional


# ---------------------------------------------------------------------------
# Phase codes
# ---------------------------------------------------------------------------
VALID_PHASES: set[str] = {
    "EMERGENCE",
    "ESCALATION",
    "PEAK",
    "FRAGMENTATION",
    "ISWAP_DOMINANCE",
    "JAS_COLLAPSE",
    "BANDITRY_SURGE",
    "MULTI_FRONT",
}

# ---------------------------------------------------------------------------
# Date-based phase timeline (inclusive start, exclusive end)
# Ordered — first matching range wins.
# ---------------------------------------------------------------------------
_DATE_PHASES: list[tuple[date, date, str]] = [
    (date(2009, 7, 26), date(2012, 1,  1),  "EMERGENCE"),
    (date(2012, 1,  1), date(2014, 1,  1),  "ESCALATION"),
    (date(2014, 1,  1), date(2015, 6,  1),  "PEAK"),
    (date(2015, 6,  1), date(2016, 8,  2),  "FRAGMENTATION"),
    (date(2016, 8,  2), date(2021, 6,  1),  "ISWAP_DOMINANCE"),
    (date(2021, 6,  1), date(2023, 1,  1),  "JAS_COLLAPSE"),
    (date(2023, 1,  1), date(9999, 1,  1),  "MULTI_FRONT"),
]

# North-West states where BANDITRY_SURGE overrides the date-based phase
# (from 2020-01-01 onwards)
_BANDITRY_SURGE_STATES: set[str] = {
    "Zamfara", "Katsina", "Sokoto", "Kebbi", "Kaduna", "Kano", "Niger"
}
_BANDITRY_SURGE_START = date(2020, 1, 1)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def tag_conflict_phase(
    incident_date: date,
    state_name:    Optional[str] = None,
) -> str:
    """
    Return the conflict phase code for a given incident date and state.

    Args:
        incident_date: The date of the incident.
        state_name:    Canonical Nigerian state name (optional).
                       Used for North-West banditry override.

    Returns:
        A phase code string from VALID_PHASES.
        Returns "MULTI_FRONT" as the safe default for unclassified dates.
    """
    # --- North-West banditry override ---
    if (
        state_name in _BANDITRY_SURGE_STATES
        and incident_date >= _BANDITRY_SURGE_START
    ):
        return "BANDITRY_SURGE"

    # --- Date-based phase ---
    for phase_start, phase_end, phase_code in _DATE_PHASES:
        if phase_start <= incident_date < phase_end:
            return phase_code

    return "MULTI_FRONT"


def get_phase_description(phase_code: str) -> str:
    """Return a human-readable description of a phase code."""
    _DESCRIPTIONS = {
        "EMERGENCE":        "Boko Haram emergence (2009–2011): initial armed insurgency in North-East",
        "ESCALATION":       "Escalation phase (2012–2013): rapid expansion, first major bombings",
        "PEAK":             "Peak insurgency (2014–mid-2015): maximum territorial control, Chibok abduction",
        "FRAGMENTATION":    "Fragmentation (mid-2015–2016): MNJTF offensive, internal Boko Haram tensions",
        "ISWAP_DOMINANCE":  "ISWAP dominance (2016–2021): post-split dual-faction conflict",
        "JAS_COLLAPSE":     "JAS collapse (2021–2022): Shekau killed, ISWAP expansion",
        "BANDITRY_SURGE":   "Banditry surge (2020–present): North-West mass kidnappings and rural attacks",
        "MULTI_FRONT":      "Multi-front insecurity (2023–present): simultaneous threats across regions",
    }
    return _DESCRIPTIONS.get(phase_code, phase_code)
