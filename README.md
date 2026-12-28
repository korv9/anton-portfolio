# Anton Ernstsson

**Data Engineering, Machine Learning & Interactive Data Products.**

I build data pipelines, machine learning applications and interactive tools that make complex datasets accessible.

This repository contains my personal portfolio, jobBricks, the data platform behind it and an interactive demonstration of my historical document processing library.

[Portfolio](https://antonernstsson.com) · [jobBricks](https://antonernstsson.com/#jobbricks) · [Data Platform](https://antonernstsson.com/#platform) · [HTR Tables](https://antonernstsson.com/#htr-tables)

![Portfolio overview showing the homepage, jobBricks and Data Platform](docs/figures/readme/01-portfolio-overview.png)

# jobBricks

**Explore the Swedish tech job market through connected data.**

jobBricks brings together job advertisements, company career pages, employer financials and public IT contracts in one interactive application.

- [**Discover**](#discover) vacancies across job boards and company career pages.
- [**Explore**](#explore) jobs, employers and contracts through an interactive map.
- [**Match**](#match) vacancies against your CV and technology stack.
- [**Filter**](#filter) opportunities by occupation, experience, location and skills.
- [**Research**](#research) employers, financial performance and hiring history.
- [**Investigate**](#investigate) public IT contracts and potential hiring signals.
- [**Track**](#track) saved jobs, applications and deadlines.

[Open jobBricks](https://antonernstsson.com/#jobbricks)

![jobBricks interactive brick map grouped by role family](docs/figures/readme/02-jobbricks-hero.png)

## Discover

Search Swedish Data and IT vacancies collected from multiple independent sources, including employer career pages.

Advertisements are consolidated into a single searchable catalogue, with links back to their original sources.

![Expanded Data Engineer vacancy with employer profile, technologies and application details](docs/figures/readme/03-job-discovery.png)

- Discover newly published vacancies.
- Find jobs added since your last visit.
- Explore opportunities outside traditional job boards.
- Identify graduate and early-career positions.
- Access original advertisements and application pages.

[Browse vacancies](https://antonernstsson.com/#jobbricks?tab=ads&view=list)

## Explore

Navigate the job market through an interactive map where individual bricks represent vacancies, employers or public contracts.

Zoom, regroup and select individual entries to explore the underlying data.

![Animated demonstration of jobBricks bricks reorganising across role family, employer industry and seniority](docs/figures/readme/04-interactive-brick-map.gif)

Group and compare results by:

- Occupation and seniority.
- Employer and industry.
- Employer type.
- Location.
- Public contracts.
- Technology match.

The visualisation supports desktop and mobile interaction, including zoom and touch navigation.

[Explore the map](https://antonernstsson.com/#jobbricks?tab=ads&view=map)

## Match

Build a personal technology stack or upload a CV to identify relevant opportunities.

Compare your skills with the technologies and qualifications mentioned in each advertisement.

![Technology stack matching view showing matched and missing skills for a synthetic Data Engineering profile](docs/figures/readme/05-cv-matching.png)

- Extract competencies from PDF and text-based CVs.
- Build and edit your technology profile.
- Compare your skills with job requirements.
- Identify required and preferred technologies.
- Understand which skills contribute to a match.
- Explore technology demand across occupations and locations.

CV files are parsed in the browser. Account-based storage of extracted CV information is optional.

[Profile and matching](https://antonernstsson.com/#jobbricks?tab=profile)

## Filter

Combine occupational, geographical and technical requirements to narrow the search.

![Multi-filter jobBricks search combining Data Engineering, Stockholm, Python and SQL](docs/figures/readme/06-filters.png)

| Filter | Examples |
|---|---|
| Occupation | Data Engineering, AI, Software Development |
| Technology | Python, SQL, Azure, Databricks |
| Experience | Graduate, Junior, Mid, Senior |
| Location | County, municipality, nationwide |
| Work arrangement | Remote, hybrid, on-site |
| Recruitment | Direct employer, intermediary |
| Requirements | Mandatory or preferred skills |
| Publication | Recently published, new since last visit |

Combine multiple occupations and technologies, switch between map and list views, and share filtered searches through URLs.

## Research

Explore the organisations behind job advertisements using connected company and recruitment data.

![Employer intelligence view showing organisations grouped by hiring status and recruitment activity](docs/figures/readme/07-employer-intelligence.png)

- Explore current and historical recruitment activity.
- Inspect company revenue and financial results.
- Track reported employee counts over time.
- Explore industry classifications.
- Identify consulting and recruitment companies.
- Investigate internal technology teams and consultancy signals.
- Explore industry-level redundancy notices.
- Discover public contracts awarded to individual employers.

Company information is linked through Swedish organisation numbers where sufficient matching evidence is available.

[Explore employers](https://antonernstsson.com/#jobbricks?tab=employers)

## Investigate

Explore potential recruitment signals using public procurement awards, company career pages and historical hiring activity.

![Upcoming opportunities and public procurement signals view](docs/figures/readme/08-public-procurement.png)

- Discover recently awarded public IT contracts.
- Identify suppliers working with public-sector organisations.
- Explore contract values and associated technologies.
- Connect contract awards with related vacancies.
- Investigate historical recruitment patterns.
- Monitor employers of interest.

Contract awards and historical hiring activity provide exploratory signals. Their predictive value for future recruitment remains uncertain.

[Explore upcoming opportunities](https://antonernstsson.com/#jobbricks?tab=upcoming)

## Track

Organize your job search and maintain a personal collection of opportunities.

![Personal job search profile and in-browser CV matching interface](docs/figures/readme/09-personal-job-search.png)

- Save interesting vacancies.
- Track submitted applications.
- Organize closed vacancies.
- Add personal notes.
- Save search preferences.
- Export application deadlines to your calendar.
- Synchronize saved jobs and preferences across devices.

Explore the application as a guest or sign in with Google to synchronize your account.

# Data Platform

**From independent data sources to continuously updated data products.**

The platform behind jobBricks collects, transforms and publishes Swedish labour-market data through an automated Medallion architecture built with Python, DuckDB, dbt and GitHub Actions.

- [**Collect**](#collect) vacancies, company information and public procurement data.
- [**Transform**](#transform) raw source data through Bronze, Silver and Gold layers.
- [**Connect**](#connect) employers, vacancies, financial reports and contracts.
- [**Extract**](#extract) structured information from unstructured text using NLP.
- [**Validate**](#validate) datasets through automated quality checks.
- [**Monitor**](#monitor) pipeline runs, source coverage and data lineage.
- [**Publish**](#publish) versioned datasets through automated delivery pipelines.

[Open Data Platform](https://antonernstsson.com/#platform)

![Data Platform overview showing catalog snapshot, freshness status and dbt test summary](docs/figures/readme/10-data-platform-hero.png)

## Collect

Collect data from public APIs, company career pages, government registers and European procurement services.

![Data Platform sources view showing operational health, execution status and job counts](docs/figures/readme/11-data-sources.png)

| Source | Data |
|---|---|
| Arbetsförmedlingen JobStream | Advertisement updates and lifecycle events |
| Arbetsförmedlingen JobSearch | Vacancy collection and reconciliation |
| JobAd Links | External job advertisements |
| JSearch | Additional job listings |
| Company career boards | Direct employer vacancies |
| SCB | Company and industry information |
| Bolagsverket | Company registrations and annual reports |
| Arbetsförmedlingen Varsel | Industry-level redundancy notices |
| EU TED and eForms | Public procurement awards and suppliers |

Core vacancy processing is scheduled every four hours. Secondary enrichment workflows run on separate schedules, with source-specific collection and recovery policies.

[Data sources](https://antonernstsson.com/#platform?view=sources) · [Pipeline documentation](docs/platform/pipeline.md)

## Transform

Process incoming data through a Medallion architecture with explicit responsibilities for each layer.

![Interactive dbt data lineage showing Bronze, Silver and Gold model dependencies](docs/figures/readme/12-medallion-lineage.png)

| Layer | Responsibility |
|---|---|
| Bronze | Source ingestion and raw data preservation |
| Silver | Cleaning, normalization, classification and deduplication |
| Gold | Canonical entities, analytical models and aggregations |
| Delivery | Validated application datasets and release artifacts |

Python handles ingestion and orchestration. DuckDB and dbt transform the collected data into reusable analytical models.

The platform supports incremental processing, historical data ingestion and controlled warehouse rebuilds.

[Explore data lineage](https://antonernstsson.com/#platform?view=lineage) · [Architecture](docs/platform/pipeline.md)

## Connect

Resolve relationships between independently collected datasets to build a connected view of the Swedish job market.

![Entity resolution graph linking a verified Swedish employer across vacancies, career board, Bolagsverket financials and EU TED contracts](docs/figures/readme/13-entity-resolution.svg)

- Consolidate duplicate advertisements across sources.
- Resolve employers to Swedish organisation numbers.
- Connect vacancies with company career boards.
- Associate employers with annual financial reports.
- Link public contracts to suppliers.
- Connect contract-related technologies with relevant vacancies.

Unresolved entities remain identifiable when the available evidence is insufficient to establish a reliable match.

## Extract

Apply natural language processing to convert Swedish and English job advertisements into searchable, structured information.

![NLP extraction showing a real CC0 Platsbanken advertisement excerpt alongside structured production output](docs/figures/readme/14-nlp-extraction.svg)

| Information | Examples |
|---|---|
| Occupation | Data Engineer, BI Developer |
| Technologies | Python, SQL, PySpark |
| Platforms | Azure, Databricks, Microsoft Fabric |
| Seniority | Junior, Mid, Senior |
| Experience | Required years and experience ranges |
| Qualifications | Required and preferred skills |
| Work arrangement | Remote, hybrid, on-site |

Deterministic extraction rules identify technical terminology, experience expressions and qualifications. Optional cached model inference supports classification of unresolved advertisements.

The project also investigates multilingual embeddings, occupational classification and semantic job retrieval.

## Validate

Automated quality checks verify the data before it reaches the application.

![Data Platform quality view displaying executed dbt tests and validation results](docs/figures/readme/15-data-quality.png)

- Validate source structures and data contracts.
- Execute automated dbt tests.
- Check uniqueness and relationships between records.
- Monitor missing classifications and source coverage.
- Validate application delivery schemas.
- Prevent failed releases from replacing validated datasets.

[Inspect data quality](https://antonernstsson.com/#platform?view=quality) · [Data contracts](docs/platform/data-quality.md)

## Monitor

Explore the data platform through an interactive operational interface.

Inspect how data moves through the warehouse, where each dataset originates and when its processing last succeeded.

![Data Platform pipeline runs view showing execution history, timestamps and stage outcomes](docs/figures/readme/16-observability.png)

| View | Function |
|---|---|
| [Overview](https://antonernstsson.com/#platform) | Platform status and operational metrics |
| [Sources](https://antonernstsson.com/#platform?view=sources) | Data collection and source freshness |
| [Catalog](https://antonernstsson.com/#platform?view=catalog) | Warehouse tables and columns |
| [Coverage](https://antonernstsson.com/#platform?view=coverage) | Available data and classification coverage |
| [Data quality](https://antonernstsson.com/#platform?view=quality) | Validation and test results |
| [Pipeline runs](https://antonernstsson.com/#platform?view=runs) | Execution history and processing status |
| [Lineage](https://antonernstsson.com/#platform?view=lineage) | Relationships between data models |

## Publish

Validated datasets are published as versioned release artifacts and delivered to the application through Cloudflare infrastructure.

![Delivery architecture separating scheduled GitHub Actions DuckDB/dbt runs, public R2 datasets, authenticated Cloudflare Workers/D1 state and offline Terraform provisioning](docs/figures/readme/17-delivery-architecture.svg)

- Orchestrate scheduled workflows with GitHub Actions.
- Build analytical datasets without an always-on warehouse.
- Publish compressed application data to Cloudflare R2.
- Validate release artifacts before activation.
- Preserve previous releases for recovery.
- Serve application APIs through Cloudflare Workers.
- Store authenticated user data in Cloudflare D1.
- Manage infrastructure through Terraform.

Public analytical datasets and private application data are maintained separately.

[Deployment architecture](docs/platform/deploy.md) · [Security](docs/platform/security.md)

# HTR Tables

**From handwritten historical tables to structured data.**

A Python library for extracting and processing tabular information from historical documents, with optional integration into [HTRflow](https://github.com/AI-Riksarkivet/htrflow).

- **Detect** tables, rows, columns and individual cells.
- **Transcribe** handwriting using external recognition models.
- **Structure** extracted information into individual records.
- **Review** predictions alongside original handwritten entries.
- **Redact** sensitive information in text and images.
- **Export** structured datasets for further analysis.

[Interactive demonstration](https://antonernstsson.com/#htr-tables) · [Python library](https://github.com/korv9/htr-tables)

![Interactive HTR Tables demonstration on Rotemansarkivet ledger 07393 folio 7](docs/figures/readme/18-htr-tables.png)

*Archival image source: Stockholms stadsarkiv, Rotemansarkivet, SE/SSA/0032, ledger 07393, folio 7 via Stockholmskällan (post 8502), CC BY.*

The portfolio uses htr-tables as an external Python dependency to generate the demonstration assets and verify the library from a consumer application.

[Demo implementation](demos/htr-tables/README.md)

# Research & Applied Machine Learning

## Incident clustering

**Can recurring IT incidents be identified through similarities in their descriptions?**

My degree project investigated how natural language processing and unsupervised learning can identify recurring patterns in approximately 21,000 IT service management incidents.

The work was conducted in Azure Databricks using historical Freshservice data.

- Generate multilingual text embeddings.
- Reduce dimensionality using UMAP.
- Compare K-means and HDBSCAN clustering.
- Evaluate the semantic consistency of discovered groups.
- Investigate the relationship between incidents and registered problems.
- Assess how data quality and anonymisation affect model performance.

<!-- IMAGE 19 — INCIDENT CLUSTERING
Use an existing, explicitly publication-approved thesis
visualisation if available. Prefer an actual anonymised UMAP
projection or clustering comparison. Never access or expose
private internship data, incident descriptions, internal
system names or restricted research material.
Omit the figure if no suitable approved asset exists.
-->

## Recruitment NLP

**Can relevant job opportunities be discovered beyond explicit job titles and keywords?**

The research behind jobBricks explores how Swedish and English job advertisements can be interpreted using natural language processing and machine learning.

Research areas include:

- Occupational classification.
- Technical skill extraction.
- Experience requirement extraction.
- Graduate and early-career accessibility.
- Multilingual sentence embeddings.
- Semantic and lexical retrieval.
- Hybrid search ranking.
- Explainable classification.
- Human evaluation and model calibration.

Experimental models are evaluated separately from the active application features.

[Engineering and research history](docs/sprints/README.md)

# Technology

| Area | Technologies |
|---|---|
| Languages | Python, SQL, TypeScript |
| Data engineering | DuckDB, dbt, PyArrow |
| Data modelling | Medallion architecture, dimensional modelling |
| Machine learning | scikit-learn, sentence-transformers, PyTorch |
| NLP | Transformers, embeddings, rule-based extraction |
| Research | Azure Databricks, PySpark, UMAP, HDBSCAN |
| Computer vision | OpenCV, NumPy |
| Frontend | React, TypeScript, Vite, HTML Canvas |
| Backend | Cloudflare Workers, D1 |
| Storage | Cloudflare R2, Parquet |
| Infrastructure | Terraform, GitHub Actions |
| Testing | pytest, Playwright, TypeScript |

Technologies span the main application, supporting libraries and research projects.

# Repository structure

```text
frontend/       React application and interactive visualisations
worker/         Cloudflare Worker API and authenticated user services
platform/       Python data platform, ingestion, dbt and DuckDB
infra/          Infrastructure as code
demos/          External library demonstrations
scripts/        Development, verification and deployment utilities
docs/           Architecture, research and engineering documentation
```

# Development

## Frontend

```bash
npm install
npm run dev
```

Open [localhost:5173](http://127.0.0.1:5173).

```bash
npm run check
npm run test:unit
npm run build
```

## Data Platform

Install the platform as a local Python package from the repository root.

```bash
pip install --require-hashes -r platform/requirements-ci.lock
pip install --require-hashes -r platform/requirements-dev.lock
pip install --no-deps --no-build-isolation -e .
```

Run the Python tests.

```bash
pytest platform/tests/ -q
```

Source integrations and warehouse builds may require additional configuration and access to local datasets.

[Python package](docs/platform/package.md) · [Pipeline setup](docs/platform/pipeline.md)

## Verification

Run the repository verification suite.

```bash
npm run verify:full
```

# Documentation

| Guide | Description |
|---|---|
| [Documentation index](docs/README.md) | Technical documentation |
| [Data pipeline](docs/platform/pipeline.md) | Ingestion, transformation and orchestration |
| [Data quality](docs/platform/data-quality.md) | Validation, contracts and data quality |
| [Python package](docs/platform/package.md) | Internal package architecture |
| [Deployment](docs/platform/deploy.md) | Cloudflare infrastructure and delivery |
| [Security](docs/platform/security.md) | Security and privacy controls |
| [Architecture decisions](docs/adr/README.md) | Technical decisions and trade-offs |
| [Engineering history](docs/sprints/README.md) | Implementation and verification history |

# About

I am a junior data engineer based in Stockholm, Sweden, with experience in building data pipelines, analytical models and reporting solutions using Azure Databricks, PySpark, SQL and Power BI.

I graduated from the AI Developer programme at JENSEN Yrkeshögskola in 2026.

My work focuses on data engineering, applied machine learning and building software that makes data useful.

[Portfolio](https://antonernstsson.com) · [GitHub](https://github.com/korv9)
