# Storage Module — Schema Reference

## File placement

| File | Purpose |
|------|---------|
| `src/storage/schema.sql` | Full DDL — run once to create all tables, indexes, views, functions, and roles |
| `scripts/init_db.sql` | Thin wrapper that calls schema.sql; used by Docker entrypoint and manual setup |

## Table inventory

| Table | Type | Writer | Notes |
|-------|------|--------|-------|
| `ncip.incident_categories` | Lookup | DBA / config | Seed data included; INSERT to add new categories |
| `ncip.victim_categories` | Lookup | DBA | Seed data included |
| `ncip.actors` | Reference | DBA / Ingestion | Self-referencing for faction hierarchies |
| `ncip.sources` | Reference | DBA / Ingestion | Reliability score 1–5 |
| `ncip.locations` | Spatial | Ingestion Pipeline | One row per unique coordinate+LGA pair |
| `ncip.boundaries` | Spatial | Geospatial Module | State (admin_level=1) and LGA (admin_level=2) polygons |
| `ncip.incidents` | Fact (partitioned) | Ingestion Pipeline | Partitioned by year 2009–present |
| `ncip.incident_actors` | Junction | Ingestion Pipeline | Many-to-many incidents ↔ actors |
| `ncip.incident_victims` | Junction | Ingestion Pipeline | Per-category casualty breakdown |
| `ncip.incident_sources` | Junction | Ingestion Pipeline | All corroborating sources per incident |
| `ncip.analytics_cache` | Cache | Analytics Engine | Invalidated on new ingestion |
| `ncip.ingestion_log` | Audit | Ingestion Pipeline | One row per file processed |

## Views

| View | Consumer |
|------|---------|
| `ncip.v_incidents_full` | Analytics Engine (primary read interface) |
| `ncip.v_incidents_spatial` | Geospatial Module (GeoPandas GeoDataFrame construction) |
| `ncip.v_lga_summary` | Dashboard choropleth, Analytics Engine hotspot ranking |

## Adding a new incident category

```sql
INSERT INTO ncip.incident_categories
    (category_code, category_name, category_group, severity_weight, description)
VALUES
    ('NEW_CODE', 'Display Name', 'ARMED_CLASH', 0.700, 'Description of new category');
```

No other schema change is required. Re-run the ingestion pipeline to classify new records.

## Adding a new annual partition

```sql
SELECT ncip.fn_add_year_partition(2027);
```

Schedule this each January via a cron job or database scheduler.

## Roles

| Role | Permissions |
|------|------------|
| `ncip_ingest` | Write: incidents, locations, boundaries, junction tables, ingestion_log |
| `ncip_reader` | Read-only: all tables and views (Dashboard, Export Module) |
| `ncip_analytics` | Read: all tables; Write: analytics_cache only |

Passwords are set via environment variables — never hardcoded.
