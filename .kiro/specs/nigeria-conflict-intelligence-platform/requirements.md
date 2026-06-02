# Requirements Document

## Introduction

The Nigeria Conflict Intelligence Platform (NCIP) is a modular, geospatial conflict and insecurity intelligence system covering Nigeria from 2009 to present. The platform ingests, processes, stores, and visualises incident data across nine insecurity categories: Boko Haram activity, ISWAP activity, kidnappings, school abductions, banditry, highway attacks, civilian attacks, armed clashes, and infrastructure attacks.

The system is designed for conflict analysts, security researchers, policy makers, and humanitarian organisations who need structured, map-driven intelligence on insecurity patterns across Nigerian states and local government areas (LGAs). The platform is built exclusively on open-source technologies, is GIS-compatible, and is architected to support future machine learning integration without requiring a rebuild of existing components.

This document covers the Phase 1 MVP architecture requirements: folder structure, system architecture, data flow, module responsibilities, deployment strategy, and scalability considerations. No implementation code is produced at this phase.

---

## Glossary

- **NCIP**: Nigeria Conflict Intelligence Platform — the system described in this document.
- **Incident**: A discrete security event belonging to one of the nine insecurity categories, associated with a location, date, and descriptive metadata.
- **Insecurity Category**: One of nine defined event types: Boko Haram, ISWAP, Kidnappings, School Abductions, Banditry, Highway Attacks, Civilian Attacks, Armed Clashes, Infrastructure Attacks.
- **LGA**: Local Government Area — the second-level administrative division of Nigeria, used as the primary spatial unit for aggregation.
- **State**: A first-level administrative division of Nigeria (36 states + FCT).
- **GeoDataFrame**: A GeoPandas data structure that combines tabular data with geometry (point, polygon, or line) for spatial operations.
- **PostGIS**: A spatial extension for PostgreSQL that enables storage and querying of geographic objects.
- **Ingestion Pipeline**: The automated or semi-automated process that reads raw incident data from source files or APIs and loads it into the database.
- **Analytics Engine**: The module responsible for aggregating, filtering, and computing derived metrics from incident records.
- **Dashboard**: The Streamlit-based interactive web interface for visualising incident data and analytics.
- **QGIS**: An open-source desktop GIS application; the platform must export data in formats compatible with QGIS.
- **ML-Ready Layer**: A data access interface designed to expose clean, feature-engineered datasets for future machine learning models without modifying core modules.
- **Risk Score**: A derived, non-predictive metric computed from historical incident frequency, severity, and recency within a spatial unit. It is explicitly not a forecast.
- **Shapefile / GeoJSON**: Standard open geospatial vector formats used for boundary data and incident exports.
- **ETL**: Extract, Transform, Load — the data pipeline pattern used by the Ingestion Pipeline module.

---

## Requirements

---

### Requirement 1: Modular System Architecture

**User Story:** As a platform architect, I want the system to be composed of independent, loosely coupled modules, so that individual components can be updated, replaced, or extended without affecting the rest of the platform.

#### Acceptance Criteria

1. THE NCIP SHALL be organised into the following top-level modules: Data Ingestion, Data Storage, Analytics Engine, Geospatial Processing, Dashboard, and Export.
2. THE NCIP SHALL enforce module boundaries such that no module directly imports the source files, classes, or functions that are internal implementation details of another module; all cross-module communication SHALL occur through published function signatures, shared database schema, or versioned file contracts.
3. WHEN a new insecurity category is added, THE NCIP SHALL require changes to the Data Ingestion module and the database schema only; no mandatory changes to the Analytics Engine, Dashboard, or Export module source code SHALL be required.
4. WHEN a new insecurity category is added, THE NCIP SHALL correctly ingest, store, and surface records of that category through the Analytics Engine, Dashboard, and Export modules without any source code modification to those modules.
5. THE NCIP SHALL use Python as the primary implementation language for all backend modules and data workflows; non-Python components (e.g., PostgreSQL, Docker) are permitted for infrastructure only, and no business logic SHALL be implemented outside Python.
6. THE NCIP SHALL use only technologies licensed under OSI-approved open-source licences across all components.

---

### Requirement 2: Folder Structure

**User Story:** As a developer, I want a well-defined, production-oriented folder structure, so that contributors can locate, add, and maintain code without ambiguity.

#### Acceptance Criteria

1. THE NCIP SHALL organise source code under a root project directory with the following top-level folders: `data/`, `src/`, `config/`, `tests/`, `docs/`, and `scripts/`.
2. THE `src/` directory SHALL contain one sub-package per module: `ingestion/`, `storage/`, `analytics/`, `geospatial/`, `dashboard/`, `export/`, and `ml_layer/`.
3. THE `data/` directory SHALL contain the following sub-folders: `raw/`, `processed/`, `boundaries/`, and `exports/`.
4. THE `config/` directory SHALL contain environment-specific configuration files for database connections, file paths, and category definitions.
5. THE `config/` directory SHALL NOT contain secrets or credentials under any circumstances, including local development environments; all credentials SHALL be managed exclusively through environment variables.
6. THE `tests/` directory SHALL contain the following sub-folders, one per module: `ingestion/`, `storage/`, `analytics/`, `geospatial/`, `dashboard/`, `export/`, and `ml_layer/`.
7. THE `scripts/` directory SHALL contain utility scripts for database initialisation, boundary data loading, and batch ingestion runs; each script SHALL be executable as a standalone process (i.e., invocable directly from the command line without importing other scripts as dependencies).
8. THE NCIP SHALL include a `requirements.txt` or `pyproject.toml` at the project root listing all Python dependencies with pinned versions, and a `README.md` at the project root describing how to install dependencies, initialise the database, and run the dashboard.

---

### Requirement 3: Data Ingestion Pipeline

**User Story:** As a data engineer, I want a structured ingestion pipeline, so that raw incident data from CSV, Excel, or JSON sources can be reliably loaded into the database with consistent schema validation.

#### Acceptance Criteria

1. THE Ingestion Pipeline SHALL accept input files in CSV, Excel (.xlsx), and GeoJSON formats.
2. WHEN an input file is provided, THE Ingestion Pipeline SHALL validate that each record contains at minimum: an incident date in ISO 8601 format (YYYY-MM-DD), a latitude/longitude coordinate pair (each as a decimal number) or a non-empty LGA name string, and an insecurity category value from the defined category list.
3. IF a record is missing a required field, THEN THE Ingestion Pipeline SHALL log the record as rejected with a descriptive reason and SHALL continue processing remaining records without halting the pipeline.
4. WHEN an insecurity category value in an input record does not match the defined category list, THE Ingestion Pipeline SHALL reject the record, log the unrecognised value, and continue processing remaining records.
5. THE Ingestion Pipeline SHALL deduplicate records both within the input file and against existing database records, using a combination of incident date, coordinates (rounded to 4 decimal places), and insecurity category; duplicate records SHALL be logged and excluded from the write operation.
6. WHEN ingestion completes, THE Ingestion Pipeline SHALL produce a summary report containing: total records processed, total records accepted, total records rejected, and rejection reasons grouped by the following types: missing field, unrecognised category, duplicate record, and parse error.
7. THE Ingestion Pipeline SHALL support both batch file ingestion and incremental append ingestion without requiring a full reload of existing data.
8. IF an input file cannot be opened or parsed (e.g., corrupt file, unsupported encoding), THEN THE Ingestion Pipeline SHALL log the file-level error with the file path and reason, skip that file entirely, and continue processing any remaining queued files.

---

### Requirement 4: Data Storage — PostgreSQL/PostGIS Schema

**User Story:** As a data engineer, I want a PostGIS-enabled PostgreSQL database schema, so that incident records are stored with spatial geometry and can be queried efficiently by location, time, and category.

#### Acceptance Criteria

1. THE Storage Module SHALL use PostgreSQL with the PostGIS extension as the primary data store for all incident records.
2. THE Storage Module SHALL define an `incidents` table with the following columns, all NOT NULL unless noted: a unique incident ID (primary key), incident date (DATE), insecurity category (VARCHAR(100)), latitude (NUMERIC), longitude (NUMERIC), state name (VARCHAR(100)), LGA name (VARCHAR(100)), a PostGIS geometry column (POINT, SRID 4326), a free-text description field (TEXT, nullable), a data source field (VARCHAR(255)), and an ingestion timestamp (TIMESTAMPTZ).
3. THE Storage Module SHALL define a `boundaries` table containing polygon geometries for all 36 Nigerian states and the FCT, and all 774 LGAs, stored as PostGIS MULTIPOLYGON geometries (SRID 4326), sourced from open administrative boundary datasets.
4. THE Storage Module SHALL define indexes on the `incidents` table for: incident date, insecurity category, state name, LGA name, and the geometry column (using a GiST spatial index).
5. WHEN a spatial query is executed against the `incidents` table using a boundary polygon from the `boundaries` table, THE Storage Module SHALL return all incident records whose geometry falls within that polygon.
6. THE Storage Module SHALL expose a data access layer of Python functions that other modules use to query the database using parameterised queries; no other module SHALL construct raw SQL strings independently, and all query parameters SHALL be passed as bound parameters to prevent SQL injection.
7. WHEN the data access layer receives a duplicate incident ID or a record with a NULL or invalid geometry, THE Storage Module SHALL reject the record, log the rejection reason, and return an error indication to the caller without raising an unhandled exception.

---

### Requirement 5: Geospatial Processing Module

**User Story:** As a GIS analyst, I want a geospatial processing module, so that incident point data can be spatially joined to administrative boundaries, aggregated by LGA or state, and exported in GIS-compatible formats.

#### Acceptance Criteria

1. THE Geospatial Module SHALL perform spatial joins between incident point geometries and Nigerian LGA/state boundary polygons using GeoPandas.
2. WHEN a spatial join is requested, THE Geospatial Module SHALL assign each incident the LGA and state whose polygon contains the incident's coordinate; an incident SHALL be considered spatially matched only when it is successfully assigned to both an LGA and a state.
3. WHEN a spatial aggregation is requested for a given time range and insecurity category filter, THE Geospatial Module SHALL compute incident counts grouped by LGA and by state; WHEN the filter produces zero matching incidents, THE Geospatial Module SHALL return an empty GeoDataFrame with the correct schema rather than raising an error.
4. THE Geospatial Module SHALL produce choropleth-ready GeoDataFrames where each polygon feature carries aggregated incident count and incident density (incidents per 1,000 km², where polygon area is derived from the boundary geometry).
5. THE Geospatial Module SHALL export incident data to GeoJSON (RFC 7946 compliant) and Shapefile (ESRI Shapefile format with .shp, .shx, .dbf, and .prj components) formats; exported files SHALL be openable in QGIS 3.x without coordinate reference system errors.
6. IF a coordinate falls outside all defined Nigerian LGA boundaries, THEN THE Geospatial Module SHALL flag the incident as spatially unmatched and write it to a separate GeoJSON file named `unmatched_incidents_{timestamp}.geojson` in the `data/exports/` directory.

---

### Requirement 6: Analytics Engine

**User Story:** As a conflict analyst, I want an analytics engine, so that I can compute incident trends, hotspot rankings, and category breakdowns across time periods and geographic units without writing custom queries.

#### Acceptance Criteria

1. THE Analytics Engine SHALL compute incident counts grouped by any combination of the following dimensions: insecurity category, state, LGA, month, and year; WHEN a filter combination produces zero matching incidents, THE Analytics Engine SHALL return an empty Pandas DataFrame with the correct column schema rather than raising an error.
2. THE Analytics Engine SHALL compute a monthly time-series of incident counts for each insecurity category across the full 2009–present date range.
3. THE Analytics Engine SHALL identify the top N states and top N LGAs by incident count for a given time range and category filter, where N is a configurable integer parameter bounded to 1–37 for states and 1–774 for LGAs; WHEN N exceeds the number of available entities with non-zero incident counts, THE Analytics Engine SHALL return all available entities without error.
4. THE Analytics Engine SHALL compute a non-predictive Risk Score for each LGA, defined as a weighted sum of: incident frequency (count), recency (exponential decay over time with a configurable half-life defaulting to 180 days), and category severity weight (a configurable float in the range [0.0, 1.0] per category, defaulting to equal weights); the Risk Score SHALL be clearly labelled as a historical analytics metric, not a forecast.
5. WHEN the Analytics Engine computes a Risk Score, THE Analytics Engine SHALL attach the component weights, half-life value, and formula description to the output as metadata; IF attaching the metadata fails, THE Analytics Engine SHALL still return the computed Risk Score values without raising an error.
6. THE Analytics Engine SHALL return results as Pandas DataFrames or GeoDataFrames to allow downstream modules to consume outputs without re-querying the database.
7. THE Analytics Engine SHALL complete aggregation queries over the full 2009–present dataset within 10 seconds on a single-node deployment with the defined PostGIS indexes in place.

---

### Requirement 7: Dashboard — Streamlit Interface

**User Story:** As a security analyst, I want an interactive web dashboard, so that I can explore incident data through maps, charts, and filters without requiring GIS software or programming skills.

#### Acceptance Criteria

1. THE Dashboard SHALL be implemented using Streamlit and SHALL run as a standalone web application accessible via a browser.
2. THE Dashboard SHALL provide filter controls for: date range (start date, end date), insecurity category (multi-select), state (multi-select), and LGA (multi-select showing all LGAs when no state is selected, and filtered to LGAs within selected states when one or more states are selected).
3. WHEN filters are applied, THE Dashboard SHALL update all displayed visualisations within 5 seconds for datasets up to 50,000 incident records.
4. THE Dashboard SHALL display an interactive choropleth map showing total incident count per geographic unit (LGA or state), rendered using Folium or Plotly with PostGIS-sourced boundary geometries.
5. THE Dashboard SHALL display a time-series line chart showing monthly incident counts per selected insecurity category.
6. THE Dashboard SHALL display a ranked bar chart of the top 10 states or LGAs by incident count for the active filter selection.
7. THE Dashboard SHALL display a summary statistics panel showing: total incidents in view, date range of data, breakdown by insecurity category, and the computed Risk Score for selected LGAs; WHEN no LGA is selected, THE Dashboard SHALL display aggregate Risk Score information for all LGAs in the active filter.
8. WHEN active filters produce zero matching incidents, THE Dashboard SHALL display a visible text message reading "No data for selected filters" and SHALL NOT render empty or broken chart components.
9. WHEN the dashboard is in an initial data loading state, THE Dashboard SHALL NOT display the "No data for selected filters" message; it SHALL display a loading indicator instead.
10. THE Dashboard SHALL include a data provenance section identifying the data sources, date of last ingestion, and a disclaimer stating that Risk Scores are historical analytics metrics and not predictive forecasts.

---

### Requirement 8: Export Module

**User Story:** As a GIS analyst or researcher, I want to export filtered incident data and analytics outputs, so that I can use them in QGIS, share them with colleagues, or feed them into external tools.

#### Acceptance Criteria

1. THE Export Module SHALL support export of filtered incident records to: CSV, GeoJSON, and Shapefile formats.
2. THE Export Module SHALL support export of aggregated LGA/state analytics outputs to: CSV and GeoJSON formats.
3. WHEN an export is requested for up to 100,000 records, THE Export Module SHALL apply the active filters (date range, category, state, LGA) before writing the output file.
4. THE Export Module SHALL name output files using the convention: `{export_type}_{category|"all"}_{start_date|"all"}_{end_date|"all"}_{ISO8601_timestamp}.{ext}` (e.g., `incidents_banditry_2023-01-01_2023-12-31_20240115T143000.csv`); WHEN a filter dimension is not set, the token `all` SHALL be used for that dimension.
5. THE Export Module SHALL write all output files to the `data/exports/` directory.
6. WHEN a Shapefile export is produced, THE Export Module SHALL include a companion `.prj` file specifying the WGS84 (EPSG:4326) coordinate reference system.
7. WHEN an export is requested but the active filters produce zero matching records, THE Export Module SHALL NOT produce an output file and SHALL return an error indication to the caller describing that no records matched the filter.
8. WHEN a file write operation fails (e.g., insufficient disk space, permission denied), THE Export Module SHALL NOT produce a partial output file, SHALL delete any partially written file, and SHALL return an error indication to the caller with the failure reason.

---

### Requirement 9: ML-Ready Data Layer

**User Story:** As a data scientist, I want a dedicated ML-ready data access layer, so that I can retrieve clean, feature-engineered datasets for model training without modifying the core analytics or storage modules.

#### Acceptance Criteria

1. THE ML Layer SHALL expose a set of Python functions that return feature matrices as Pandas DataFrames, with each row representing one spatial-temporal unit (LGA × month).
2. THE ML Layer SHALL include the following features per spatial-temporal unit: incident counts per category, rolling 3-month and 6-month incident counts per category, LGA area in km² (derived from boundary geometry), incident density (total incidents divided by LGA area in km²), and month and year as separate integer columns.
3. THE ML Layer SHALL NOT perform model training, inference, or prediction; it SHALL only prepare and return data.
4. WHEN the ML Layer is called, THE ML Layer SHALL return a DataFrame with no missing values in numeric feature columns; count-based features SHALL be filled with zero for LGA × month combinations with no recorded incidents; non-count numeric features (e.g., LGA area) SHALL be filled with zero only when the source value is genuinely unavailable, and the fill SHALL be documented in the column metadata.
5. THE ML Layer SHALL be importable as a standalone Python module without requiring the Dashboard or Export modules to be initialised.
6. WHEN the ML Layer is called and the underlying data source (database or processed file) is unavailable, THE ML Layer SHALL raise a descriptive exception identifying the unavailable source and SHALL NOT return a silently empty or partially populated DataFrame.

---

### Requirement 10: System Architecture — Data Flow

**User Story:** As a platform architect, I want a clearly defined data flow between modules, so that the system's end-to-end processing path is unambiguous and each module's inputs and outputs are documented.

#### Acceptance Criteria

1. THE NCIP data flow SHALL follow this sequence: Raw Source Files → Ingestion Pipeline → PostgreSQL/PostGIS Database → [Analytics Engine, Geospatial Module, and ML Layer operating in parallel] → [Dashboard and Export Module operating in parallel].
2. THE Ingestion Pipeline SHALL be the only module that writes to the `incidents` table; all other modules SHALL have read-only access to that table.
3. THE Geospatial Module SHALL be the only module that writes to the `boundaries` table; all other modules SHALL have read-only access to that table.
4. THE Analytics Engine SHALL read from the database via the Storage Module's data access layer and SHALL NOT modify the `incidents` or `boundaries` tables; any computed results SHALL be returned to the caller or written to a dedicated cache store only.
5. THE Dashboard SHALL consume data exclusively from the data access interfaces exposed by the Analytics Engine and Geospatial Module; it SHALL NOT query the database directly.
6. THE Export Module SHALL consume data from the data access interfaces exposed by the Analytics Engine and Geospatial Module; it SHALL NOT query the database directly.
7. WHEN any module other than the Ingestion Pipeline attempts a write operation against the `incidents` table, or any module other than the Geospatial Module attempts a write operation against the `boundaries` table, THE NCIP SHALL reject the operation and log the violation with the originating module name.

---

### Requirement 11: Deployment Strategy

**User Story:** As a DevOps engineer, I want a recommended deployment strategy, so that the platform can be run reliably in a single-node development environment and scaled to a multi-node production environment without architectural changes.

#### Acceptance Criteria

1. THE NCIP SHALL support a single-node deployment using Docker Compose, with separate containers for: the PostgreSQL/PostGIS database, the Streamlit dashboard application, and an optional pgAdmin container for database administration.
2. THE NCIP SHALL provide a `docker-compose.yml` file at the project root that defines all service configurations, volume mounts for persistent database storage, and environment variable references for credentials.
3. WHERE a production deployment is configured, THE NCIP SHALL support serving the Streamlit application behind a reverse proxy (Nginx or Caddy) with HTTPS termination on port 443.
4. THE NCIP SHALL store all environment-specific configuration (database host, port, credentials, file paths) in environment variables loaded from a `.env` file; the `.env` file SHALL be listed in `.gitignore` and SHALL NOT be committed to version control.
5. THE NCIP SHALL include a `.env.example` file at the project root containing all required environment variable names with placeholder values and a one-line description for each variable.
6. WHERE horizontal scaling is required, THE NCIP SHALL support running multiple Streamlit application instances behind a load balancer, with the PostgreSQL/PostGIS database as the shared state layer; single-node deployments are not required to include load balancing infrastructure.
7. THE NCIP SHALL include a `Dockerfile` for the application container that installs all Python dependencies from the pinned `requirements.txt` and exposes port 8501 as the container's application port.
8. THE `docker-compose.yml` SHALL define a health check on the PostgreSQL container and SHALL configure the Streamlit application container to start only after the PostgreSQL health check passes.

---

### Requirement 12: Scalability Considerations

**User Story:** As a platform architect, I want the system to be designed for scalability, so that it can handle growing data volumes, additional insecurity categories, and future ML workloads without requiring a full rebuild.

#### Acceptance Criteria

1. THE Storage Module SHALL use table partitioning on the `incidents` table by year such that aggregation queries filtering by date range complete within 30 seconds on a single-node deployment when the table contains more than 500,000 records.
2. THE Analytics Engine SHALL support a caching strategy where pre-computed aggregations for common filter combinations are stored and invalidated when new data is ingested; the caching mechanism SHALL be configurable and disableable without modifying Analytics Engine source code.
3. WHEN the dataset exceeds 500,000 records, THE Analytics Engine SHALL complete standard aggregation queries (defined as queries filtering by any combination of category, date range, and geographic region) within 30 seconds on a single-node deployment with partitioning and caching in place.
4. THE NCIP SHALL be designed so that the ML Layer can be extended to connect to an external model-serving endpoint by changing a configuration parameter only, without modifying the Analytics Engine or Dashboard module source code.
5. THE NCIP SHALL support the addition of new insecurity categories by updating only the category definition configuration file and re-running the ingestion pipeline; WHEN a new category is added and data is ingested, records of that category SHALL be correctly classified, stored, and returned by the Analytics Engine, Dashboard, and Export modules without any source code modification to those modules.
6. THE Geospatial Module SHALL be designed to support sub-LGA spatial resolution (ward level) by replacing or supplementing the boundary dataset only; WHEN a ward-level boundary dataset is loaded, spatial queries SHALL return ward-level geometries without any source code modification to the Analytics Engine or Dashboard modules.
