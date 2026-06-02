-- =============================================================================
-- Nigeria Conflict Intelligence Platform (NCIP)
-- PostgreSQL/PostGIS Database Schema
-- Temporal coverage: 2009-07-26 (Maiduguri uprising) to present
-- SRID: 4326 (WGS84) throughout
-- =============================================================================

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS btree_gist;   -- enables GiST indexes on scalar types (used in exclusion constraints)

-- =============================================================================
-- SCHEMA NAMESPACE
-- All NCIP tables live in the 'ncip' schema to avoid collisions with
-- other databases or PostGIS system tables.
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS ncip;
SET search_path TO ncip, public;

-- =============================================================================
-- 1. LOOKUP / REFERENCE TABLES
-- These are small, stable tables that other tables reference via FK.
-- They are NOT partitioned — they are tiny and change rarely.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1a. incident_categories
-- Defines every recognised insecurity category.
-- Adding a new category = INSERT here only; no schema change required.
-- This satisfies Requirement 1.3 / 12.5 (category extensibility via config).
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.incident_categories (
    category_id         SMALLSERIAL     PRIMARY KEY,
    category_code       VARCHAR(50)     NOT NULL UNIQUE,   -- machine key, e.g. 'BOKO_HARAM'
    category_name       VARCHAR(100)    NOT NULL UNIQUE,   -- display name, e.g. 'Boko Haram'
    category_group      VARCHAR(50)     NOT NULL,          -- broad grouping: 'TERRORISM','KIDNAPPING','BANDITRY', etc.
    severity_weight     NUMERIC(4,3)    NOT NULL DEFAULT 0.500
                            CHECK (severity_weight BETWEEN 0.000 AND 1.000),
    is_active           BOOLEAN         NOT NULL DEFAULT TRUE,
    description         TEXT,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE  ncip.incident_categories IS 'Controlled vocabulary of insecurity categories. Add rows to extend; no DDL change needed.';
COMMENT ON COLUMN ncip.incident_categories.severity_weight IS 'Default weight [0,1] used by Analytics Engine Risk Score. Configurable per deployment.';
COMMENT ON COLUMN ncip.incident_categories.category_group  IS 'Broad grouping for dashboard filter roll-ups (TERRORISM, KIDNAPPING, BANDITRY, ARMED_CLASH, INFRASTRUCTURE, OTHER).';

-- Seed the nine initial categories (2009-present scope)
INSERT INTO ncip.incident_categories (category_code, category_name, category_group, severity_weight, description) VALUES
    ('BOKO_HARAM',          'Boko Haram',           'TERRORISM',        1.000, 'Attacks, bombings, and operations attributed to Boko Haram (JAS faction)'),
    ('ISWAP',               'ISWAP',                'TERRORISM',        1.000, 'Attacks attributed to Islamic State West Africa Province'),
    ('KIDNAPPING',          'Kidnapping',           'KIDNAPPING',       0.800, 'Abduction of individuals or small groups for ransom or coercion'),
    ('SCHOOL_ABDUCTION',    'School Abduction',     'KIDNAPPING',       0.900, 'Mass abduction of students from educational institutions'),
    ('BANDITRY',            'Banditry',             'BANDITRY',         0.700, 'Armed robbery, cattle rustling, and rural bandit attacks'),
    ('HIGHWAY_ATTACK',      'Highway Attack',       'BANDITRY',         0.650, 'Ambushes and attacks on road users and convoys'),
    ('CIVILIAN_ATTACK',     'Civilian Attack',      'ARMED_CLASH',      0.750, 'Direct attacks targeting civilian populations'),
    ('ARMED_CLASH',         'Armed Clash',          'ARMED_CLASH',      0.600, 'Clashes between armed groups, or between armed groups and security forces'),
    ('INFRASTRUCTURE',      'Infrastructure Attack','INFRASTRUCTURE',   0.700, 'Attacks on pipelines, power lines, bridges, schools, and public facilities');

-- -----------------------------------------------------------------------------
-- 1b. victim_categories
-- Classifies the type of victim involved in an incident.
-- An incident can have multiple victim category rows (via incident_victims).
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.victim_categories (
    victim_category_id  SMALLSERIAL     PRIMARY KEY,
    category_code       VARCHAR(50)     NOT NULL UNIQUE,
    category_name       VARCHAR(100)    NOT NULL UNIQUE,
    description         TEXT,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE ncip.victim_categories IS 'Controlled vocabulary for victim types. Linked to incidents via incident_victims junction table.';

INSERT INTO ncip.victim_categories (category_code, category_name, description) VALUES
    ('CIVILIAN',        'Civilian',             'Non-combatant members of the public'),
    ('STUDENT',         'Student',              'School or university students'),
    ('SECURITY_FORCE',  'Security Force',       'Military, police, or paramilitary personnel'),
    ('GOVERNMENT',      'Government Official',  'Elected or appointed government personnel'),
    ('HUMANITARIAN',    'Humanitarian Worker',  'NGO, UN, or aid organisation staff'),
    ('RELIGIOUS',       'Religious Figure',     'Clerics, worshippers, or religious community members'),
    ('JOURNALIST',      'Journalist',           'Media and press personnel'),
    ('UNKNOWN',         'Unknown',              'Victim type not determined from available sources');

-- -----------------------------------------------------------------------------
-- 1c. actors
-- Armed groups, security forces, or other parties involved in incidents.
-- An incident can involve multiple actors (via incident_actors junction table).
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.actors (
    actor_id            SERIAL          PRIMARY KEY,
    actor_code          VARCHAR(50)     NOT NULL UNIQUE,
    actor_name          VARCHAR(150)    NOT NULL,
    actor_type          VARCHAR(50)     NOT NULL
                            CHECK (actor_type IN (
                                'ARMED_GROUP','SECURITY_FORCE','MILITIA',
                                'CRIMINAL_GANG','GOVERNMENT','UNKNOWN'
                            )),
    parent_actor_id     INT             REFERENCES ncip.actors(actor_id) ON DELETE SET NULL,
    is_active           BOOLEAN         NOT NULL DEFAULT TRUE,
    notes               TEXT,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE  ncip.actors IS 'Armed groups and parties involved in incidents. Self-referencing parent_actor_id supports faction hierarchies (e.g. ISWAP as child of Boko Haram split).';
COMMENT ON COLUMN ncip.actors.parent_actor_id IS 'Optional parent group. Enables faction/splinter group modelling without schema changes.';

INSERT INTO ncip.actors (actor_code, actor_name, actor_type, notes) VALUES
    ('BOKO_HARAM_JAS',  'Boko Haram (JAS)',                     'ARMED_GROUP',    'Jamatu Ahlis Sunna Lidda awati wal-Jihad, original faction'),
    ('ISWAP',           'Islamic State West Africa Province',   'ARMED_GROUP',    'ISWAP, split from Boko Haram in 2016'),
    ('NIGERIAN_ARMY',   'Nigerian Army',                        'SECURITY_FORCE', NULL),
    ('NIGERIAN_POLICE', 'Nigeria Police Force',                 'SECURITY_FORCE', NULL),
    ('CJTF',            'Civilian Joint Task Force',            'MILITIA',        'Vigilante group operating in North-East Nigeria'),
    ('BANDITS_NW',      'North-West Bandit Groups',             'CRIMINAL_GANG',  'Umbrella term for bandit factions in Zamfara, Katsina, Sokoto'),
    ('UNKNOWN_ACTOR',   'Unknown Actor',                        'UNKNOWN',        'Actor not identified in source data');

-- -----------------------------------------------------------------------------
-- 1d. sources
-- Data provenance: every incident must reference at least one source.
-- Supports the dashboard provenance section (Requirement 7.10).
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.sources (
    source_id           SERIAL          PRIMARY KEY,
    source_code         VARCHAR(50)     NOT NULL UNIQUE,
    source_name         VARCHAR(200)    NOT NULL,
    source_type         VARCHAR(50)     NOT NULL
                            CHECK (source_type IN (
                                'ACADEMIC','NGO','GOVERNMENT','MEDIA',
                                'INTERNATIONAL_ORG','CROWDSOURCED','UNKNOWN'
                            )),
    -- Reliability scale: 1 (unverified/single source) to 5 (primary/official)
    reliability_score   SMALLINT        NOT NULL DEFAULT 3
                            CHECK (reliability_score BETWEEN 1 AND 5),
    reliability_label   VARCHAR(20)     NOT NULL DEFAULT 'MODERATE'
                            CHECK (reliability_label IN (
                                'UNVERIFIED','LOW','MODERATE','HIGH','CONFIRMED'
                            )),
    url                 TEXT,
    notes               TEXT,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE  ncip.sources IS 'Data source registry. Each incident links to one or more sources via incident_sources.';
COMMENT ON COLUMN ncip.sources.reliability_score  IS '1=Unverified, 2=Low, 3=Moderate, 4=High, 5=Confirmed. Used by Analytics Engine risk weighting.';
COMMENT ON COLUMN ncip.sources.reliability_label  IS 'Human-readable reliability tier corresponding to reliability_score.';

INSERT INTO ncip.sources (source_code, source_name, source_type, reliability_score, reliability_label, url) VALUES
    ('ACLED',       'Armed Conflict Location & Event Data Project',     'ACADEMIC',         5, 'CONFIRMED', 'https://acleddata.com'),
    ('UNOSAT',      'UNOSAT / UNITAR Satellite Analysis',               'INTERNATIONAL_ORG',4, 'HIGH',      'https://unosat.org'),
    ('NIGERIA_SEC', 'Nigeria Security Tracker (CFR)',                   'NGO',              4, 'HIGH',      'https://www.cfr.org/nigeria'),
    ('PREMIUM_TIMES','Premium Times Nigeria',                           'MEDIA',            3, 'MODERATE',  'https://www.premiumtimesng.com'),
    ('PUNCH_NG',    'Punch Newspapers Nigeria',                         'MEDIA',            3, 'MODERATE',  'https://punchng.com'),
    ('MANUAL',      'Manual Entry / Field Report',                      'UNKNOWN',          2, 'LOW',       NULL);

-- =============================================================================
-- 2. LOCATIONS TABLE
-- Stores the canonical spatial record for each unique place.
-- Incidents reference locations via FK, avoiding coordinate duplication.
-- Boundary polygons (state/LGA) live in ncip.boundaries (separate table).
-- =============================================================================
CREATE TABLE ncip.locations (
    location_id         SERIAL          PRIMARY KEY,
    place_name          VARCHAR(200),                       -- named place, settlement, or landmark (nullable)
    lga_name            VARCHAR(100)    NOT NULL,
    state_name          VARCHAR(100)    NOT NULL,
    geopolitical_zone   VARCHAR(50)                         -- NE, NW, NC, SE, SS, SW
                            CHECK (geopolitical_zone IN (
                                'NORTH_EAST','NORTH_WEST','NORTH_CENTRAL',
                                'SOUTH_EAST','SOUTH_SOUTH','SOUTH_WEST'
                            )),
    latitude            NUMERIC(10,7)   NOT NULL
                            CHECK (latitude  BETWEEN  3.0 AND 14.0),   -- Nigeria bounding box
    longitude           NUMERIC(10,7)   NOT NULL
                            CHECK (longitude BETWEEN  2.5 AND 15.0),
    -- PostGIS point geometry — the authoritative spatial column
    geom                GEOMETRY(POINT, 4326) NOT NULL,
    -- Reverse-geocoded boundary FKs (populated by Geospatial Module after spatial join)
    boundary_lga_id     INT             REFERENCES ncip.boundaries(boundary_id) ON DELETE SET NULL,
    location_precision  VARCHAR(20)     NOT NULL DEFAULT 'EXACT'
                            CHECK (location_precision IN (
                                'EXACT','APPROXIMATE','LGA_CENTROID','STATE_CENTROID','UNKNOWN'
                            )),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    -- Prevent exact duplicate coordinates with same LGA
    CONSTRAINT uq_location_coords_lga UNIQUE (latitude, longitude, lga_name)
);

COMMENT ON TABLE  ncip.locations IS 'Canonical spatial records. Incidents FK here to avoid storing raw coordinates on every incident row.';
COMMENT ON COLUMN ncip.locations.location_precision IS 'Precision of the coordinate: EXACT=GPS/verified, APPROXIMATE=estimated, *_CENTROID=snapped to admin centroid.';
COMMENT ON COLUMN ncip.locations.boundary_lga_id    IS 'FK to boundaries table, populated by Geospatial Module spatial join. NULL until join is run.';
COMMENT ON COLUMN ncip.locations.geopolitical_zone  IS 'Nigeria six-zone grouping. Useful for regional analytics roll-ups.';

-- Spatial index on locations (primary geospatial lookup target)
CREATE INDEX idx_locations_geom      ON ncip.locations USING GIST (geom);
CREATE INDEX idx_locations_state     ON ncip.locations (state_name);
CREATE INDEX idx_locations_lga       ON ncip.locations (lga_name);
CREATE INDEX idx_locations_zone      ON ncip.locations (geopolitical_zone);

-- =============================================================================
-- 3. BOUNDARIES TABLE
-- Nigerian administrative boundary polygons (state + LGA level).
-- Populated by the Geospatial Module from open boundary datasets (e.g. GADM, HDX).
-- This is the ONLY table the Geospatial Module writes to (Requirement 10.3).
-- =============================================================================
CREATE TABLE ncip.boundaries (
    boundary_id         SERIAL          PRIMARY KEY,
    admin_level         SMALLINT        NOT NULL CHECK (admin_level IN (1, 2)),
                                        -- 1 = State, 2 = LGA
    boundary_name       VARCHAR(100)    NOT NULL,
    parent_name         VARCHAR(100),                       -- state name for LGA rows; NULL for state rows
    geopolitical_zone   VARCHAR(50)
                            CHECK (geopolitical_zone IN (
                                'NORTH_EAST','NORTH_WEST','NORTH_CENTRAL',
                                'SOUTH_EAST','SOUTH_SOUTH','SOUTH_WEST'
                            )),
    geom                GEOMETRY(MULTIPOLYGON, 4326) NOT NULL,
    area_km2            NUMERIC(12,4),                      -- pre-computed; used for density metrics
    centroid            GEOMETRY(POINT, 4326),              -- pre-computed centroid for label placement
    boundary_source     VARCHAR(100)    NOT NULL DEFAULT 'GADM',
    boundary_version    VARCHAR(20),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_boundary_name_level UNIQUE (boundary_name, admin_level, parent_name)
);

COMMENT ON TABLE  ncip.boundaries IS 'Nigerian state (admin_level=1) and LGA (admin_level=2) boundary polygons. Loaded by Geospatial Module only.';
COMMENT ON COLUMN ncip.boundaries.area_km2  IS 'Pre-computed polygon area in km². Used by Analytics Engine for incident density calculations.';
COMMENT ON COLUMN ncip.boundaries.centroid  IS 'Pre-computed polygon centroid. Used for map label placement and LGA_CENTROID location snapping.';

-- Now add the FK from locations to boundaries (deferred because boundaries was defined after locations above)
ALTER TABLE ncip.locations
    ADD CONSTRAINT fk_locations_boundary
    FOREIGN KEY (boundary_lga_id) REFERENCES ncip.boundaries(boundary_id) ON DELETE SET NULL;

-- Spatial and attribute indexes on boundaries
CREATE INDEX idx_boundaries_geom        ON ncip.boundaries USING GIST (geom);
CREATE INDEX idx_boundaries_centroid    ON ncip.boundaries USING GIST (centroid);
CREATE INDEX idx_boundaries_level       ON ncip.boundaries (admin_level);
CREATE INDEX idx_boundaries_name        ON ncip.boundaries (boundary_name);
CREATE INDEX idx_boundaries_parent      ON ncip.boundaries (parent_name);

-- =============================================================================
-- 4. INCIDENTS TABLE  (range-partitioned by incident_date year)
-- Central fact table. Every security event is one row here.
-- Partitioned by year (2009 → present) per Requirement 12.1.
-- The Ingestion Pipeline is the ONLY writer (Requirement 10.2).
-- =============================================================================
CREATE TABLE ncip.incidents (
    -- Identity
    incident_id         UUID            NOT NULL DEFAULT uuid_generate_v4(),
    external_id         VARCHAR(100),                       -- source system ID (e.g. ACLED event_id)

    -- Temporal
    incident_date       DATE            NOT NULL
                            CHECK (incident_date >= '2009-07-26'),  -- Maiduguri uprising lower bound
    incident_time       TIME,                               -- nullable; often not available
    date_precision      VARCHAR(20)     NOT NULL DEFAULT 'DAY'
                            CHECK (date_precision IN ('DAY','WEEK','MONTH','YEAR','UNKNOWN')),

    -- Classification (FK to lookup table)
    category_id         SMALLINT        NOT NULL REFERENCES ncip.incident_categories(category_id),
    sub_type            VARCHAR(100),                       -- free-text sub-classification within category

    -- Spatial (FK to locations; geometry stored there)
    location_id         INT             NOT NULL REFERENCES ncip.locations(location_id),

    -- Denormalised spatial columns for fast filtering WITHOUT a join
    -- These mirror locations.state_name / lga_name and are kept in sync by the ingestion pipeline.
    state_name          VARCHAR(100)    NOT NULL,
    lga_name            VARCHAR(100)    NOT NULL,
    geopolitical_zone   VARCHAR(50),

    -- Casualty & abduction counts (mandatory per spec)
    fatalities          SMALLINT        NOT NULL DEFAULT 0  CHECK (fatalities >= 0),
    injured             SMALLINT        NOT NULL DEFAULT 0  CHECK (injured >= 0),
    abducted_count      SMALLINT        NOT NULL DEFAULT 0  CHECK (abducted_count >= 0),
    abducted_released   SMALLINT        NOT NULL DEFAULT 0  CHECK (abducted_released >= 0),
    abducted_escaped    SMALLINT        NOT NULL DEFAULT 0  CHECK (abducted_escaped >= 0),
    abducted_killed     SMALLINT        NOT NULL DEFAULT 0  CHECK (abducted_killed >= 0),

    -- Narrative
    description         TEXT,
    notes               TEXT,

    -- Source provenance (primary source; additional sources via incident_sources)
    primary_source_id   INT             NOT NULL REFERENCES ncip.sources(source_id),
    source_reliability  SMALLINT        NOT NULL DEFAULT 3
                            CHECK (source_reliability BETWEEN 1 AND 5),

    -- Data quality flags
    is_verified         BOOLEAN         NOT NULL DEFAULT FALSE,
    is_duplicate        BOOLEAN         NOT NULL DEFAULT FALSE,
    duplicate_of        UUID,                               -- points to canonical incident_id if is_duplicate=TRUE

    -- Ingestion metadata
    ingested_at         TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    ingested_by         VARCHAR(100),                       -- pipeline run identifier
    last_updated_at     TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    -- ML feature hints (pre-computed flags to avoid repeated joins in ML Layer)
    involves_school     BOOLEAN         NOT NULL DEFAULT FALSE,
    involves_highway    BOOLEAN         NOT NULL DEFAULT FALSE,
    involves_infrastructure BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Partition key must be part of PK for range-partitioned tables
    PRIMARY KEY (incident_id, incident_date)

) PARTITION BY RANGE (incident_date);

COMMENT ON TABLE  ncip.incidents IS 'Central fact table. One row per security incident. Partitioned by year on incident_date. Ingestion Pipeline is sole writer.';
COMMENT ON COLUMN ncip.incidents.external_id         IS 'Source system identifier (e.g. ACLED event_id). Used for deduplication against upstream sources.';
COMMENT ON COLUMN ncip.incidents.date_precision      IS 'Precision of incident_date: DAY=exact, WEEK/MONTH/YEAR=approximate, UNKNOWN=inferred.';
COMMENT ON COLUMN ncip.incidents.fatalities          IS 'Confirmed fatality count. 0 = none confirmed; NULL not permitted.';
COMMENT ON COLUMN ncip.incidents.abducted_count      IS 'Total persons abducted. 0 = none. Mandatory per platform spec.';
COMMENT ON COLUMN ncip.incidents.source_reliability  IS 'Reliability of primary source at time of ingestion: 1=Unverified to 5=Confirmed.';
COMMENT ON COLUMN ncip.incidents.is_verified         IS 'TRUE when incident has been cross-verified against two or more independent sources.';
COMMENT ON COLUMN ncip.incidents.involves_school     IS 'Pre-computed flag: TRUE when category=SCHOOL_ABDUCTION or description references a school. Speeds ML feature extraction.';

-- =============================================================================
-- 4a. YEAR PARTITIONS  (2009 – 2026, plus a catch-all future partition)
-- Each partition is a separate physical table; PostgreSQL routes rows automatically.
-- Add a new partition each January for the coming year.
-- =============================================================================
CREATE TABLE ncip.incidents_2009 PARTITION OF ncip.incidents FOR VALUES FROM ('2009-01-01') TO ('2010-01-01');
CREATE TABLE ncip.incidents_2010 PARTITION OF ncip.incidents FOR VALUES FROM ('2010-01-01') TO ('2011-01-01');
CREATE TABLE ncip.incidents_2011 PARTITION OF ncip.incidents FOR VALUES FROM ('2011-01-01') TO ('2012-01-01');
CREATE TABLE ncip.incidents_2012 PARTITION OF ncip.incidents FOR VALUES FROM ('2012-01-01') TO ('2013-01-01');
CREATE TABLE ncip.incidents_2013 PARTITION OF ncip.incidents FOR VALUES FROM ('2013-01-01') TO ('2014-01-01');
CREATE TABLE ncip.incidents_2014 PARTITION OF ncip.incidents FOR VALUES FROM ('2014-01-01') TO ('2015-01-01');
CREATE TABLE ncip.incidents_2015 PARTITION OF ncip.incidents FOR VALUES FROM ('2015-01-01') TO ('2016-01-01');
CREATE TABLE ncip.incidents_2016 PARTITION OF ncip.incidents FOR VALUES FROM ('2016-01-01') TO ('2017-01-01');
CREATE TABLE ncip.incidents_2017 PARTITION OF ncip.incidents FOR VALUES FROM ('2017-01-01') TO ('2018-01-01');
CREATE TABLE ncip.incidents_2018 PARTITION OF ncip.incidents FOR VALUES FROM ('2018-01-01') TO ('2019-01-01');
CREATE TABLE ncip.incidents_2019 PARTITION OF ncip.incidents FOR VALUES FROM ('2019-01-01') TO ('2020-01-01');
CREATE TABLE ncip.incidents_2020 PARTITION OF ncip.incidents FOR VALUES FROM ('2020-01-01') TO ('2021-01-01');
CREATE TABLE ncip.incidents_2021 PARTITION OF ncip.incidents FOR VALUES FROM ('2021-01-01') TO ('2022-01-01');
CREATE TABLE ncip.incidents_2022 PARTITION OF ncip.incidents FOR VALUES FROM ('2022-01-01') TO ('2023-01-01');
CREATE TABLE ncip.incidents_2023 PARTITION OF ncip.incidents FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE ncip.incidents_2024 PARTITION OF ncip.incidents FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE ncip.incidents_2025 PARTITION OF ncip.incidents FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE ncip.incidents_2026 PARTITION OF ncip.incidents FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
-- Future catch-all — extend annually
CREATE TABLE ncip.incidents_future PARTITION OF ncip.incidents FOR VALUES FROM ('2027-01-01') TO (MAXVALUE);

-- =============================================================================
-- 4b. INDEXES ON INCIDENTS
-- Applied to the parent table; PostgreSQL propagates to all partitions.
-- Strategy: cover the four most common query patterns:
--   (a) temporal range scans
--   (b) category + date range (dashboard filter)
--   (c) spatial point-in-polygon (geospatial module)
--   (d) state/LGA aggregation (analytics engine)
-- =============================================================================

-- (a) Temporal — partition pruning already handles year; this covers intra-year range scans
CREATE INDEX idx_incidents_date         ON ncip.incidents (incident_date);

-- (b) Category + date composite — most common dashboard query pattern
CREATE INDEX idx_incidents_cat_date     ON ncip.incidents (category_id, incident_date);

-- (c) Spatial — GiST index via the locations table (incidents join to locations.geom)
--     We also store a denormalised geometry on incidents for direct spatial queries
--     without a join. This is the geometry column on the incidents table itself.
--     NOTE: incidents does not store geom directly — spatial queries join to locations.
--     The GiST index on locations.geom (defined above) covers this path.

-- (d) Administrative aggregation
CREATE INDEX idx_incidents_state        ON ncip.incidents (state_name, incident_date);
CREATE INDEX idx_incidents_lga          ON ncip.incidents (lga_name, incident_date);
CREATE INDEX idx_incidents_zone         ON ncip.incidents (geopolitical_zone, incident_date);

-- (e) Source reliability filtering (used by Analytics Engine quality-weighted queries)
CREATE INDEX idx_incidents_reliability  ON ncip.incidents (source_reliability);

-- (f) Verification status (used to filter unverified records from risk score computation)
CREATE INDEX idx_incidents_verified     ON ncip.incidents (is_verified) WHERE is_verified = TRUE;

-- (g) Duplicate flag (used by ingestion pipeline deduplication check)
CREATE INDEX idx_incidents_duplicate    ON ncip.incidents (is_duplicate) WHERE is_duplicate = FALSE;

-- (h) External ID (used for upsert deduplication against upstream source IDs)
CREATE INDEX idx_incidents_external_id  ON ncip.incidents (external_id) WHERE external_id IS NOT NULL;

-- (i) Location FK (used for spatial join lookups)
CREATE INDEX idx_incidents_location     ON ncip.incidents (location_id);

-- =============================================================================
-- 5. JUNCTION TABLES
-- Many-to-many relationships between incidents and actors/victims/sources.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 5a. incident_actors  — which armed groups were involved in each incident
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.incident_actors (
    incident_id         UUID            NOT NULL,
    incident_date       DATE            NOT NULL,           -- required for partition routing
    actor_id            INT             NOT NULL REFERENCES ncip.actors(actor_id),
    actor_role          VARCHAR(50)     NOT NULL DEFAULT 'PERPETRATOR'
                            CHECK (actor_role IN (
                                'PERPETRATOR','TARGET','RESPONDING_FORCE',
                                'MEDIATOR','UNKNOWN'
                            )),
    notes               TEXT,
    PRIMARY KEY (incident_id, incident_date, actor_id),
    FOREIGN KEY (incident_id, incident_date)
        REFERENCES ncip.incidents(incident_id, incident_date) ON DELETE CASCADE
);

COMMENT ON TABLE ncip.incident_actors IS 'Links incidents to one or more actors. actor_role distinguishes perpetrators from responding forces.';

CREATE INDEX idx_inc_actors_actor   ON ncip.incident_actors (actor_id);
CREATE INDEX idx_inc_actors_role    ON ncip.incident_actors (actor_role);

-- -----------------------------------------------------------------------------
-- 5b. incident_victims  — victim category breakdown per incident
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.incident_victims (
    incident_id         UUID            NOT NULL,
    incident_date       DATE            NOT NULL,
    victim_category_id  SMALLINT        NOT NULL REFERENCES ncip.victim_categories(victim_category_id),
    fatalities          SMALLINT        NOT NULL DEFAULT 0  CHECK (fatalities >= 0),
    injured             SMALLINT        NOT NULL DEFAULT 0  CHECK (injured >= 0),
    abducted            SMALLINT        NOT NULL DEFAULT 0  CHECK (abducted >= 0),
    notes               TEXT,
    PRIMARY KEY (incident_id, incident_date, victim_category_id),
    FOREIGN KEY (incident_id, incident_date)
        REFERENCES ncip.incidents(incident_id, incident_date) ON DELETE CASCADE
);

COMMENT ON TABLE ncip.incident_victims IS 'Victim breakdown by category per incident. Fatalities/injured/abducted here are per-category sub-totals; totals live on incidents.';

CREATE INDEX idx_inc_victims_cat    ON ncip.incident_victims (victim_category_id);

-- -----------------------------------------------------------------------------
-- 5c. incident_sources  — all sources that corroborate an incident
-- -----------------------------------------------------------------------------
CREATE TABLE ncip.incident_sources (
    incident_id         UUID            NOT NULL,
    incident_date       DATE            NOT NULL,
    source_id           INT             NOT NULL REFERENCES ncip.sources(source_id),
    source_url          TEXT,                               -- specific article/report URL
    source_date         DATE,                               -- date the source reported the incident
    is_primary          BOOLEAN         NOT NULL DEFAULT FALSE,
    notes               TEXT,
    PRIMARY KEY (incident_id, incident_date, source_id),
    FOREIGN KEY (incident_id, incident_date)
        REFERENCES ncip.incidents(incident_id, incident_date) ON DELETE CASCADE
);

COMMENT ON TABLE ncip.incident_sources IS 'All sources corroborating an incident. is_primary=TRUE marks the authoritative source (mirrors incidents.primary_source_id).';

CREATE INDEX idx_inc_sources_source ON ncip.incident_sources (source_id);
CREATE INDEX idx_inc_sources_date   ON ncip.incident_sources (source_date);

-- =============================================================================
-- 6. ANALYTICS CACHE TABLE
-- Pre-computed aggregations stored by the Analytics Engine.
-- Invalidated (truncated or deleted by filter key) on new ingestion.
-- Satisfies Requirement 12.2 (caching strategy).
-- =============================================================================
CREATE TABLE ncip.analytics_cache (
    cache_id            SERIAL          PRIMARY KEY,
    cache_key           VARCHAR(255)    NOT NULL UNIQUE,    -- deterministic hash of filter params
    filter_params       JSONB           NOT NULL,           -- full filter spec for cache validation
    result_data         JSONB           NOT NULL,           -- serialised DataFrame / aggregation result
    row_count           INT             NOT NULL DEFAULT 0,
    computed_at         TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    expires_at          TIMESTAMPTZ,                        -- NULL = no expiry; set by Analytics Engine config
    is_valid            BOOLEAN         NOT NULL DEFAULT TRUE
);

COMMENT ON TABLE  ncip.analytics_cache IS 'Pre-computed Analytics Engine results. Invalidated on new ingestion. Configurable TTL via expires_at.';
COMMENT ON COLUMN ncip.analytics_cache.cache_key     IS 'SHA-256 hash of serialised filter_params. Used for O(1) cache lookup.';
COMMENT ON COLUMN ncip.analytics_cache.filter_params IS 'Full filter specification as JSONB. Stored for cache validation and audit.';

CREATE INDEX idx_cache_key          ON ncip.analytics_cache (cache_key);
CREATE INDEX idx_cache_valid        ON ncip.analytics_cache (is_valid) WHERE is_valid = TRUE;
CREATE INDEX idx_cache_expires      ON ncip.analytics_cache (expires_at) WHERE expires_at IS NOT NULL;

-- =============================================================================
-- 7. INGESTION LOG TABLE
-- Audit trail for every pipeline run. Satisfies Requirement 3.6 (summary report).
-- =============================================================================
CREATE TABLE ncip.ingestion_log (
    log_id              SERIAL          PRIMARY KEY,
    run_id              UUID            NOT NULL DEFAULT uuid_generate_v4(),
    source_file         TEXT            NOT NULL,
    source_id           INT             REFERENCES ncip.sources(source_id),
    started_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ,
    status              VARCHAR(20)     NOT NULL DEFAULT 'RUNNING'
                            CHECK (status IN ('RUNNING','COMPLETED','FAILED','PARTIAL')),
    records_processed   INT             NOT NULL DEFAULT 0,
    records_accepted    INT             NOT NULL DEFAULT 0,
    records_rejected    INT             NOT NULL DEFAULT 0,
    records_duplicate   INT             NOT NULL DEFAULT 0,
    rejection_summary   JSONB,          -- { "missing_field": N, "bad_category": N, "parse_error": N }
    error_message       TEXT,
    pipeline_version    VARCHAR(50)
);

COMMENT ON TABLE ncip.ingestion_log IS 'Audit log for every ingestion pipeline run. One row per file processed. Feeds dashboard provenance section.';

CREATE INDEX idx_ingestion_run      ON ncip.ingestion_log (run_id);
CREATE INDEX idx_ingestion_status   ON ncip.ingestion_log (status);
CREATE INDEX idx_ingestion_started  ON ncip.ingestion_log (started_at DESC);

-- =============================================================================
-- 8. VIEWS
-- Read-only convenience views used by the Analytics Engine and Geospatial Module.
-- Views enforce the "no direct SQL" rule — modules query views, not base tables.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 8a. v_incidents_full
-- Joins incidents to locations, categories, and primary source in one flat view.
-- This is the primary read interface for the Analytics Engine.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW ncip.v_incidents_full AS
SELECT
    i.incident_id,
    i.external_id,
    i.incident_date,
    i.incident_time,
    i.date_precision,
    -- Category
    c.category_code,
    c.category_name,
    c.category_group,
    c.severity_weight,
    i.sub_type,
    -- Location (denormalised fast-filter columns)
    i.state_name,
    i.lga_name,
    i.geopolitical_zone,
    -- Location detail (from locations table)
    l.place_name,
    l.latitude,
    l.longitude,
    l.geom,
    l.location_precision,
    -- Casualties
    i.fatalities,
    i.injured,
    i.abducted_count,
    i.abducted_released,
    i.abducted_escaped,
    i.abducted_killed,
    -- Source
    s.source_code       AS primary_source_code,
    s.source_name       AS primary_source_name,
    i.source_reliability,
    -- Flags
    i.is_verified,
    i.is_duplicate,
    i.involves_school,
    i.involves_highway,
    i.involves_infrastructure,
    -- Narrative
    i.description,
    i.ingested_at,
    i.last_updated_at
FROM ncip.incidents          i
JOIN ncip.incident_categories c ON c.category_id    = i.category_id
JOIN ncip.locations           l ON l.location_id    = i.location_id
JOIN ncip.sources             s ON s.source_id      = i.primary_source_id
WHERE i.is_duplicate = FALSE;

COMMENT ON VIEW ncip.v_incidents_full IS 'Primary read interface for Analytics Engine and Geospatial Module. Excludes duplicate records. No direct base-table queries needed.';

-- -----------------------------------------------------------------------------
-- 8b. v_incidents_spatial
-- Minimal spatial view for Geospatial Module choropleth and spatial join operations.
-- Returns only the columns needed for GeoPandas GeoDataFrame construction.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW ncip.v_incidents_spatial AS
SELECT
    i.incident_id,
    i.incident_date,
    c.category_code,
    c.category_group,
    i.state_name,
    i.lga_name,
    i.geopolitical_zone,
    i.fatalities,
    i.abducted_count,
    i.source_reliability,
    l.geom,
    l.latitude,
    l.longitude,
    l.location_precision
FROM ncip.incidents          i
JOIN ncip.incident_categories c ON c.category_id = i.category_id
JOIN ncip.locations           l ON l.location_id = i.location_id
WHERE i.is_duplicate = FALSE;

COMMENT ON VIEW ncip.v_incidents_spatial IS 'Lightweight spatial view for GeoPandas. Contains geometry and minimal attributes only.';

-- -----------------------------------------------------------------------------
-- 8c. v_lga_summary
-- Pre-aggregated LGA-level counts joined to boundary geometry.
-- Used by the Dashboard choropleth map and Analytics Engine hotspot ranking.
-- Refreshed by Analytics Engine; not materialised here (cache table handles that).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW ncip.v_lga_summary AS
SELECT
    b.boundary_id,
    b.boundary_name     AS lga_name,
    b.parent_name       AS state_name,
    b.geopolitical_zone,
    b.area_km2,
    b.geom,
    COUNT(i.incident_id)                                    AS total_incidents,
    SUM(i.fatalities)                                       AS total_fatalities,
    SUM(i.abducted_count)                                   AS total_abducted,
    ROUND(COUNT(i.incident_id)::NUMERIC /
          NULLIF(b.area_km2, 0) * 1000, 4)                 AS incidents_per_1000km2,
    MIN(i.incident_date)                                    AS first_incident_date,
    MAX(i.incident_date)                                    AS last_incident_date
FROM ncip.boundaries b
LEFT JOIN ncip.locations  l ON ST_Within(l.geom, b.geom) AND b.admin_level = 2
LEFT JOIN ncip.incidents  i ON i.location_id = l.location_id AND i.is_duplicate = FALSE
GROUP BY
    b.boundary_id, b.boundary_name, b.parent_name,
    b.geopolitical_zone, b.area_km2, b.geom;

COMMENT ON VIEW ncip.v_lga_summary IS 'LGA-level incident aggregation joined to boundary geometry. Used for choropleth maps and hotspot ranking.';

-- =============================================================================
-- 9. ROW-LEVEL SECURITY (RLS) PREPARATION
-- Roles are defined here but policies are applied per-deployment.
-- The ingestion pipeline role gets write access; all other app roles are read-only.
-- =============================================================================

-- Application roles (passwords set via environment variables at deploy time)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ncip_ingest') THEN
        CREATE ROLE ncip_ingest LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ncip_reader') THEN
        CREATE ROLE ncip_reader LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ncip_analytics') THEN
        CREATE ROLE ncip_analytics LOGIN;
    END IF;
END
$$;

-- Schema usage
GRANT USAGE ON SCHEMA ncip TO ncip_ingest, ncip_reader, ncip_analytics;

-- ncip_ingest: full write on incidents, locations, ingestion_log; read on lookups
GRANT SELECT, INSERT, UPDATE, DELETE ON
    ncip.incidents, ncip.incident_actors, ncip.incident_victims, ncip.incident_sources,
    ncip.locations, ncip.ingestion_log
    TO ncip_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA ncip TO ncip_ingest;

-- ncip_reader: read-only on everything (Dashboard, Export Module)
GRANT SELECT ON ALL TABLES IN SCHEMA ncip TO ncip_reader;

-- ncip_analytics: read on base tables + write on analytics_cache only
GRANT SELECT ON ALL TABLES IN SCHEMA ncip TO ncip_analytics;
GRANT INSERT, UPDATE, DELETE ON ncip.analytics_cache TO ncip_analytics;

-- Geospatial Module uses ncip_ingest role for boundaries writes
GRANT SELECT, INSERT, UPDATE, DELETE ON ncip.boundaries TO ncip_ingest;

-- =============================================================================
-- 10. UTILITY FUNCTIONS
-- Helper functions used by the data access layer (src/storage/dal.py).
-- Keeps raw SQL out of Python modules (Requirement 4.6).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 10a. fn_incidents_in_boundary
-- Returns all incident IDs whose location falls within a given boundary polygon.
-- Called by Geospatial Module for point-in-polygon lookups.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION ncip.fn_incidents_in_boundary(p_boundary_id INT)
RETURNS TABLE (
    incident_id     UUID,
    incident_date   DATE,
    category_code   VARCHAR,
    fatalities      SMALLINT,
    abducted_count  SMALLINT,
    geom            GEOMETRY
)
LANGUAGE SQL STABLE SECURITY DEFINER AS $$
    SELECT
        i.incident_id,
        i.incident_date,
        c.category_code,
        i.fatalities,
        i.abducted_count,
        l.geom
    FROM ncip.incidents           i
    JOIN ncip.locations           l ON l.location_id  = i.location_id
    JOIN ncip.incident_categories c ON c.category_id  = i.category_id
    JOIN ncip.boundaries          b ON ST_Within(l.geom, b.geom)
    WHERE b.boundary_id   = p_boundary_id
      AND i.is_duplicate  = FALSE;
$$;

COMMENT ON FUNCTION ncip.fn_incidents_in_boundary IS 'Returns incidents within a boundary polygon. Used by Geospatial Module spatial join.';

-- -----------------------------------------------------------------------------
-- 10b. fn_invalidate_cache
-- Marks all analytics cache entries as invalid.
-- Called by Ingestion Pipeline after a successful write (Requirement 12.2).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION ncip.fn_invalidate_cache()
RETURNS VOID
LANGUAGE SQL SECURITY DEFINER AS $$
    UPDATE ncip.analytics_cache SET is_valid = FALSE WHERE is_valid = TRUE;
$$;

COMMENT ON FUNCTION ncip.fn_invalidate_cache IS 'Invalidates all analytics cache entries. Called by Ingestion Pipeline post-write.';

-- -----------------------------------------------------------------------------
-- 10c. fn_add_year_partition
-- Creates a new annual partition for the incidents table.
-- Run each January via scripts/add_partition.sql or a scheduled job.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION ncip.fn_add_year_partition(p_year INT)
RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE
    v_table_name TEXT;
    v_from_date  TEXT;
    v_to_date    TEXT;
BEGIN
    v_table_name := 'incidents_' || p_year::TEXT;
    v_from_date  := p_year::TEXT       || '-01-01';
    v_to_date    := (p_year + 1)::TEXT || '-01-01';

    EXECUTE format(
        'CREATE TABLE IF NOT EXISTS ncip.%I PARTITION OF ncip.incidents FOR VALUES FROM (%L) TO (%L)',
        v_table_name, v_from_date, v_to_date
    );
END;
$$;

COMMENT ON FUNCTION ncip.fn_add_year_partition IS 'Creates a new annual partition for ncip.incidents. Call annually: SELECT ncip.fn_add_year_partition(2027);';

-- =============================================================================
-- 11. TRIGGERS
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 11a. trg_incidents_updated_at
-- Keeps last_updated_at current on any UPDATE to incidents.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION ncip.fn_set_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.last_updated_at := NOW();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_incidents_updated_at
    BEFORE UPDATE ON ncip.incidents
    FOR EACH ROW EXECUTE FUNCTION ncip.fn_set_updated_at();

-- Same trigger for actors and sources
CREATE TRIGGER trg_actors_updated_at
    BEFORE UPDATE ON ncip.actors
    FOR EACH ROW EXECUTE FUNCTION ncip.fn_set_updated_at();

CREATE TRIGGER trg_sources_updated_at
    BEFORE UPDATE ON ncip.sources
    FOR EACH ROW EXECUTE FUNCTION ncip.fn_set_updated_at();

-- =============================================================================
-- END OF SCHEMA
-- =============================================================================
