-- NCIP Database Setup Script — dependency-safe order
-- Run this ONCE on a fresh ncip_db database

-- Extensions (skip if already installed)
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE SCHEMA IF NOT EXISTS ncip;
SET search_path TO ncip, public;

-- ============================================================
-- LOOKUP TABLES
-- ============================================================

CREATE TABLE IF NOT EXISTS ncip.incident_categories (
    category_id     SMALLSERIAL PRIMARY KEY,
    category_code   VARCHAR(50)  NOT NULL UNIQUE,
    category_name   VARCHAR(100) NOT NULL UNIQUE,
    category_group  VARCHAR(50)  NOT NULL,
    severity_weight NUMERIC(4,3) NOT NULL DEFAULT 0.500 CHECK (severity_weight BETWEEN 0.000 AND 1.000),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    description     TEXT,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

INSERT INTO ncip.incident_categories (category_code, category_name, category_group, severity_weight, description) VALUES
    ('BOKO_HARAM',       'Boko Haram',           'TERRORISM',     1.000, 'Attacks attributed to Boko Haram (JAS)'),
    ('ISWAP',            'ISWAP',                'TERRORISM',     1.000, 'Attacks attributed to ISWAP'),
    ('KIDNAPPING',       'Kidnapping',           'KIDNAPPING',    0.800, 'Abduction for ransom or coercion'),
    ('SCHOOL_ABDUCTION', 'School Abduction',     'KIDNAPPING',    0.900, 'Mass abduction of students'),
    ('BANDITRY',         'Banditry',             'BANDITRY',      0.700, 'Armed robbery and rural bandit attacks'),
    ('HIGHWAY_ATTACK',   'Highway Attack',       'BANDITRY',      0.650, 'Ambushes on road users and convoys'),
    ('CIVILIAN_ATTACK',  'Civilian Attack',      'ARMED_CLASH',   0.750, 'Direct attacks on civilian populations'),
    ('ARMED_CLASH',      'Armed Clash',          'ARMED_CLASH',   0.600, 'Clashes between armed groups'),
    ('INFRASTRUCTURE',   'Infrastructure Attack','INFRASTRUCTURE', 0.700, 'Attacks on pipelines, bridges, power lines')
ON CONFLICT (category_code) DO NOTHING;

CREATE TABLE IF NOT EXISTS ncip.victim_categories (
    victim_category_id SMALLSERIAL PRIMARY KEY,
    category_code  VARCHAR(50)  NOT NULL UNIQUE,
    category_name  VARCHAR(100) NOT NULL UNIQUE,
    description    TEXT,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

INSERT INTO ncip.victim_categories (category_code, category_name, description) VALUES
    ('CIVILIAN',       'Civilian',           'Non-combatant members of the public'),
    ('STUDENT',        'Student',            'School or university students'),
    ('SECURITY_FORCE', 'Security Force',     'Military, police, or paramilitary'),
    ('GOVERNMENT',     'Government Official','Elected or appointed government personnel'),
    ('HUMANITARIAN',   'Humanitarian Worker','NGO, UN, or aid staff'),
    ('RELIGIOUS',      'Religious Figure',   'Clerics or worshippers'),
    ('JOURNALIST',     'Journalist',         'Media and press personnel'),
    ('UNKNOWN',        'Unknown',            'Victim type not determined')
ON CONFLICT (category_code) DO NOTHING;

CREATE TABLE IF NOT EXISTS ncip.actors (
    actor_id        SERIAL      PRIMARY KEY,
    actor_code      VARCHAR(50) NOT NULL UNIQUE,
    actor_name      VARCHAR(150) NOT NULL,
    actor_type      VARCHAR(50) NOT NULL CHECK (actor_type IN ('ARMED_GROUP','SECURITY_FORCE','MILITIA','CRIMINAL_GANG','GOVERNMENT','UNKNOWN')),
    parent_actor_id INT         REFERENCES ncip.actors(actor_id) ON DELETE SET NULL,
    is_active       BOOLEAN     NOT NULL DEFAULT TRUE,
    notes           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO ncip.actors (actor_code, actor_name, actor_type, notes) VALUES
    ('BOKO_HARAM_JAS', 'Boko Haram (JAS)',                   'ARMED_GROUP',    'JAS faction'),
    ('ISWAP',          'Islamic State West Africa Province',  'ARMED_GROUP',    'Split from Boko Haram in 2016'),
    ('NIGERIAN_ARMY',  'Nigerian Army',                       'SECURITY_FORCE', NULL),
    ('NIGERIAN_POLICE','Nigeria Police Force',                'SECURITY_FORCE', NULL),
    ('CJTF',           'Civilian Joint Task Force',           'MILITIA',        'Vigilante group, North-East Nigeria'),
    ('BANDITS_NW',     'North-West Bandit Groups',            'CRIMINAL_GANG',  'Zamfara, Katsina, Sokoto bandits'),
    ('UNKNOWN_ACTOR',  'Unknown Actor',                       'UNKNOWN',        'Actor not identified')
ON CONFLICT (actor_code) DO NOTHING;

CREATE TABLE IF NOT EXISTS ncip.sources (
    source_id       SERIAL      PRIMARY KEY,
    source_code     VARCHAR(50) NOT NULL UNIQUE,
    source_name     VARCHAR(200) NOT NULL,
    source_type     VARCHAR(50) NOT NULL CHECK (source_type IN ('ACADEMIC','NGO','GOVERNMENT','MEDIA','INTERNATIONAL_ORG','CROWDSOURCED','UNKNOWN')),
    reliability_score SMALLINT  NOT NULL DEFAULT 3 CHECK (reliability_score BETWEEN 1 AND 5),
    reliability_label VARCHAR(20) NOT NULL DEFAULT 'MODERATE' CHECK (reliability_label IN ('UNVERIFIED','LOW','MODERATE','HIGH','CONFIRMED')),
    url             TEXT,
    notes           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO ncip.sources (source_code, source_name, source_type, reliability_score, reliability_label, url) VALUES
    ('ACLED',        'Armed Conflict Location & Event Data Project', 'ACADEMIC',         5, 'CONFIRMED', 'https://acleddata.com'),
    ('UNOSAT',       'UNOSAT / UNITAR Satellite Analysis',          'INTERNATIONAL_ORG',4, 'HIGH',      'https://unosat.org'),
    ('NIGERIA_SEC',  'Nigeria Security Tracker (CFR)',              'NGO',              4, 'HIGH',      'https://www.cfr.org/nigeria'),
    ('PREMIUM_TIMES','Premium Times Nigeria',                       'MEDIA',            3, 'MODERATE',  'https://www.premiumtimesng.com'),
    ('PUNCH_NG',     'Punch Newspapers Nigeria',                    'MEDIA',            3, 'MODERATE',  'https://punchng.com'),
    ('RELIEFWEB',    'ReliefWeb / OCHA',                            'INTERNATIONAL_ORG',4, 'HIGH',      'https://reliefweb.int'),
    ('VANGUARD_NG',  'Vanguard Nigeria',                            'MEDIA',            3, 'MODERATE',  'https://www.vanguardngr.com'),
    ('DAILY_TRUST',  'Daily Trust',                                 'MEDIA',            3, 'MODERATE',  'https://dailytrust.com'),
    ('THE_CABLE',    'The Cable Nigeria',                           'MEDIA',            3, 'MODERATE',  'https://www.thecable.ng'),
    ('GTD',          'Global Terrorism Database (START)',           'ACADEMIC',         4, 'HIGH',      'https://www.start.umd.edu/gtd'),
    ('MANUAL',       'Manual Entry / Field Report',                 'UNKNOWN',          2, 'LOW',       NULL)
ON CONFLICT (source_code) DO NOTHING;

-- ============================================================
-- BOUNDARIES TABLE (no FK dependencies — create first)
-- ============================================================

CREATE TABLE IF NOT EXISTS ncip.boundaries (
    boundary_id     SERIAL      PRIMARY KEY,
    admin_level     SMALLINT    NOT NULL CHECK (admin_level IN (1, 2)),
    boundary_name   VARCHAR(100) NOT NULL,
    parent_name     VARCHAR(100),
    geopolitical_zone VARCHAR(50) CHECK (geopolitical_zone IN ('NORTH_EAST','NORTH_WEST','NORTH_CENTRAL','SOUTH_EAST','SOUTH_SOUTH','SOUTH_WEST')),
    geom            GEOMETRY(MULTIPOLYGON, 4326) NOT NULL,
    area_km2        NUMERIC(12,4),
    centroid        GEOMETRY(POINT, 4326),
    boundary_source VARCHAR(100) NOT NULL DEFAULT 'GADM',
    boundary_version VARCHAR(20),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_boundary_name_level UNIQUE (boundary_name, admin_level, parent_name)
);

CREATE INDEX IF NOT EXISTS idx_boundaries_geom     ON ncip.boundaries USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_boundaries_centroid ON ncip.boundaries USING GIST (centroid);
CREATE INDEX IF NOT EXISTS idx_boundaries_level    ON ncip.boundaries (admin_level);
CREATE INDEX IF NOT EXISTS idx_boundaries_name     ON ncip.boundaries (boundary_name);
CREATE INDEX IF NOT EXISTS idx_boundaries_parent   ON ncip.boundaries (parent_name);

-- ============================================================
-- LOCATIONS TABLE (FK to boundaries — create after boundaries)
-- ============================================================

CREATE TABLE IF NOT EXISTS ncip.locations (
    location_id     SERIAL      PRIMARY KEY,
    place_name      VARCHAR(200),
    lga_name        VARCHAR(100) NOT NULL,
    state_name      VARCHAR(100) NOT NULL,
    geopolitical_zone VARCHAR(50) CHECK (geopolitical_zone IN ('NORTH_EAST','NORTH_WEST','NORTH_CENTRAL','SOUTH_EAST','SOUTH_SOUTH','SOUTH_WEST')),
    latitude        NUMERIC(10,7) NOT NULL CHECK (latitude  BETWEEN 3.0 AND 14.0),
    longitude       NUMERIC(10,7) NOT NULL CHECK (longitude BETWEEN 2.5 AND 15.0),
    geom            GEOMETRY(POINT, 4326) NOT NULL,
    boundary_lga_id INT          REFERENCES ncip.boundaries(boundary_id) ON DELETE SET NULL,
    location_precision VARCHAR(20) NOT NULL DEFAULT 'EXACT' CHECK (location_precision IN ('EXACT','APPROXIMATE','LGA_CENTROID','STATE_CENTROID','UNKNOWN')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_location_coords_lga UNIQUE (latitude, longitude, lga_name)
);

CREATE INDEX IF NOT EXISTS idx_locations_geom  ON ncip.locations USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_locations_state ON ncip.locations (state_name);
CREATE INDEX IF NOT EXISTS idx_locations_lga   ON ncip.locations (lga_name);
CREATE INDEX IF NOT EXISTS idx_locations_zone  ON ncip.locations (geopolitical_zone);

-- ============================================================
-- INCIDENTS TABLE (partitioned, FK to locations and sources)
-- ============================================================

CREATE TABLE IF NOT EXISTS ncip.incidents (
    incident_id     UUID        NOT NULL DEFAULT uuid_generate_v4(),
    external_id     VARCHAR(100),
    incident_date   DATE        NOT NULL CHECK (incident_date >= '2009-07-26'),
    incident_time   TIME,
    date_precision  VARCHAR(20) NOT NULL DEFAULT 'DAY' CHECK (date_precision IN ('DAY','WEEK','MONTH','YEAR','UNKNOWN')),
    category_id     SMALLINT    NOT NULL REFERENCES ncip.incident_categories(category_id),
    sub_type        VARCHAR(100),
    location_id     INT         NOT NULL REFERENCES ncip.locations(location_id),
    state_name      VARCHAR(100) NOT NULL,
    lga_name        VARCHAR(100) NOT NULL,
    geopolitical_zone VARCHAR(50),
    fatalities      SMALLINT    NOT NULL DEFAULT 0 CHECK (fatalities >= 0),
    injured         SMALLINT    NOT NULL DEFAULT 0 CHECK (injured >= 0),
    abducted_count  SMALLINT    NOT NULL DEFAULT 0 CHECK (abducted_count >= 0),
    abducted_released SMALLINT  NOT NULL DEFAULT 0 CHECK (abducted_released >= 0),
    abducted_escaped  SMALLINT  NOT NULL DEFAULT 0 CHECK (abducted_escaped >= 0),
    abducted_killed   SMALLINT  NOT NULL DEFAULT 0 CHECK (abducted_killed >= 0),
    description     TEXT,
    notes           TEXT,
    primary_source_id INT       NOT NULL REFERENCES ncip.sources(source_id),
    source_reliability SMALLINT NOT NULL DEFAULT 3 CHECK (source_reliability BETWEEN 1 AND 5),
    is_verified     BOOLEAN     NOT NULL DEFAULT FALSE,
    is_duplicate    BOOLEAN     NOT NULL DEFAULT FALSE,
    duplicate_of    UUID,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ingested_by     VARCHAR(100),
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    involves_school BOOLEAN     NOT NULL DEFAULT FALSE,
    involves_highway BOOLEAN    NOT NULL DEFAULT FALSE,
    involves_infrastructure BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (incident_id, incident_date)
) PARTITION BY RANGE (incident_date);

-- Year partitions 2009–2026 + future catch-all
CREATE TABLE IF NOT EXISTS ncip.incidents_2009 PARTITION OF ncip.incidents FOR VALUES FROM ('2009-01-01') TO ('2010-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2010 PARTITION OF ncip.incidents FOR VALUES FROM ('2010-01-01') TO ('2011-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2011 PARTITION OF ncip.incidents FOR VALUES FROM ('2011-01-01') TO ('2012-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2012 PARTITION OF ncip.incidents FOR VALUES FROM ('2012-01-01') TO ('2013-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2013 PARTITION OF ncip.incidents FOR VALUES FROM ('2013-01-01') TO ('2014-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2014 PARTITION OF ncip.incidents FOR VALUES FROM ('2014-01-01') TO ('2015-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2015 PARTITION OF ncip.incidents FOR VALUES FROM ('2015-01-01') TO ('2016-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2016 PARTITION OF ncip.incidents FOR VALUES FROM ('2016-01-01') TO ('2017-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2017 PARTITION OF ncip.incidents FOR VALUES FROM ('2017-01-01') TO ('2018-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2018 PARTITION OF ncip.incidents FOR VALUES FROM ('2018-01-01') TO ('2019-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2019 PARTITION OF ncip.incidents FOR VALUES FROM ('2019-01-01') TO ('2020-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2020 PARTITION OF ncip.incidents FOR VALUES FROM ('2020-01-01') TO ('2021-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2021 PARTITION OF ncip.incidents FOR VALUES FROM ('2021-01-01') TO ('2022-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2022 PARTITION OF ncip.incidents FOR VALUES FROM ('2022-01-01') TO ('2023-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2023 PARTITION OF ncip.incidents FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2024 PARTITION OF ncip.incidents FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2025 PARTITION OF ncip.incidents FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_2026 PARTITION OF ncip.incidents FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE IF NOT EXISTS ncip.incidents_future PARTITION OF ncip.incidents FOR VALUES FROM ('2027-01-01') TO (MAXVALUE);

-- Indexes on incidents
CREATE INDEX IF NOT EXISTS idx_incidents_date       ON ncip.incidents (incident_date);
CREATE INDEX IF NOT EXISTS idx_incidents_cat_date   ON ncip.incidents (category_id, incident_date);
CREATE INDEX IF NOT EXISTS idx_incidents_state      ON ncip.incidents (state_name, incident_date);
CREATE INDEX IF NOT EXISTS idx_incidents_lga        ON ncip.incidents (lga_name, incident_date);
CREATE INDEX IF NOT EXISTS idx_incidents_zone       ON ncip.incidents (geopolitical_zone, incident_date);
CREATE INDEX IF NOT EXISTS idx_incidents_reliability ON ncip.incidents (source_reliability);
CREATE INDEX IF NOT EXISTS idx_incidents_location   ON ncip.incidents (location_id);
CREATE INDEX IF NOT EXISTS idx_incidents_external   ON ncip.incidents (external_id) WHERE external_id IS NOT NULL;

-- ============================================================
-- JUNCTION TABLES
-- ============================================================

CREATE TABLE IF NOT EXISTS ncip.incident_actors (
    incident_id     UUID        NOT NULL,
    incident_date   DATE        NOT NULL,
    actor_id        INT         NOT NULL REFERENCES ncip.actors(actor_id),
    actor_role      VARCHAR(50) NOT NULL DEFAULT 'PERPETRATOR' CHECK (actor_role IN ('PERPETRATOR','TARGET','RESPONDING_FORCE','MEDIATOR','UNKNOWN')),
    notes           TEXT,
    PRIMARY KEY (incident_id, incident_date, actor_id),
    FOREIGN KEY (incident_id, incident_date) REFERENCES ncip.incidents(incident_id, incident_date) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ncip.incident_victims (
    incident_id     UUID        NOT NULL,
    incident_date   DATE        NOT NULL,
    victim_category_id SMALLINT NOT NULL REFERENCES ncip.victim_categories(victim_category_id),
    fatalities      SMALLINT    NOT NULL DEFAULT 0 CHECK (fatalities >= 0),
    injured         SMALLINT    NOT NULL DEFAULT 0 CHECK (injured >= 0),
    abducted        SMALLINT    NOT NULL DEFAULT 0 CHECK (abducted >= 0),
    notes           TEXT,
    PRIMARY KEY (incident_id, incident_date, victim_category_id),
    FOREIGN KEY (incident_id, incident_date) REFERENCES ncip.incidents(incident_id, incident_date) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ncip.incident_sources (
    incident_id     UUID        NOT NULL,
    incident_date   DATE        NOT NULL,
    source_id       INT         NOT NULL REFERENCES ncip.sources(source_id),
    source_url      TEXT,
    source_date     DATE,
    is_primary      BOOLEAN     NOT NULL DEFAULT FALSE,
    notes           TEXT,
    PRIMARY KEY (incident_id, incident_date, source_id),
    FOREIGN KEY (incident_id, incident_date) REFERENCES ncip.incidents(incident_id, incident_date) ON DELETE CASCADE
);

-- ============================================================
-- ANALYTICS CACHE + INGESTION LOG
-- ============================================================

CREATE TABLE IF NOT EXISTS ncip.analytics_cache (
    cache_id        SERIAL      PRIMARY KEY,
    cache_key       VARCHAR(255) NOT NULL UNIQUE,
    filter_params   JSONB       NOT NULL,
    result_data     JSONB       NOT NULL,
    row_count       INT         NOT NULL DEFAULT 0,
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ,
    is_valid        BOOLEAN     NOT NULL DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_cache_key   ON ncip.analytics_cache (cache_key);
CREATE INDEX IF NOT EXISTS idx_cache_valid ON ncip.analytics_cache (is_valid) WHERE is_valid = TRUE;

CREATE TABLE IF NOT EXISTS ncip.ingestion_log (
    log_id           SERIAL      PRIMARY KEY,
    run_id           UUID        NOT NULL DEFAULT uuid_generate_v4(),
    source_file      TEXT        NOT NULL,
    source_id        INT         REFERENCES ncip.sources(source_id),
    started_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at     TIMESTAMPTZ,
    status           VARCHAR(20) NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING','COMPLETED','FAILED','PARTIAL')),
    records_processed INT        NOT NULL DEFAULT 0,
    records_accepted  INT        NOT NULL DEFAULT 0,
    records_rejected  INT        NOT NULL DEFAULT 0,
    records_duplicate INT        NOT NULL DEFAULT 0,
    rejection_summary JSONB,
    error_message    TEXT,
    pipeline_version VARCHAR(50)
);

CREATE INDEX IF NOT EXISTS idx_ingestion_run     ON ncip.ingestion_log (run_id);
CREATE INDEX IF NOT EXISTS idx_ingestion_status  ON ncip.ingestion_log (status);
CREATE INDEX IF NOT EXISTS idx_ingestion_started ON ncip.ingestion_log (started_at DESC);

-- ============================================================
-- VIEWS
-- ============================================================

CREATE OR REPLACE VIEW ncip.v_incidents_full AS
SELECT
    i.incident_id, i.external_id, i.incident_date, i.incident_time, i.date_precision,
    c.category_code, c.category_name, c.category_group, c.severity_weight, i.sub_type,
    i.state_name, i.lga_name, i.geopolitical_zone,
    l.place_name, l.latitude, l.longitude, l.geom, l.location_precision,
    i.fatalities, i.injured, i.abducted_count, i.abducted_released,
    i.abducted_escaped, i.abducted_killed,
    s.source_code AS primary_source_code, s.source_name AS primary_source_name,
    i.source_reliability,
    i.is_verified, i.is_duplicate,
    i.involves_school, i.involves_highway, i.involves_infrastructure,
    i.description, i.notes, i.ingested_at, i.last_updated_at
FROM ncip.incidents           i
JOIN ncip.incident_categories c ON c.category_id = i.category_id
JOIN ncip.locations           l ON l.location_id = i.location_id
JOIN ncip.sources             s ON s.source_id   = i.primary_source_id
WHERE i.is_duplicate = FALSE;

CREATE OR REPLACE VIEW ncip.v_incidents_spatial AS
SELECT
    i.incident_id, i.incident_date, c.category_code, c.category_group,
    i.state_name, i.lga_name, i.geopolitical_zone,
    i.fatalities, i.abducted_count, i.source_reliability,
    l.geom, l.latitude, l.longitude, l.location_precision
FROM ncip.incidents           i
JOIN ncip.incident_categories c ON c.category_id = i.category_id
JOIN ncip.locations           l ON l.location_id = i.location_id
WHERE i.is_duplicate = FALSE;

-- ============================================================
-- DATABASE ROLES
-- ============================================================

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ncip_ingest')    THEN CREATE ROLE ncip_ingest    LOGIN; END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ncip_reader')    THEN CREATE ROLE ncip_reader    LOGIN; END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ncip_analytics') THEN CREATE ROLE ncip_analytics LOGIN; END IF;
END $$;

ALTER ROLE ncip_ingest    PASSWORD 'ingest_dev_password';
ALTER ROLE ncip_reader    PASSWORD 'reader_dev_password';
ALTER ROLE ncip_analytics PASSWORD 'analytics_dev_password';

GRANT USAGE ON SCHEMA ncip TO ncip_ingest, ncip_reader, ncip_analytics;
GRANT SELECT ON ALL TABLES IN SCHEMA ncip TO ncip_ingest, ncip_reader, ncip_analytics;
GRANT INSERT, UPDATE, DELETE ON ncip.incidents, ncip.incident_actors, ncip.incident_victims, ncip.incident_sources, ncip.locations, ncip.ingestion_log TO ncip_ingest;
GRANT INSERT, UPDATE, DELETE ON ncip.boundaries TO ncip_ingest;
GRANT INSERT, UPDATE, DELETE ON ncip.analytics_cache TO ncip_analytics;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ncip TO ncip_ingest, ncip_analytics;

-- ============================================================
-- UTILITY FUNCTIONS
-- ============================================================

CREATE OR REPLACE FUNCTION ncip.fn_invalidate_cache()
RETURNS VOID LANGUAGE SQL SECURITY DEFINER AS $$
    UPDATE ncip.analytics_cache SET is_valid = FALSE WHERE is_valid = TRUE;
$$;

CREATE OR REPLACE FUNCTION ncip.fn_set_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN NEW.last_updated_at := NOW(); RETURN NEW; END;
$$;

CREATE OR REPLACE TRIGGER trg_incidents_updated_at
    BEFORE UPDATE ON ncip.incidents
    FOR EACH ROW EXECUTE FUNCTION ncip.fn_set_updated_at();
