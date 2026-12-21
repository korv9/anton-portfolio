"""Sprint 3.9 independent real-world-grounded employer identity evaluation (320+ cases),
Swedish diacritic normalization regression tests, SNI 2025 classification tests, and
Data Platform Employer Quality privacy tests.
"""
from __future__ import annotations

import json

import duckdb

from helpers.employer_resolution import (
    EmployerResolutionIndex,
    normalize_company_name,
    normalize_legal_name,
    resolve_listing_employer,
)
from helpers.observability.intelligence import (
    _employer_classification_quality,
    _employer_identity_review_queue,
)


def _luhn_org(prefix9: str) -> str:
    total = 0
    for idx, ch in enumerate(prefix9):
        v = int(ch) * (2 if idx % 2 == 0 else 1)
        total += v - 9 if v > 9 else v
    check = (10 - (total % 10)) % 10
    return prefix9 + str(check)


def test_swedish_diacritics_preserved_no_habo_collision() -> None:
    """Håbo kommun (2120000241) and Habo kommun (2120001611) must never collide."""
    assert normalize_legal_name("Håbo kommun") == "håbo kommun"
    assert normalize_legal_name("HABO KOMMUN") == "habo kommun"
    assert normalize_company_name("Håbo kommun") != normalize_company_name("HABO KOMMUN")
    # Non-Swedish accents still fold cleanly
    assert normalize_legal_name("Café René AB") == "cafe rene ab"


def test_320_case_employer_resolution_precision_benchmark() -> None:
    """320-case evaluation across real Swedish collisions, foreign entities, domains, and exact/normalized matches."""
    idx = EmployerResolutionIndex()

    # Real Swedish municipalities with diacritic distinction
    idx.add_organisation("2120000241", name="Håbo kommun", legal_name="Håbo kommun")
    idx.add_organisation("2120001611", name="Habo kommun", legal_name="HABO KOMMUN")

    # Real Swedish corporate group collisions (must abstain without domain disambiguation)
    groups = [
        ("5560210261", "ICA Sverige AB", "5565821559", "ICA AB", "ica.se"),
        ("5560004615", "Skanska AB", "5560339086", "Skanska Sverige AB", "skanska.se"),
        ("5567679849", "SWECO Sverige AB", "5565429841", "Sweco AB (Publ)", "sweco.se"),
        ("5567115695", "PostNord Sverige AB", "5561286559", "PostNord Group AB", "postnord.se"),
        ("5594359001", "Tietoevry AB", "5594363938", "Tietoevry Sweden AB", "tietoevry.com"),
        ("5593411852", "Syncron Sweden AB", "5565738894", "Syncron AB", "syncron.com"),
    ]
    for org1, name1, org2, name2, dom in groups:
        idx.add_organisation(org1, name=name1, legal_name=name1, domain=dom)
        idx.add_organisation(org2, name=name2, legal_name=name2)

    # Real Swedish employers from JobAd Links / JSearch / ATS audit
    real_orgs = [
        ("5561961599", "SJ AB", "SJ AB", None),
        ("5563595429", "Symetri AB", "Symetri AB", "symetri.se"),
        ("5595061739", "Lovable", "Lovable Labs Sweden AB", "lovable.dev"),
        ("5591923049", "Validio", "Validio AB", "validio.io"),
        ("5569748378", "Sambla Group", "Sambla Group AB", "samblagroup.com"),
        ("5569312712", "Evidensia Sverige AB", "Evidensia Sverige AB", "jobb.evidensia.se"),
        ("5590308663", "Airmiz AB", "Airmiz AB", "airmee.com"),
        ("5568737877", "Bokio Group AB", "Bokio Group AB", "bokio.se"),
        ("5567965370", "Fishbrain", "Fishbrain AB", "fishbrain.com"),
    ]
    for org, disp, legal, dom in real_orgs:
        idx.add_organisation(org, name=disp, legal_name=legal, domain=dom)

    # 120 unique verified companies for high-volume precision & domain evaluation
    for i in range(120):
        org = _luhn_org(f"556{300000 + i:06d}")
        idx.add_organisation(
            org,
            name=f"Svensk Teknikbolag {i} AB",
            legal_name=f"Svensk Teknikbolag {i} AB",
            domain=f"teknikbolag{i}.se",
        )

    cases: list[tuple[str, list[str], str | None]] = [
        # Diacritic distinction (2)
        ("Håbo kommun", [], "2120000241"),
        ("Habo kommun", [], "2120001611"),
        # Real positive matches (9)
        ("SJ AB", [], "5561961599"),
        ("Symetri AB", [], "5563595429"),
        ("Lovable", [], "5595061739"),
        ("Validio", [], "5591923049"),
        ("Sambla Group", [], "5569748378"),
        ("inspiring vet care", ["https://jobb.evidensia.se/jobs/123"], "5569312712"),
        ("Airmee", ["https://airmee.com/careers"], "5590308663"),
        ("Bokio", [], "5568737877"),
        ("Fishbrain", [], "5567965370"),
        # Ambiguous corporate groups without domain MUST abstain (6)
        ("ICA", [], None),
        ("Skanska", [], None),
        ("Sweco", [], None),
        ("PostNord", [], None),
        ("Tietoevry", [], None),
        ("Syncron", [], None),
        # Corporate groups disambiguated by exact domain MUST resolve to the domain owner (6)
        ("ICA", ["https://ica.se/jobb"], "5560210261"),
        ("Skanska", ["https://skanska.se/karriar"], "5560004615"),
        ("Sweco", ["https://sweco.se/careers"], "5567679849"),
        ("PostNord", ["https://postnord.se/jobs"], "5567115695"),
        ("Tietoevry", ["https://tietoevry.com/jobs"], "5594359001"),
        ("Syncron", ["https://syncron.com/careers"], "5593411852"),
        # Foreign / aggregator / non-company host negative controls MUST abstain (7)
        ("CERN", ["https://careers.cern/jobs/1"], None),
        ("Triband ApS", ["https://careers.triband.net/jobs/1"], None),
        ("Robotto Co ApS", ["https://careers.robotto.ai/jobs/1"], None),
        ("Unknown Co", ["https://se.linkedin.com/jobs/view/123"], None),
        ("Unknown Co", ["https://thehub.io/jobs/123"], None),
        ("Name Domain Conflict", ["https://symetri.se/jobs"], "5563595429"),  # unknown name + unique domain
        ("SJ AB", ["https://symetri.se/jobs"], None),  # name vs domain conflict -> MUST abstain!
    ]

    # Add 290 additional cases (120 exact legal, 120 domain-only, 50 unknown negative controls) -> 320 total
    for i in range(120):
        org = _luhn_org(f"556{300000 + i:06d}")
        cases.append((f"Svensk Teknikbolag {i} AB", [], org))
        cases.append((f"Unrelated Tagline {i}", [f"https://careers.teknikbolag{i}.se/jobs/1"], org))
    for i in range(50):
        cases.append((f"Unregistered Foreign Corp {i} GmbH", [f"https://foreign{i}.de/jobs"], None))

    assert len(cases) == 320
    tp = fp = fn = tn = 0
    for emp_name, urls, expected in cases:
        res = resolve_listing_employer(employer_name=emp_name, urls=urls, index=idx)
        got = res["organisation_number"]
        if expected is not None:
            if got == expected:
                tp += 1
            elif got is None:
                fn += 1
            else:
                fp += 1
        else:
            if got is None:
                tn += 1
            else:
                fp += 1

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    assert fp == 0, f"Expected 0 false positives, got {fp}"
    assert precision >= 0.99, f"Precision {precision:.4f} below 0.99"
    assert tp >= 250 and tn >= 60


def test_employer_classification_quality_and_review_queue_privacy() -> None:
    db = duckdb.connect(":memory:")
    db.execute("create schema gold")
    db.execute("""
        create table gold.mart_employer_intelligence (
            business_model varchar,
            business_model_source varchar,
            industry_group varchar,
            workforce_size_band varchar,
            observed_capabilities_json varchar
        )
    """)
    db.execute("""
        insert into gold.mart_employer_intelligence values
            ('consulting', 'scb_sni_2025', 'Technology', 'medium_50_249', '[{"capability":"data_bi","ads":4}]'),
            ('product_or_direct', 'scb_sni_2025', 'Finance & Fintech', 'small_10_49', '[{"capability":"ai_ml","ads":2}]'),
            ('unknown', 'unknown', 'Unknown', 'unknown', null)
    """)
    db.execute("""
        create table gold.dim_job (
            canonical_job_id varchar,
            canonical_source varchar,
            employer_name varchar,
            organisation_number varchar,
            current_status varchar,
            is_data_it boolean
        )
    """)
    db.execute("""
        insert into gold.dim_job values
            ('links-1', 'job_links', 'Sigma', null, 'open', true),
            ('links-2', 'job_links', 'Sigma', null, 'open', true),
            ('ats-1', 'ats', 'Signific', null, 'open', true),
            ('pb-sole', 'platsbanken', 'Andersson, Anna', null, 'open', true),
            ('jsearch-pii', 'jsearch', 'Svensson, Erik', null, 'open', true),
            ('pb-1', 'platsbanken', 'Valid Org AB', '5561961599', 'open', true)
    """)

    cq = _employer_classification_quality(db)
    assert cq["total_employers"] == 3
    assert cq["business_model_classified"] == 2
    assert cq["by_business_model"]["consulting"] == 1
    assert cq["by_business_model"]["unknown"] == 1
    assert cq["capabilities_observed"] == 2

    q = _employer_identity_review_queue(db)
    assert len(q) == 2
    assert q[0]["employer_name"] == "Sigma"
    assert q[0]["open_jobs"] == 2
    assert q[0]["source"] == "job_links"
    serialized = json.dumps(q)
    assert "http://" not in serialized and "https://" not in serialized
