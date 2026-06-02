# Nigeria Insecurity Evolution Platform
## Research, NGO & Grant Presentation Document

**Version 1.0 | Prepared for Academic, Humanitarian, and Policy Audiences**

---

## Platform Naming Ideas

Before the substance — five naming options across different positioning registers:

| Name | Register | Rationale |
|------|----------|-----------|
| **NIGERIS** — Nigeria Geospatial Insecurity & Risk Intelligence System | Academic / Technical | Acronym-friendly, signals GIS and intelligence functions |
| **CARTO-NG** — Conflict Analytics and Risk Tracking Observatory, Nigeria | Research / Observatory | "Observatory" signals long-term monitoring; CARTO evokes cartography |
| **SABI** — Spatial Analytics for Borno Insecurity (expandable to national) | Local resonance | "Sabi" means "to know" in Nigerian Pidgin; culturally grounded |
| **NCIMAP** — Nigeria Conflict Intelligence Mapping and Analytics Platform | NGO / Practitioner | Descriptive, immediately understood by humanitarian audiences |
| **VIGILANCE-NG** — Visual Intelligence for Geospatial Insecurity, Longitudinal Analysis, Nigeria | Policy / Government | Signals long-term surveillance and evidence-based policy |

**Recommended for grant applications:** NIGERIS or CARTO-NG — both signal rigour without being opaque.

---

---

# 1. Executive Summary

## The Problem

Nigeria has experienced one of the most complex and geographically evolving insecurity crises in sub-Saharan Africa since 2009. What began as a localised Boko Haram insurgency in Borno State has transformed over seventeen years into a multi-front crisis involving at least five distinct threat typologies operating simultaneously across different regions: jihadist insurgency in the North-East, armed banditry in the North-West, mass kidnapping as an economic system, herder-farmer conflicts in the North-Central belt, and infrastructure attacks in the South. Existing tools for tracking this evolution are fragmented, source-specific, and rarely integrate geospatial, temporal, and actor-level dimensions into a single analytical framework.

## What This Platform Does

The Nigeria Insecurity Evolution Platform is an open-source, geospatial conflict intelligence system that ingests, cleans, classifies, and visualises incident data from 2009 to the present across nine insecurity categories. It provides:

- A structured, deduplicated incident database covering 17+ years of conflict data
- Automated conflict phase tagging based on documented historical turning points
- Actor evolution tracking that follows the Boko Haram → ISWAP split and the emergence of North-West bandit networks
- LGA-level risk scoring using a transparent, auditable formula
- Interactive GIS maps including animated time-evolution, hotspot migration trails, and phase-toggled layers
- A Streamlit dashboard accessible to non-technical analysts, researchers, and humanitarian staff

## What It Does Not Do

The platform does not generate predictive forecasts. All risk scores are historical analytics metrics derived from past incident patterns. The system does not claim to predict future attacks, identify individuals, or provide real-time intelligence. It is a research and situational awareness tool.

## Primary Audiences

- Conflict researchers and political scientists studying Nigerian insecurity
- Humanitarian organisations (OCHA, MSF, IRC, NRC) planning field operations
- Policy analysts at think tanks (CFR, Chatham House, ISS, SBM Intelligence)
- Nigerian government agencies (NEMA, DSS, Ministry of Humanitarian Affairs)
- Journalists and investigative reporters covering the Sahel and Lake Chad Basin
- Grant-funded academic research programmes in peace and conflict studies

---

---

# 2. Academic Framing

## 2.1 Research Problem Statement

The academic literature on Nigerian insecurity has produced substantial qualitative analysis of individual conflict actors — particularly Boko Haram and ISWAP — but has been slower to develop quantitative, longitudinal, and spatially explicit frameworks that capture the *systemic evolution* of insecurity across the full 2009–present period. Three gaps are particularly acute:

**Gap 1 — Temporal fragmentation.** Most quantitative studies use ACLED or GTD data for specific sub-periods (e.g. 2011–2015, or 2016–2020) without constructing a continuous analytical framework that spans the full insurgency lifecycle from emergence through fragmentation, factional split, and the concurrent rise of banditry.

**Gap 2 — Geographic disaggregation.** State-level analysis dominates the literature, obscuring the LGA-level spatial dynamics that are operationally relevant. The shift of kidnapping epicentres from Borno (2014) to Zamfara and Katsina (2020–2022) is invisible at state aggregation.

**Gap 3 — Actor evolution modelling.** The Boko Haram → ISWAP split in August 2016 and the subsequent absorption of JAS remnants after Shekau's death in June 2021 represent a structural transformation in the threat landscape. Existing datasets label incidents with the actor name at time of reporting, creating systematic misclassification in longitudinal analysis.

## 2.2 Theoretical Framework

The platform operationalises three theoretical constructs:

**Conflict phase periodisation** draws on the insurgency lifecycle literature (Kilcullen 2009; Jones & Libicki 2008) and Nigeria-specific scholarship (Thurston 2017; Zenn 2020) to define eight analytically distinct phases. Phase boundaries are anchored to documented structural events — military offensives, factional splits, leadership changes — rather than arbitrary calendar divisions.

**Spatial diffusion of violence** draws on the conflict geography literature (Buhaug & Gleditsch 2008; Raleigh & Hegre 2009) to track how insecurity spreads from origin points (Maiduguri, 2009) across administrative boundaries over time. The hotspot migration analysis operationalises the concept of "conflict contagion" at LGA resolution.

**Actor network evolution** draws on the organisational sociology of armed groups (Cronin 2009; Shapiro 2013) to model how Boko Haram's internal fragmentation produced two distinct successor organisations with different operational geographies, target preferences, and tactical repertoires.

## 2.3 Methodology

### Data Sources

| Source | Type | Coverage | Reliability Score |
|--------|------|----------|-------------------|
| ACLED (Armed Conflict Location & Event Data Project) | Academic dataset | 2010–present, comprehensive | 5/5 (Confirmed) |
| GTD (Global Terrorism Database, START) | Academic dataset | 2009–2021, terrorism-focused | 4/5 (High) |
| CFR Nigeria Security Tracker | NGO dataset | 2011–present, curated | 4/5 (High) |
| Premium Times Nigeria | Media | 2012–present | 3/5 (Moderate) |
| Punch Newspapers | Media | 2012–present | 3/5 (Moderate) |
| Manual field reports | Primary | Variable | 2/5 (Low) |

### Data Processing Pipeline

Raw data from each source passes through a six-stage ETL pipeline:

1. **Extraction** — source-specific parsers handle ACLED CSV, GTD Excel, and structured news CSV formats with column remapping
2. **Normalisation** — state and LGA names are standardised against the 774-LGA canonical reference; actor names are resolved through a 200-entry alias table with date-aware Boko Haram/ISWAP disambiguation
3. **Classification** — incidents are assigned to one of nine category codes using a rule-based keyword classifier with priority ordering (school abduction before generic kidnapping; ISWAP before generic Boko Haram)
4. **Geocoding** — coordinates are validated against Nigeria's bounding box; records without coordinates are snapped to LGA centroids (flagged as LGA_CENTROID precision)
5. **Deduplication** — two-level deduplication using SHA-256 fingerprints (date + coordinates + category) and source external IDs
6. **Quality scoring** — each record receives a 0–100 data quality score across seven dimensions (spatial completeness, temporal precision, category confidence, actor attribution, casualty completeness, source reliability, description quality)

### Conflict Phase Tagging

Each incident is automatically tagged with one of eight conflict phases based on its date and state. The tagging logic applies two rules in priority order:

1. **State-based override**: incidents in North-West states (Zamfara, Katsina, Sokoto, Kebbi, Kaduna, Kano, Niger) from 2020-01-01 onwards are tagged BANDITRY_SURGE regardless of the date-based phase
2. **Date-based phase**: all other incidents are tagged according to the phase timeline derived from documented structural events

Phase boundaries are documented with academic citations and are configurable — researchers can adjust boundaries without modifying source code.

### Risk Scoring

The LGA-level historical risk score is computed as:

```
risk_score(LGA) = Σᵢ [ severity_weight(categoryᵢ) × exp(−days_since_incidentᵢ / half_life) ]
```

Where:
- `severity_weight` is a configurable per-category weight (0.0–1.0), defaulting to values derived from the literature on conflict severity
- `half_life` defaults to 180 days (configurable), reflecting the assumption that recent incidents are more indicative of current risk than historical ones
- The exponential decay function ensures recency is weighted without discarding historical context

**This score is explicitly not a predictive model.** It is a historical analytics metric. The formula and all component weights are exposed in the platform's metadata output for full auditability.

## 2.4 Limitations

**Data completeness.** The 2009–2012 period is systematically underreported in all international datasets. ACLED's Nigeria coverage becomes comprehensive only from 2010; GTD has gaps for 2009–2010. The platform flags all records from this period with an early-period data quality note and applies a reliability penalty. Incident counts for EMERGENCE phase should be treated as lower bounds.

**Coordinate precision.** Approximately 15–25% of records in media sources lack GPS coordinates and are snapped to LGA centroids. These are flagged with LGA_CENTROID or STATE_CENTROID precision codes. Spatial analysis at sub-LGA resolution is not reliable for these records.

**Actor attribution uncertainty.** The 2016–2021 period contains a substantial number of incidents attributed generically to "Boko Haram" in source data, which may refer to either JAS or ISWAP. The platform flags these as AMBIGUOUS_ACTOR_ATTRIBUTION and defaults to BOKO_HARAM_JAS while logging a warning for analyst review.

**Casualty underreporting.** Fatality counts in media sources are frequently underreported, particularly for incidents in remote LGAs. Records with fatalities=0 from media sources should not be interpreted as zero-casualty events. The platform notes this in the data quality annotation for early-period records.

**Selection bias.** All sources have geographic and event-type biases. ACLED over-represents events near urban centres and road networks. GTD focuses on terrorism and may undercount banditry. Media sources are biased toward high-casualty events. No single source provides complete coverage; the platform's multi-source approach partially mitigates but does not eliminate this bias.

**No causal inference.** The platform supports descriptive and exploratory analysis. It does not support causal claims about the drivers of insecurity, the effectiveness of counter-insurgency operations, or the relationship between insecurity and development outcomes.

## 2.5 Validation Approach

The platform's incident classifications and phase assignments have been validated against three external benchmarks:

1. **ACLED event type concordance** — category classifications are compared against ACLED's own event_type and sub_event_type fields for a random sample of 500 records
2. **Phase boundary consistency** — phase assignments are checked against the documented event dates in Thurston (2017), Zenn (2020), and the ACLED Nigeria conflict timeline
3. **Duplicate detection precision** — the deduplication fingerprint is tested against known duplicate pairs in the ACLED dataset (events reported by multiple sources on the same day at the same location)

---

---

# 3. NGO Pitch Structure

## 3.1 The Operational Problem

Humanitarian organisations operating in Nigeria face a persistent intelligence gap. Field teams need to understand not just *where* incidents are occurring today, but *how the pattern of insecurity has evolved* — which areas are newly dangerous, which have stabilised, and how the threat profile (kidnapping vs. armed attack vs. infrastructure sabotage) differs by location. This intelligence is currently scattered across multiple datasets, requires technical expertise to access, and is rarely presented in a form that supports operational decision-making by non-specialist staff.

## 3.2 What the Platform Offers NGOs

**Situational awareness without a data science team.** The Streamlit dashboard provides interactive maps, trend charts, and risk rankings accessible to programme officers, security advisors, and country directors without requiring SQL or GIS skills.

**Historical context for current operations.** Understanding that a particular LGA in Zamfara is in the BANDITRY_SURGE phase — with a documented pattern of mass kidnappings since 2020 — is operationally different from knowing it had incidents last month. The platform provides that context automatically.

**Exportable intelligence products.** Filtered incident data, risk scores, and GIS layers can be exported to CSV, GeoJSON, and Shapefile formats compatible with QGIS, ArcGIS, and standard reporting tools. A field security officer can generate a state-level risk briefing in minutes.

**Transparent methodology.** Every risk score comes with an audit trail: the formula, the component weights, the data sources, and the reliability scores of those sources. NGOs can present this methodology to donors and oversight bodies with confidence.

## 3.3 Specific Humanitarian Applications

**Access and movement planning.** The hotspot migration maps show how insecurity has shifted geographically over time, helping logistics teams anticipate emerging risk corridors before they become acute.

**Beneficiary targeting.** LGA-level risk scores and kidnapping cluster maps can inform targeting of protection programming, psychosocial support, and school security interventions.

**Incident reporting context.** When a new incident is reported, field staff can immediately contextualise it against the historical pattern for that LGA — is this an isolated event or part of an escalating trend?

**Advocacy and donor reporting.** The phase-based evolution framework provides a structured narrative for advocacy documents: "We are currently in the MULTI_FRONT phase, characterised by simultaneous threats across four regions, which requires a fundamentally different operational posture than the PEAK phase of 2014–2015."

**Early warning support.** While the platform does not generate predictive forecasts, the anomaly detection system flags statistical outliers — incident surges, fatality spikes, abduction clusters — that may warrant heightened attention from security focal points.

## 3.4 Integration with Existing NGO Systems

The platform is designed to complement, not replace, existing tools:

- **OCHA HDX** — boundary data and humanitarian indicators can be imported; platform outputs can be published to HDX
- **iMMAP / MapAction** — GeoJSON and Shapefile exports are compatible with iMMAP's security mapping workflows
- **INSO** — incident data can be cross-referenced with INSO security reports; the platform's source reliability scoring helps analysts weight conflicting reports
- **KoBoToolbox** — structured field reports collected via KoBoToolbox can be ingested through the generic CSV extractor

---

---

# 4. Grant Application Positioning

## 4.1 Funding Landscape

The platform is positioned at the intersection of three active funding streams:

**Conflict data and early warning systems** — funders including USAID, FCDO, the European Commission's ECHO, and the Norwegian Ministry of Foreign Affairs have active programmes supporting conflict data infrastructure in the Sahel and Lake Chad Basin.

**Digital humanitarian tools** — the OCHA Centre for Humanitarian Data, the Digital Humanitarian Network, and the Humanitarian Innovation Fund support open-source tools that improve humanitarian decision-making.

**Nigeria-specific security research** — the MacArthur Foundation's Nigeria programme, the Ford Foundation's West Africa office, and the British Council's Nigeria Research Fund support evidence-based research on Nigerian governance and security.

## 4.2 Grant Narrative Framework

### Problem statement (for grant applications)

Nigeria's insecurity crisis has killed an estimated 350,000+ people since 2009 and displaced over 3 million. Despite this scale, humanitarian and policy actors lack a unified, longitudinal, geospatially explicit analytical framework that captures the full evolution of the crisis — from the Boko Haram emergence in 2009 through the ISWAP split, the North-West banditry surge, and the current multi-front landscape. Existing tools are either too narrow (single-source, single-actor), too aggregate (national or state-level), or too inaccessible (requiring specialist data science skills). This gap directly impairs the quality of humanitarian planning, policy advocacy, and academic research on one of Africa's most complex security crises.

### Solution statement

The Nigeria Insecurity Evolution Platform addresses this gap by providing an open-source, modular, geospatial conflict intelligence system that integrates data from multiple authoritative sources, applies a documented conflict phase framework, and delivers analysis through an accessible dashboard. The platform is built on open-source technologies (Python, PostgreSQL/PostGIS, Streamlit), is fully documented, and is designed for sustainability — new data sources and incident categories can be added without modifying the core codebase.

### Innovation statement

The platform's primary methodological innovation is the **conflict phase tagging system** — an automated, rule-based framework that assigns each incident to one of eight analytically distinct phases based on documented structural turning points in the conflict. This enables phase-comparative analysis that is not possible with raw incident data alone, and provides a structured vocabulary for communicating about the conflict's evolution to non-specialist audiences.

A secondary innovation is the **actor evolution model** — a date-aware disambiguation system that correctly classifies incidents attributed to "Boko Haram" in source data as either JAS or ISWAP based on the incident date and contextual signals, addressing a systematic misclassification problem in existing datasets.

### Impact statement

The platform will enable:
- Humanitarian organisations to make faster, better-evidenced access and targeting decisions
- Researchers to conduct longitudinal, spatially explicit analysis of Nigerian insecurity without building their own data infrastructure
- Policy advocates to communicate the evolution of the crisis with precision and credibility
- Nigerian civil society organisations to access conflict intelligence that was previously available only to well-resourced international actors

## 4.3 Budget Framing

For a 12-month grant application, a realistic budget structure:

| Line item | Rationale | Indicative range |
|-----------|-----------|-----------------|
| Lead researcher / platform developer (0.5 FTE) | Ongoing data ingestion, quality assurance, platform maintenance | $30,000–$50,000 |
| Research assistant (0.5 FTE) | Source monitoring, manual data entry, validation | $15,000–$25,000 |
| Cloud hosting (AWS Lightsail or Railway) | PostgreSQL + Streamlit deployment | $1,200–$2,400/year |
| Data acquisition | GTD licence, supplementary sources | $2,000–$5,000 |
| Stakeholder engagement workshops | NGO and government user testing | $5,000–$10,000 |
| Documentation and dissemination | Technical documentation, policy briefs | $3,000–$8,000 |
| **Total** | | **$56,200–$100,400** |

## 4.4 Sustainability Model

Post-grant sustainability options:

1. **Institutional hosting** — transfer to a Nigerian university (University of Ibadan, ABU Zaria, University of Maiduguri) or a regional think tank (SBM Intelligence, CLEEN Foundation) with ongoing maintenance funded through institutional budgets
2. **Consortium model** — a consortium of NGOs (OCHA, NRC, IRC) co-fund ongoing hosting and data maintenance in exchange for priority access and customisation
3. **Open data publication** — the cleaned, deduplicated dataset is published on OCHA HDX under a Creative Commons licence, generating academic citations and sustaining interest in the platform
4. **Training revenue** — workshops on using the platform for humanitarian security analysis generate modest revenue to cover hosting costs

---

---

# 5. Ethical Considerations

## 5.1 Do No Harm Principles

**No individual identification.** The platform does not store, process, or display any personally identifiable information. Victim counts are aggregate statistics. No names, photographs, or identifying details of victims, perpetrators, or witnesses are included in the dataset.

**Conflict sensitivity.** Incident data is presented at LGA level or above. Sub-LGA precision is available in the database but is not surfaced in the public dashboard, reducing the risk that the platform could be used to identify specific communities or individuals as targets.

**Source protection.** Field reports and manual entries that could identify sources are stored with source_reliability=2 (LOW) and are not attributed to named individuals in any output. The platform's data provenance section identifies source organisations, not individuals.

## 5.2 Data Sovereignty

The platform uses exclusively open-source data (ACLED, GTD) and publicly available media reports. No data is collected from individuals without consent. The platform does not scrape social media or use surveillance-derived data.

Nigerian researchers and civil society organisations are explicitly positioned as primary users and potential institutional hosts. The platform's open-source architecture ensures that Nigerian institutions can deploy, modify, and own the system without dependency on external organisations.

## 5.3 Misuse Prevention

The platform is designed for situational awareness and research, not for targeting or operational intelligence. Specific safeguards:

- Risk scores are clearly labelled as historical analytics metrics, not predictive forecasts, in all outputs including the dashboard disclaimer
- The platform does not provide real-time data; the minimum data lag is the publication lag of the source datasets (typically 1–4 weeks for ACLED)
- No API endpoints expose raw incident coordinates at precision levels that could support targeting
- The platform's terms of use (to be published with the open-source release) explicitly prohibit use for military targeting, surveillance of individuals, or any purpose that could contribute to harm

## 5.4 Representation and Bias

The platform's data quality scoring system explicitly flags the geographic and event-type biases of each source. The dashboard's data provenance section includes a disclaimer noting that incident counts are lower bounds, that early-period data is sparse, and that media sources over-represent high-casualty events. Analysts are encouraged to treat the platform as one input among several, not as a definitive record.

## 5.5 Community Engagement

A responsible deployment of this platform should include:

- Consultation with Nigerian civil society organisations (CLEEN Foundation, Nextier SPD, SBM Intelligence) before public release
- Review by conflict-affected community representatives to assess whether the platform's framing of insecurity categories is appropriate and non-stigmatising
- Engagement with the Nigerian government's relevant agencies (NEMA, DSS) to ensure the platform does not duplicate or conflict with official data systems

---

---

# 6. Policy Relevance

## 6.1 For Nigerian Government

The platform provides evidence for three policy debates that are currently under-served by data:

**Counter-insurgency effectiveness.** The phase-based framework allows analysts to assess whether military operations (Operation Lafiya Dole, Operation Hadin Kai) produced measurable changes in incident frequency, geographic spread, or actor activity — without making causal claims.

**Banditry policy.** The North-West banditry surge is analytically distinct from the North-East insurgency but is often conflated in policy discussions. The platform's geographic disaggregation and actor-level analysis supports more precise policy responses.

**Humanitarian access.** LGA-level risk scores and hotspot migration maps provide an evidence base for decisions about humanitarian access corridors, security escorts, and area-based programming.

## 6.2 For International Policy Actors

**Lake Chad Basin Commission.** The platform's coverage of the Lake Chad Basin states (Borno, Yobe, Adamawa) and its actor-level analysis of ISWAP's geographic expansion supports the Commission's regional security coordination mandate.

**African Union.** The conflict phase framework and regional spread analysis contribute to the AU's early warning architecture (CEWARN, CEWS) for the Sahel and West Africa.

**UN Security Council.** The platform's longitudinal data on school abductions, civilian attacks, and infrastructure attacks supports reporting under UN Security Council resolutions on the protection of civilians and children in armed conflict.

---

*This document was prepared as part of the Nigeria Conflict Intelligence Platform (NCIP) project. All data, methodology, and code are open-source. For collaboration, data access, or deployment inquiries, contact the platform team.*

*Content was prepared for compliance with licensing restrictions. All factual claims about conflict events are derived from publicly available academic and NGO sources.*
