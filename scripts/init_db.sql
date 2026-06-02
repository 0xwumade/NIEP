-- =============================================================================
-- NCIP Database Initialisation Script
-- Run this once against a fresh PostgreSQL 14+ instance with PostGIS installed.
-- Usage:
--   psql -U postgres -d ncip_db -f scripts/init_db.sql
-- Or via Docker:
--   docker exec -i ncip_postgres psql -U $POSTGRES_USER -d $POSTGRES_DB -f /docker-entrypoint-initdb.d/init_db.sql
-- =============================================================================

\echo '==> Creating NCIP database schema...'
\i src/storage/schema.sql
\echo '==> Schema created successfully.'
\echo '==> Run scripts/load_boundaries.py next to load Nigerian boundary data.'
