# src/analytics/queries.py
"""
SQL aggregation queries for the NCIP analytics engine.

All queries target the ncip schema via the v_incidents_full view
(read-only, excludes duplicates, joins categories and sources).

Design rules:
  - Every query is a plain string constant or a builder function.
  - All user-supplied parameters are passed as bound parameters (:name)
    — never interpolated into the SQL string.
  - Queries use the denormalised state_name / lga_name / geopolitical_zone
    columns on incidents for aggregation (avoids joins, uses indexes).
  - Phase extraction uses SUBSTRING on the notes column where the
    ingestion pipeline writes "[phase:PHASE_CODE]" tags.
    A dedicated column will be added in Phase 2.

Each query returns a flat result set that maps directly to a Pandas
DataFrame column layout documented in the docstring.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 1. ATTACKS PER YEAR  (2009–2026)
# Returns: year | incidents | fatalities | injured | abducted_count
# ---------------------------------------------------------------------------
Q_ATTACKS_PER_YEAR = """
SELECT
    EXTRACT(YEAR FROM incident_date)::INT          AS year,
    COUNT(*)                                        AS incidents,
    SUM(fatalities)                                 AS fatalities,
    SUM(injured)                                    AS injured,
    SUM(abducted_count)                             AS abducted_count
FROM ncip.v_incidents_full
WHERE incident_date BETWEEN :date_from AND :date_to
  AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
  AND (:states IS NULL        OR state_name     = ANY(:states))
GROUP BY year
ORDER BY year;
"""

# ---------------------------------------------------------------------------
# 2. ATTACKS PER MONTH  (time-series, any frequency handled in Python)
# Returns: year | month | incidents | fatalities | injured | abducted_count
#          | category_code | category_group
# ---------------------------------------------------------------------------
Q_ATTACKS_PER_MONTH = """
SELECT
    EXTRACT(YEAR  FROM incident_date)::INT          AS year,
    EXTRACT(MONTH FROM incident_date)::INT          AS month,
    category_code,
    category_group,
    COUNT(*)                                        AS incidents,
    SUM(fatalities)                                 AS fatalities,
    SUM(injured)                                    AS injured,
    SUM(abducted_count)                             AS abducted_count
FROM ncip.v_incidents_full
WHERE incident_date BETWEEN :date_from AND :date_to
  AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
  AND (:states IS NULL        OR state_name     = ANY(:states))
GROUP BY year, month, category_code, category_group
ORDER BY year, month, category_code;
"""

# ---------------------------------------------------------------------------
# 3. PHASE-BASED COMPARISON
# Extracts conflict_phase from the notes "[phase:PHASE_CODE]" tag.
# Returns: conflict_phase | incidents | fatalities | injured | abducted_count
#          | unique_states | unique_lgas | avg_source_reliability
# ---------------------------------------------------------------------------
Q_PHASE_COMPARISON = """
SELECT
    COALESCE(
        SUBSTRING(notes FROM '\[phase:([A-Z_]+)\]'),
        'UNKNOWN'
    )                                               AS conflict_phase,
    COUNT(*)                                        AS incidents,
    SUM(fatalities)                                 AS fatalities,
    SUM(injured)                                    AS injured,
    SUM(abducted_count)                             AS abducted_count,
    COUNT(DISTINCT state_name)                      AS unique_states,
    COUNT(DISTINCT lga_name)                        AS unique_lgas,
    ROUND(AVG(source_reliability)::NUMERIC, 2)      AS avg_source_reliability
FROM ncip.v_incidents_full
WHERE incident_date BETWEEN :date_from AND :date_to
  AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
GROUP BY conflict_phase
ORDER BY
    CASE conflict_phase
        WHEN 'EMERGENCE'       THEN 1
        WHEN 'ESCALATION'      THEN 2
        WHEN 'PEAK'            THEN 3
        WHEN 'FRAGMENTATION'   THEN 4
        WHEN 'ISWAP_DOMINANCE' THEN 5
        WHEN 'JAS_COLLAPSE'    THEN 6
        WHEN 'BANDITRY_SURGE'  THEN 7
        WHEN 'MULTI_FRONT'     THEN 8
        ELSE 9
    END;
"""

# ---------------------------------------------------------------------------
# 4. KIDNAPPING TRENDS
# Returns: year | month | incidents | abducted_count | abducted_released
#          | abducted_escaped | abducted_killed | state_name
# ---------------------------------------------------------------------------
Q_KIDNAPPING_TRENDS = """
SELECT
    EXTRACT(YEAR  FROM incident_date)::INT          AS year,
    EXTRACT(MONTH FROM incident_date)::INT          AS month,
    state_name,
    geopolitical_zone,
    COUNT(*)                                        AS incidents,
    SUM(abducted_count)                             AS abducted_count,
    SUM(abducted_released)                          AS abducted_released,
    SUM(abducted_escaped)                           AS abducted_escaped,
    SUM(abducted_killed)                            AS abducted_killed,
    SUM(fatalities)                                 AS fatalities
FROM ncip.v_incidents_full
WHERE category_code IN ('KIDNAPPING', 'SCHOOL_ABDUCTION')
  AND incident_date BETWEEN :date_from AND :date_to
  AND (:states IS NULL OR state_name = ANY(:states))
GROUP BY year, month, state_name, geopolitical_zone
ORDER BY year, month, abducted_count DESC;
"""

# ---------------------------------------------------------------------------
# 5. TERRORISM VS BANDITRY EVOLUTION
# Groups categories into TERRORISM and BANDITRY macro-groups per year.
# Returns: year | macro_group | incidents | fatalities | abducted_count
# ---------------------------------------------------------------------------
Q_TERRORISM_VS_BANDITRY = """
SELECT
    EXTRACT(YEAR FROM incident_date)::INT           AS year,
    CASE
        WHEN category_group IN ('TERRORISM')        THEN 'TERRORISM'
        WHEN category_group IN ('BANDITRY')         THEN 'BANDITRY'
        WHEN category_group IN ('KIDNAPPING')       THEN 'KIDNAPPING'
        WHEN category_group IN ('ARMED_CLASH')      THEN 'ARMED_CLASH'
        WHEN category_group IN ('INFRASTRUCTURE')   THEN 'INFRASTRUCTURE'
        ELSE 'OTHER'
    END                                             AS macro_group,
    COUNT(*)                                        AS incidents,
    SUM(fatalities)                                 AS fatalities,
    SUM(abducted_count)                             AS abducted_count,
    ROUND(AVG(source_reliability)::NUMERIC, 2)      AS avg_reliability
FROM ncip.v_incidents_full
WHERE incident_date BETWEEN :date_from AND :date_to
  AND (:states IS NULL OR state_name = ANY(:states))
GROUP BY year, macro_group
ORDER BY year, macro_group;
"""

# ---------------------------------------------------------------------------
# 6. ACTOR ACTIVITY TIMELINES
# Returns: year | month | actor_code | actor_name | actor_type
#          | incidents | fatalities | abducted_count
# ---------------------------------------------------------------------------
Q_ACTOR_TIMELINES = """
SELECT
    EXTRACT(YEAR  FROM i.incident_date)::INT        AS year,
    EXTRACT(MONTH FROM i.incident_date)::INT        AS month,
    a.actor_code,
    a.actor_name,
    a.actor_type,
    COUNT(DISTINCT i.incident_id)                   AS incidents,
    SUM(i.fatalities)                               AS fatalities,
    SUM(i.abducted_count)                           AS abducted_count
FROM ncip.incidents i
JOIN ncip.incident_actors ia
    ON ia.incident_id   = i.incident_id
   AND ia.incident_date = i.incident_date
   AND ia.actor_role    = 'PERPETRATOR'
JOIN ncip.actors a
    ON a.actor_id = ia.actor_id
WHERE i.is_duplicate = FALSE
  AND i.incident_date BETWEEN :date_from AND :date_to
  AND (:actor_codes IS NULL OR a.actor_code = ANY(:actor_codes))
  AND (:states IS NULL      OR i.state_name = ANY(:states))
GROUP BY year, month, a.actor_code, a.actor_name, a.actor_type
ORDER BY year, month, incidents DESC;
"""

# ---------------------------------------------------------------------------
# 7. REGIONAL SPREAD — by state
# Returns: state_name | geopolitical_zone | incidents | fatalities
#          | abducted_count | unique_lgas | first_incident | last_incident
#          | incidents_per_year
# ---------------------------------------------------------------------------
Q_REGIONAL_SPREAD_STATE = """
SELECT
    state_name,
    geopolitical_zone,
    COUNT(*)                                        AS incidents,
    SUM(fatalities)                                 AS fatalities,
    SUM(injured)                                    AS injured,
    SUM(abducted_count)                             AS abducted_count,
    COUNT(DISTINCT lga_name)                        AS unique_lgas,
    MIN(incident_date)                              AS first_incident,
    MAX(incident_date)                              AS last_incident,
    ROUND(
        COUNT(*)::NUMERIC /
        NULLIF(
            EXTRACT(YEAR FROM MAX(incident_date)) -
            EXTRACT(YEAR FROM MIN(incident_date)) + 1,
            0
        ), 1
    )                                               AS incidents_per_year
FROM ncip.v_incidents_full
WHERE incident_date BETWEEN :date_from AND :date_to
  AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
GROUP BY state_name, geopolitical_zone
ORDER BY incidents DESC;
"""

# ---------------------------------------------------------------------------
# 8. REGIONAL SPREAD — by LGA (top N)
# Returns: lga_name | state_name | geopolitical_zone | incidents | fatalities
#          | abducted_count | area_km2 | incidents_per_1000km2
# ---------------------------------------------------------------------------
Q_REGIONAL_SPREAD_LGA = """
SELECT
    i.lga_name,
    i.state_name,
    i.geopolitical_zone,
    COUNT(*)                                        AS incidents,
    SUM(i.fatalities)                               AS fatalities,
    SUM(i.abducted_count)                           AS abducted_count,
    b.area_km2,
    ROUND(
        COUNT(*)::NUMERIC / NULLIF(b.area_km2, 0) * 1000, 4
    )                                               AS incidents_per_1000km2
FROM ncip.v_incidents_full i
LEFT JOIN ncip.boundaries b
    ON b.boundary_name = i.lga_name
   AND b.admin_level   = 2
WHERE i.incident_date BETWEEN :date_from AND :date_to
  AND (:category_codes IS NULL OR i.category_code = ANY(:category_codes))
  AND (:states IS NULL         OR i.state_name    = ANY(:states))
GROUP BY i.lga_name, i.state_name, i.geopolitical_zone, b.area_km2
ORDER BY incidents DESC
LIMIT :top_n;
"""

# ---------------------------------------------------------------------------
# 9. FATALITY AND ABDUCTION TRENDS
# Returns: year | month | category_code | category_group
#          | fatalities | injured | abducted_count | case_fatality_rate
# ---------------------------------------------------------------------------
Q_CASUALTY_TRENDS = """
SELECT
    EXTRACT(YEAR  FROM incident_date)::INT          AS year,
    EXTRACT(MONTH FROM incident_date)::INT          AS month,
    category_code,
    category_group,
    SUM(fatalities)                                 AS fatalities,
    SUM(injured)                                    AS injured,
    SUM(abducted_count)                             AS abducted_count,
    ROUND(
        SUM(fatalities)::NUMERIC /
        NULLIF(SUM(fatalities) + SUM(injured), 0) * 100,
        2
    )                                               AS case_fatality_rate
FROM ncip.v_incidents_full
WHERE incident_date BETWEEN :date_from AND :date_to
  AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
  AND (:states IS NULL         OR state_name    = ANY(:states))
GROUP BY year, month, category_code, category_group
ORDER BY year, month, fatalities DESC;
"""

# ---------------------------------------------------------------------------
# 10. HOTSPOT RANKING — top N LGAs by risk score components
# Returns: lga_name | state_name | incidents | fatalities | abducted_count
#          | recency_score | raw_risk_score
# ---------------------------------------------------------------------------
Q_HOTSPOT_RANKING = """
WITH base AS (
    SELECT
        lga_name,
        state_name,
        geopolitical_zone,
        COUNT(*)                                    AS incidents,
        SUM(fatalities)                             AS fatalities,
        SUM(abducted_count)                         AS abducted_count,
        MAX(incident_date)                          AS last_incident_date,
        -- Recency: days since last incident (lower = more recent = higher risk)
        CURRENT_DATE - MAX(incident_date)           AS days_since_last
    FROM ncip.v_incidents_full
    WHERE incident_date BETWEEN :date_from AND :date_to
      AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
    GROUP BY lga_name, state_name, geopolitical_zone
),
scored AS (
    SELECT
        *,
        -- Exponential decay recency score: e^(-days/half_life)
        -- half_life = 180 days (configurable in Python layer)
        ROUND(
            EXP(-days_since_last::NUMERIC / :half_life_days) * 100,
            2
        )                                           AS recency_score,
        -- Raw risk = incidents * severity_proxy (fatalities + abducted weighted)
        ROUND(
            (incidents * 1.0 +
             fatalities * :fatality_weight +
             abducted_count * :abduction_weight)::NUMERIC,
            2
        )                                           AS raw_risk_score
    FROM base
)
SELECT *
FROM scored
ORDER BY raw_risk_score DESC
LIMIT :top_n;
"""

# ---------------------------------------------------------------------------
# 11. CATEGORY BREAKDOWN BY YEAR
# Returns: year | category_code | category_name | category_group
#          | incidents | fatalities | abducted_count | pct_of_year_total
# ---------------------------------------------------------------------------
Q_CATEGORY_BREAKDOWN_YEAR = """
WITH yearly_totals AS (
    SELECT
        EXTRACT(YEAR FROM incident_date)::INT       AS year,
        COUNT(*)                                    AS year_total
    FROM ncip.v_incidents_full
    WHERE incident_date BETWEEN :date_from AND :date_to
    GROUP BY year
)
SELECT
    EXTRACT(YEAR FROM v.incident_date)::INT         AS year,
    v.category_code,
    v.category_name,
    v.category_group,
    COUNT(*)                                        AS incidents,
    SUM(v.fatalities)                               AS fatalities,
    SUM(v.abducted_count)                           AS abducted_count,
    ROUND(
        COUNT(*)::NUMERIC / NULLIF(yt.year_total, 0) * 100,
        2
    )                                               AS pct_of_year_total
FROM ncip.v_incidents_full v
JOIN yearly_totals yt
    ON yt.year = EXTRACT(YEAR FROM v.incident_date)::INT
WHERE v.incident_date BETWEEN :date_from AND :date_to
GROUP BY year, v.category_code, v.category_name, v.category_group, yt.year_total
ORDER BY year, incidents DESC;
"""

# ---------------------------------------------------------------------------
# 12. SCHOOL ABDUCTION DEEP DIVE
# Returns: year | month | state_name | incidents | abducted_count
#          | abducted_released | abducted_escaped | abducted_killed
#          | still_missing (computed)
# ---------------------------------------------------------------------------
Q_SCHOOL_ABDUCTION_DETAIL = """
SELECT
    EXTRACT(YEAR  FROM incident_date)::INT          AS year,
    EXTRACT(MONTH FROM incident_date)::INT          AS month,
    state_name,
    COUNT(*)                                        AS incidents,
    SUM(abducted_count)                             AS abducted_count,
    SUM(abducted_released)                          AS abducted_released,
    SUM(abducted_escaped)                           AS abducted_escaped,
    SUM(abducted_killed)                            AS abducted_killed,
    SUM(abducted_count)
        - SUM(abducted_released)
        - SUM(abducted_escaped)
        - SUM(abducted_killed)                      AS still_missing
FROM ncip.v_incidents_full
WHERE category_code = 'SCHOOL_ABDUCTION'
  AND incident_date BETWEEN :date_from AND :date_to
GROUP BY year, month, state_name
ORDER BY year, month, abducted_count DESC;
"""

# ---------------------------------------------------------------------------
# 13. GEOPOLITICAL ZONE COMPARISON
# Returns: geopolitical_zone | year | incidents | fatalities | abducted_count
#          | dominant_category
# ---------------------------------------------------------------------------
Q_ZONE_COMPARISON = """
WITH zone_year AS (
    SELECT
        geopolitical_zone,
        EXTRACT(YEAR FROM incident_date)::INT       AS year,
        category_code,
        COUNT(*)                                    AS incidents,
        SUM(fatalities)                             AS fatalities,
        SUM(abducted_count)                         AS abducted_count
    FROM ncip.v_incidents_full
    WHERE incident_date BETWEEN :date_from AND :date_to
      AND geopolitical_zone IS NOT NULL
    GROUP BY geopolitical_zone, year, category_code
),
zone_year_totals AS (
    SELECT
        geopolitical_zone,
        year,
        SUM(incidents)                              AS total_incidents,
        SUM(fatalities)                             AS total_fatalities,
        SUM(abducted_count)                         AS total_abducted
    FROM zone_year
    GROUP BY geopolitical_zone, year
),
dominant AS (
    SELECT DISTINCT ON (geopolitical_zone, year)
        geopolitical_zone,
        year,
        category_code                               AS dominant_category
    FROM zone_year
    ORDER BY geopolitical_zone, year, incidents DESC
)
SELECT
    zt.geopolitical_zone,
    zt.year,
    zt.total_incidents                              AS incidents,
    zt.total_fatalities                             AS fatalities,
    zt.total_abducted                               AS abducted_count,
    d.dominant_category
FROM zone_year_totals zt
JOIN dominant d
    ON d.geopolitical_zone = zt.geopolitical_zone
   AND d.year              = zt.year
ORDER BY zt.geopolitical_zone, zt.year;
"""

# ---------------------------------------------------------------------------
# 14. DATA COVERAGE SUMMARY (for provenance / dashboard disclaimer)
# Returns: source_code | source_name | records | date_min | date_max
#          | avg_reliability
# ---------------------------------------------------------------------------
Q_DATA_COVERAGE = """
SELECT
    primary_source_code                             AS source_code,
    primary_source_name                             AS source_name,
    COUNT(*)                                        AS records,
    MIN(incident_date)                              AS date_min,
    MAX(incident_date)                              AS date_max,
    ROUND(AVG(source_reliability)::NUMERIC, 2)      AS avg_reliability
FROM ncip.v_incidents_full
GROUP BY primary_source_code, primary_source_name
ORDER BY records DESC;
"""
