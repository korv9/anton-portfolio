"""Sprint 3.7 regression tests: Swedish/English NLP classification, 5-state workplace model,
requirement-heading preservation, tightened Excel vocabulary, employer-disjoint ML fallback,
and privacy-safe classification_quality telemetry."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from helpers.job_content import SKILLS, requirements
from helpers.job_roles import CLASSIFIER_VERSION, classify_workplace, facts, role
from helpers.job_skills import find_skills
from helpers.observability.intelligence import _classification_quality
from helpers.role_ml import RoleMLClassifier, evaluate_employer_disjoint


@pytest.mark.parametrize(
    ("headline", "body", "expected_role"),
    [
        ("Senior Backend Engineer", "Building Java and Kafka microservices.", "software"),
        ("Backend Developer", "Scala and PostgreSQL platform.", "software"),
        ("Systemingenjör", "Teknisk systemdesign och integration.", "software"),
        ("Test Automation Engineer", "Playwright and Cypress test suites.", "qa_test"),
        ("Cybersäkerhetsspecialist", "SOC och incidenthantering.", "security"),
        ("Enterprisearkitekt", "TOGAF och affärsarkitektur.", "architecture"),
        ("IT-samordnare", "Samordning av IT-leveranser.", "it_management"),
        ("Onsite-tekniker", "Klientstöd och hårdvara på plats.", "it_support"),
        ("UX-designer", "Figma och användartester.", "frontend"),
    ],
)
def test_upgraded_swedish_english_role_rules(headline: str, body: str, expected_role: str):
    got, from_title = role(headline, body)
    assert got == expected_role
    assert from_title is True
    assert facts(headline, body).get("role") == expected_role


def test_upgraded_seniority_rules():
    assert facts("Techlead Data", "").get("experience_level") == "senior"
    assert facts("Director of Engineering", "").get("experience_level") == "senior"
    assert facts("Mid-level Software Engineer", "").get("experience_level") == "mid"
    assert facts("Associate Data Engineer", "").get("experience_level") == "junior"


@pytest.mark.parametrize(
    ("text", "workplace", "expected"),
    [
        ("We work globally.", "remote", "remote"),
        ("Arbete på kontoret.", "onsite", "onsite"),
        ("Hybrid setup.", "hybrid", "hybrid"),
        ("Arbetet sker i Stockholm.", "on-site", "onsite"),
        ("100 % distans möjligt efter introduktion.", "Arbete på plats", "remote_possible"),
        ("Möjlighet till distansarbete två dagar i veckan.", None, "hybrid"),
        ("Vi erbjuder flexibel arbetsplats och möjlighet till distansarbete.", None, "remote_possible"),
        ("Arbetet sker helt på distans.", None, "remote"),
        ("Remote work is not available for this role.", None, "onsite"),
        ("Ingen möjlighet till distansarbete.", None, "onsite"),
        ("Ej möjlighet till distansarbete.", "Arbete på plats", "onsite"),
        ("Ingen uppgift om plats.", None, "unknown"),
    ],
)
def test_five_state_workplace_classification(text: str, workplace: str | None, expected: str):
    assert classify_workplace(text, workplace) == expected


def test_requirements_preserves_heading_across_blank_lines_and_resets_on_neutral_heading():
    ad_text = """Krav:

- Python och SQL
- Erfarenhet av PostgreSQL

Meriterande:

- Kubernetes

Om oss:

- Vi bygger modern infrastruktur med AWS och Docker.
"""
    out = requirements(ad_text, {})
    by_label = {r["label"]: r["strength"] for r in out["requirements"]}
    assert by_label["Python"] == "required"
    assert by_label["SQL"] == "required"
    assert by_label["PostgreSQL"] == "required"
    assert by_label["Kubernetes"] == "preferred"
    # After "Om oss:", heading must reset to None so AWS/Docker remain ambiguous
    assert by_label["AWS"] == "ambiguous"
    assert by_label["Docker"] == "ambiguous"


def test_excel_false_positives_blocked_and_new_skills_match():
    assert "Excel" not in dict(find_skills("A role where you can excel in your career."))
    assert "Excel" not in dict(find_skills("We excel at delivering cloud platforms."))
    assert "Excel" in dict(find_skills("Erfarenhet av Microsoft Excel och Power BI."))
    assert "Excel" in dict(find_skills("ms project, primavera, and Excel"))
    assert "DevOps" in dict(find_skills("Strong DevOps and GitOps culture."))
    assert "GDPR" in dict(find_skills("Knowledge of GDPR and NIS2 compliance."))
    assert "LangChain" in dict(find_skills("Building AI Agents with LangChain and MCP servers."))
    assert len(SKILLS) >= 195


def test_role_ml_employer_disjoint_split_and_fallback_safety():
    # Build synthetic multi-employer corpus (120 rows, 12 orgs, 3 classes)
    rows = []
    templates = [
        ("data_engineering", "Data Engineer", "Python SQL Databricks Spark Airflow ETL pipeline warehouse"),
        ("frontend", "Frontend Developer", "React TypeScript CSS HTML Figma web UI components"),
        ("security", "Security Analyst", "Cybersecurity SIEM SOC IAM ISO 27001 vulnerability pentest"),
    ]
    for org_idx in range(12):
        org_nr = f"55600000{org_idx:02d}"
        for rep in range(4):
            for label, title, body in templates:
                rows.append({
                    "title": title if rep % 2 == 0 else "Tech Specialist",
                    "body": f"{body} org{org_idx} item{rep}",
                    "organisation_number": org_nr,
                    "proxy_label": label,
                })
    res = evaluate_employer_disjoint(rows, threshold=0.60, test_size=0.25)
    assert res["status"] == "ok"
    assert res["employer_overlap"] == 0
    assert res["train_orgs"] > 0 and res["test_orgs"] > 0
    assert "improved_rules" in res["models"]
    assert "ml_tfidf_logreg" in res["models"]
    assert "hybrid_rule_ml" in res["models"]

    # Deterministic fallback when training set is too small
    tiny = RoleMLClassifier()
    assert tiny.fit(["Data Engineer"], ["Python"], ["data_engineering"]) is False
    preds = tiny.predict_batch(["Unknown Role"], ["Some description"])
    assert preds[0].role_family is None


def test_classification_quality_payload_is_aggregate_and_privacy_safe():
    with duckdb.connect() as db:
        db.execute("create schema silver")
        db.execute("""
            create table silver.int_job_ad (
                job_ad_sk varchar,
                source varchar,
                is_open boolean,
                is_data_it boolean,
                is_duplicate boolean,
                title varchar,
                description varchar,
                brief varchar,
                organisation_number varchar,
                occupation varchar
            )
        """)
        db.execute("""
            create table silver.int_job_ad_classifications (
                job_ad_sk varchar,
                source varchar,
                is_open boolean,
                role_family varchar,
                role_source varchar,
                experience_level varchar,
                work_mode varchar,
                is_junior_role boolean,
                classifier_version varchar
            )
        """)
        db.execute("""
            insert into silver.int_job_ad values
            ('k1', 'platsbanken', true, true, false, 'Data Engineer', repeat('Python SQL ', 20), 'brief', '5560000001', 'Dataanalytiker'),
            ('k2', 'ats', true, true, false, 'Frontend Dev', 'short', 'brief', '5560000002', null)
        """)
        db.execute(f"""
            insert into silver.int_job_ad_classifications values
            ('k1', 'platsbanken', true, 'data_engineering', 'rule', 'senior', 'hybrid', false, '{CLASSIFIER_VERSION}'),
            ('k2', 'ats', true, 'frontend', 'ml_fallback', null, 'unknown', false, '{CLASSIFIER_VERSION}')
        """)
        payload = _classification_quality(db)
        assert payload["classifier_version"] == CLASSIFIER_VERSION
        assert payload["active_ads"] == 2
        assert payload["overview"]["role_classified_pct"] == 100.0
        assert payload["overview"]["role_ml_fallback_pct"] == 50.0
        assert payload["overview"]["work_mode_classified_pct"] == 50.0
        serialized = json.dumps(payload)
        assert "http://" not in serialized and "https://" not in serialized
        assert "Python SQL" not in serialized
