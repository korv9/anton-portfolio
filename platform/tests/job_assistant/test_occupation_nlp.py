"""Unit and controlled minimal-pair hard-negative tests for responsibility-aware occupation NLP."""
from __future__ import annotations

import pytest

from helpers.occupation_nlp import (
    LEGACY_ROLE_MAP,
    ROLE_TO_FAMILY,
    classify_occupation,
    resolve_canonical_occupation,
)


class TestMinimalPairHardNegatives:
    """Controlled minimal pairs verifying action-object responsibility disambiguation."""

    def test_power_bi_support_vs_bi_developer(self) -> None:
        support_ad = classify_occupation(
            headline="Applikationssupport Microsoft & Power BI",
            description=(
                "Du kommer att supportera användare som arbetar i Power BI och hantera ärenden i "
                "vår servicedesk. Felsöka behörigheter och hjälpa slutanvändare i vardagen."
            ),
        )
        dev_ad = classify_occupation(
            headline="BI-utvecklare Power BI",
            description=(
                "Du kommer att utveckla och modellera semantiska modeller i Power BI, skriva DAX-mått "
                "och bygga beslutsstöd och dashboards för verksamheten."
            ),
        )
        assert support_ad.primary_role == "it_support"
        assert support_ad.role_family == "it_operations_support"
        assert dev_ad.primary_role == "bi"
        assert dev_ad.role_family == "data_analytics"

    def test_azure_user_support_vs_azure_data_engineer(self) -> None:
        support_ad = classify_occupation(
            headline="IT-tekniker med fokus på Azure och Microsoft 365",
            description=(
                "Teknisk support för användare i Azure AD och Microsoft 365. Hantera ärenden, "
                "felsöka klienter i Intune och ge användarstöd i vår servicedesk."
            ),
        )
        eng_ad = classify_occupation(
            headline="Data Engineer (Azure)",
            description=(
                "Design and build scalable Azure data pipelines using Databricks, PySpark and dbt. "
                "Implement dimensional data warehouse models and automate ETL ingestion."
            ),
        )
        assert support_ad.primary_role == "it_support"
        assert eng_ad.primary_role == "data_engineering"
        assert eng_ad.role_family == "data_analytics"

    def test_ai_customer_service_vs_ml_ai_engineer(self) -> None:
        cs_ad = classify_occupation(
            headline="Kundsupport med moderna verktyg",
            description=(
                "Hos oss arbetar du i en AI-powered customer service där du använder AI-verktyg "
                "för att hjälpa kunder, hantera ärenden och ge snabb kundsupport."
            ),
        )
        ml_ad = classify_occupation(
            headline="AI / ML Engineer",
            description=(
                "Develop, train and deploy machine learning models and LLM RAG pipelines in production "
                "using PyTorch, Python and MLOps tooling."
            ),
        )
        assert cs_ad.primary_role == "it_support"
        assert cs_ad.role_family != "ai_ml"
        assert ml_ad.primary_role in ("ml_engineering", "applied_ai")
        assert ml_ad.role_family == "ai_ml"

    def test_dba_maintenance_vs_data_engineer(self) -> None:
        dba_ad = classify_occupation(
            headline="Databasadministratör (SQL Server / Oracle)",
            description=(
                "Du ansvarar för databaser i drift: backup och återställning, patchning, failover "
                "och att underhålla SQL Server och Oracle-databaser."
            ),
        )
        de_ad = classify_occupation(
            headline="Data Engineer / Dataplattform",
            description=(
                "Bygga dataplattform och ETL-pipelines i Snowflake och dbt. Utveckla datamodeller "
                "och dataintegration för analys och ML."
            ),
        )
        assert dba_ad.primary_role == "it_infrastructure"
        assert dba_ad.role_family == "it_operations_support"
        assert de_ad.primary_role == "data_engineering"
        assert de_ad.role_family == "data_analytics"

    def test_software_developer_vs_systemtekniker_vs_systemforvaltare(self) -> None:
        dev_ad = classify_occupation(
            headline="Systemutvecklare .NET / C#",
            description="Utveckla backend-API:er och mikrotjänster i C# och .NET med automatiserade tester.",
        )
        tech_ad = classify_occupation(
            headline="Systemtekniker inom drift och servrar",
            description="Drift och felsökning av Windows Server, Active Directory, VMware och nätverk.",
        )
        mgr_ad = classify_occupation(
            headline="Systemförvaltare affärssystem",
            description="Förvalta applikationer, kravställa mot leverantörer och samordna verksamheten.",
        )
        assert dev_ad.primary_role == "software"
        assert tech_ad.primary_role == "it_infrastructure"
        assert mgr_ad.primary_role == "it_management"

    def test_network_and_datacenter_technicians_separated_from_cloud_devops(self) -> None:
        net_ad = classify_occupation(
            headline="Nätverkstekniker",
            description="Drift, konfiguration och felsökning av switchar, routers, brandväggar och VLAN.",
        )
        dc_ad = classify_occupation(
            headline="Drifttekniker till datacenter i Boden",
            description="Fysisk drift i serverhall och datacenter, byta hårdvara och övervaka servrar.",
        )
        devops_ad = classify_occupation(
            headline="Cloud Platform / DevOps Engineer",
            description="Design and build Kubernetes clusters, Terraform IaC modules and CI/CD pipelines.",
        )
        assert net_ad.primary_role == "it_infrastructure"
        assert dc_ad.primary_role == "it_infrastructure"
        assert devops_ad.primary_role == "devops_cloud"

    def test_ux_designer_and_erp_consultant_properly_separated(self) -> None:
        ux_ad = classify_occupation(
            headline="UX Designer till Tekniska verken",
            description="Utföra user research, skapa wireframes och prototyper i Figma samt användartester.",
        )
        erp_ad = classify_occupation(
            headline="Power Platform-konsult till Columbus",
            description="Implementera lösningar i Power Apps, Power Automate och Dynamics 365 för kunder.",
        )
        assert ux_ad.primary_role == "ux_design"
        assert ux_ad.legacy_role == "frontend"  # backward compatible
        assert erp_ad.primary_role == "enterprise_applications"

    def test_non_it_industrial_engineer_abstains(self) -> None:
        rail_ad = classify_occupation(
            headline="Projektingenjör till RRC Rail",
            description="Leda järnvägsprojekt, besiktningar och entreprenadsamordning på plats.",
        )
        assert rail_ad.primary_role == "unknown"
        assert rail_ad.classification_method == "abstain"

    def test_body_only_responsibility_recovers_vague_title(self) -> None:
        vague_ad = classify_occupation(
            headline="Konsult inom modern teknik",
            description=(
                "Du kommer att bygga och utveckla data pipelines i Databricks och PySpark, "
                "modellera data warehouse i Snowflake och arbeta med Apache Airflow."
            ),
        )
        assert vague_ad.primary_role == "data_engineering"
        assert vague_ad.classification_method == "responsibility_body"

    def test_taxonomy_maps_are_complete(self) -> None:
        assert set(ROLE_TO_FAMILY.keys()) == set(LEGACY_ROLE_MAP.keys())
        for role_name, fam in ROLE_TO_FAMILY.items():
            assert fam in {
                "data_analytics",
                "ai_ml",
                "software_engineering",
                "cloud_devops",
                "security",
                "qa_testing",
                "it_operations_support",
                "it_management_design",
                "unknown",
            }, f"Unexpected family {fam} for {role_name}"

    def test_swedish_compound_recoveries_and_canonical_resolution(self) -> None:
        assert classify_occupation("Domänarkitekt IT", "").primary_role == "architecture"
        assert classify_occupation("Senior mjukvaruarkitekt medicinteknik", "").primary_role == "architecture"
        assert classify_occupation("System- och mjukvaruingenjör inom C++", "").primary_role == "software"
        assert classify_occupation("Konsult IT-drift/infrastruktur", "").primary_role == "it_infrastructure"
        assert classify_occupation("Digitaliseringsledare", "").primary_role == "it_management"
        assert classify_occupation("Visma-konsult affärssystem", "").primary_role == "enterprise_applications"

        # Canonical evidence aggregation resolves brief-only job_links vs full platsbanken conflict cleanly
        res, prov = resolve_canonical_occupation([
            {"source": "job_links", "title": "Konsult inom modern teknik", "brief": "Spännande roll i Stockholm."},
            {
                "source": "platsbanken",
                "title": "Data Engineer — Azure & Databricks",
                "description": "Bygga skalbara ETL data pipelines i Databricks, PySpark och dbt.",
                "occupation": "Databasutvecklare och -administratörer m.fl.",
            },
        ])
        assert res.primary_role == "data_engineering"
        assert prov["had_conflict"] is True
        assert prov["selected_body_source"] == "platsbanken"
        assert prov["used_jobtech_prior"] is True
