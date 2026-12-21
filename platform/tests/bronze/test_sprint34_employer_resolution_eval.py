"""Sprint 3.4 independent evaluation & regression suite:
1. 200-case precision-first employer entity resolution benchmark (>=99.0% precision).
2. Swedish geographic normalization regression tests (290 municipalities, exonyms, districts, scopes).
3. JSearch monthly budget safeguard & interrupted-batch accounting tests.
4. Org.nr classification & punctuation-before-suffix normalization tests.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from bronze.job_assistant import jsearch
from helpers.employer_resolution import (
    EmployerResolutionIndex,
    classify_org_number,
    load_employer_overrides,
    normalize_company_name,
    normalize_legal_name,
    resolve_ats_board_employer,
)
from helpers.geography import COUNTY_MUNICIPALITIES, MUNICIPALITY_TO_COUNTY, normalize_location


def _make_valid_org(prefix9: str) -> str:
    """Compute a Luhn-valid 10-digit Swedish legal entity org.nr from a 9-digit prefix."""
    assert len(prefix9) == 9 and prefix9.isdigit()
    total = 0
    for i, ch in enumerate(prefix9):
        d = int(ch) * (2 - i % 2)
        total += d // 10 + d % 10
    check = (10 - (total % 10)) % 10
    return f"{prefix9}{check}"


def _build_eval_fixture():
    """Build a synthetic but realistic 100-company Swedish SCB index + 200 labelled test cases."""
    companies: list[dict] = []
    # 70 unique Swedish legal entities
    for i in range(70):
        org = _make_valid_org(f"556{100 + i:03d}100")
        name = f"Nordic Tech {i:02d} AB" if i % 3 else f"Svenska Kraft {i:02d} ek. för."
        domain = f"nordictech{i:02d}.se" if i % 3 else f"svenskakraft{i:02d}.se"
        companies.append({
            "organisation_number": org,
            "legal_name": name,
            "trade_name": f"NordicTech {i:02d}" if i % 5 == 0 else None,
            "domain": domain,
            "intermediary": False,
        })

    # 10 pairs of ambiguous legal twins (same stripped name, different org.nr)
    for i in range(10):
        for j in range(2):
            org = _make_valid_org(f"559{200 + i * 2 + j:03d}200")
            companies.append({
                "organisation_number": org,
                "legal_name": f"Ambiguous Group {i:02d} AB" if j == 0 else f"Ambiguous Group {i:02d} Sweden AB",
                "trade_name": f"Ambiguous {i:02d}",
                "domain": f"ambiguous{i:02d}-{j}.se",
                "intermediary": False,
            })

    # 10 recruitment intermediaries
    for i in range(10):
        org = _make_valid_org(f"556{800 + i:03d}300")
        companies.append({
            "organisation_number": org,
            "legal_name": f"Talent Rekrytering {i:02d} AB",
            "trade_name": None,
            "domain": f"talentrekr{i:02d}.se",
            "intermediary": True,
        })

    overrides = {
        "lever/jobgether": {"board_key": "lever/jobgether", "override_type": "mark_foreign", "organisation_number": "", "reason": "Global aggregator"},
        "smartrecruiters/DeloitteNordic": {"board_key": "smartrecruiters/DeloitteNordic", "override_type": "mark_corporate_group", "organisation_number": "", "reason": "Nordic group"},
        "teamtailor/confirmed-override": {
            "board_key": "teamtailor/confirmed-override",
            "override_type": "confirm_org",
            "organisation_number": companies[0]["organisation_number"],
            "reason": "Verified",
        },
        "teamtailor/rejected-override": {
            "board_key": "teamtailor/rejected-override",
            "override_type": "reject_match",
            "organisation_number": companies[1]["organisation_number"],
            "reason": "False match rejected",
        },
    }

    index = EmployerResolutionIndex(overrides=overrides)
    for c in companies:
        index.add_organisation(
            c["organisation_number"],
            legal_name=c["legal_name"],
            trade_name=c["trade_name"],
            domain=c["domain"],
            is_intermediary=c["intermediary"],
        )
    cases: list[tuple[str, dict, str | None]] = []

    # 1. 30 exact valid Swedish org.nr cases (10-digit, hyphen, 12-digit 16-prefix, SE...01 VAT)
    for i in range(30):
        org = companies[i]["organisation_number"]
        if i % 4 == 0:
            raw_org = org
        elif i % 4 == 1:
            raw_org = f"{org[:6]}-{org[6:]}"
        elif i % 4 == 2:
            raw_org = f"16{org}"
        else:
            raw_org = f"SE{org}01"
        cases.append((
            f"exact_org_{i}",
            {
                "board_key": f"teamtailor/org-{i}",
                "tier1_org_claims": [(raw_org, "platsbanken")],
                "employer_name": companies[i]["legal_name"],
            },
            org,
        ))

    # 2. 20 sole-trader / personal identity number privacy guard cases (must NOT resolve!)
    for i in range(20):
        # 19850101-xxxx style (month 01..12 -> digit 3 is 0 or 1, NOT >=2)
        pnr = _make_valid_org(f"8501{10 + i:02d}123")
        cases.append((
            f"sole_trader_pnr_{i}",
            {
                "board_key": f"teamtailor/pnr-{i}",
                "tier1_org_claims": [(pnr, "platsbanken")],
                "employer_name": f"Person Enskild {i}",
            },
            None,
        ))

    # 3. 15 malformed / invalid Luhn org.nr cases (must NOT resolve)
    for i in range(15):
        valid = companies[i]["organisation_number"]
        bad_last = str((int(valid[-1]) + 1) % 10)
        bad_org = valid[:-1] + bad_last
        cases.append((
            f"malformed_org_{i}",
            {
                "board_key": f"greenhouse/bad-{i}",
                "tier1_org_claims": [(bad_org, "platsbanken")],
                "employer_name": f"Unknown Co {i}",
            },
            None,
        ))

    # 4. 35 unique legal / stripped name matches (including ek. för. and AB (publ))
    for i in range(35):
        c = companies[30 + i]
        written = c["legal_name"] if i % 2 == 0 else c["legal_name"].replace(" AB", " AB (publ)")
        cases.append((
            f"unique_name_{i}",
            {"board_key": f"teamtailor/name-{i}", "employer_name": written},
            c["organisation_number"],
        ))

    # 5. 25 verified unique company domain matches
    for i in range(25):
        c = companies[40 + i]
        cases.append((
            f"unique_domain_{i}",
            {"board_key": f"teamtailor_custom/{c['domain']}", "domain": f"careers.{c['domain']}", "employer_name": f"Brand Alias {i}"},
            c["organisation_number"],
        ))

    # 6. 20 shared third-party portal / ATS host rejection cases (must abstain)
    shared_hosts = [
        "jobs.teamtailor.com", "boards.greenhouse.io", "apply.workable.com",
        "jobs.ashbyhq.com", "jobs.lever.co", "linkedin.com", "indeed.com",
        "arbetsformedlingen.se", "jobb.blocket.se", "career.recruitee.com",
    ]
    for i in range(20):
        host = shared_hosts[i % len(shared_hosts)]
        cases.append((
            f"shared_portal_{i}",
            {"board_key": f"workable/portal-{i}", "domain": host, "employer_name": f"Unregistered {i}"},
            None,
        ))

    # 7. 15 corporate group / override abstention cases
    cases.append((
        "override_confirm",
        {"board_key": "teamtailor/confirmed-override", "employer_name": "Whatever Brand"},
        companies[0]["organisation_number"],
    ))
    cases.append((
        "override_reject",
        {"board_key": "teamtailor/rejected-override", "employer_name": companies[1]["legal_name"]},
        None,
    ))
    cases.append((
        "override_corporate_group",
        {"board_key": "smartrecruiters/DeloitteNordic", "employer_name": "Deloitte Nordic"},
        None,
    ))
    for i in range(12):
        cases.append((
            f"ambiguous_group_{i}",
            {"board_key": f"smartrecruiters/group-{i}", "employer_name": f"Ambiguous {i % 10:02d}"},
            None,
        ))

    # 8. 15 recruitment intermediary abstention cases
    for i in range(15):
        c = companies[90 + (i % 10)]
        cases.append((
            f"intermediary_{i}",
            {"board_key": f"teamtailor/agency-{i}", "employer_name": c["legal_name"]},
            None,
        ))

    # 9. 10 foreign / aggregator abstention cases
    cases.append((
        "override_foreign_jobgether",
        {"board_key": "lever/jobgether", "employer_name": "Jobgether"},
        None,
    ))
    for i in range(9):
        cases.append((
            f"foreign_entity_{i}",
            {"board_key": f"ashby/global-{i}", "employer_name": f"Global Foreign Corp {i} Inc"},
            None,
        ))

    # 10. 15 conflict / missing evidence cases (must abstain)
    for i in range(8):
        c_a = companies[i]
        c_b = companies[i + 1]
        cases.append((
            f"conflict_name_vs_domain_{i}",
            {
                "board_key": f"teamtailor/conflict-{i}",
                "employer_name": c_a["legal_name"],
                "domain": c_b["domain"],
            },
            None,
        ))
    for i in range(7):
        cases.append((
            f"missing_evidence_{i}",
            {"board_key": f"recruitee/empty-{i}", "employer_name": None, "domain": None},
            None,
        ))

    return index, overrides, cases


def test_200_case_employer_resolution_precision_benchmark():
    index, overrides, cases = _build_eval_fixture()
    assert len(cases) == 200, f"Expected 200 evaluation cases, got {len(cases)}"

    tp = fp = tn = fn = 0
    fp_details: list[str] = []
    for case_id, kwargs, expected_org in cases:
        res = resolve_ats_board_employer(index=index, **kwargs)
        predicted = res["organisation_number"]
        if expected_org is not None:
            if predicted == expected_org:
                tp += 1
            elif predicted is not None:
                fp += 1
                fp_details.append(f"{case_id}: expected {expected_org}, got {predicted} ({res['match_rule']})")
            else:
                fn += 1
        else:
            if predicted is None:
                tn += 1
            else:
                fp += 1
                fp_details.append(f"{case_id}: expected None, got {predicted} ({res['match_rule']})")

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    print(f"\n[Sprint 3.4 200-Case Eval] TP={tp} FP={fp} TN={tn} FN={fn} Precision={precision:.4f} Recall={recall:.4f}")
    assert fp == 0, f"Precision-first contract violated with {fp} false positives: {fp_details}"
    assert precision >= 0.99, f"Observed precision {precision:.4f} < 0.99"
    assert recall >= 0.95, f"Recall unexpectedly low: {recall:.4f}"


def test_org_number_classification_and_name_normalization():
    valid = _make_valid_org("556732170")
    assert classify_org_number(valid)["status"] == "valid_legal_entity"
    assert classify_org_number(valid)["normalized"] == valid
    assert classify_org_number(f"16{valid}")["normalized"] == valid
    assert classify_org_number(f"SE{valid}01")["normalized"] == valid
    pnr = _make_valid_org("850512123")
    assert classify_org_number(pnr)["status"] == "sole_trader_or_person"
    assert classify_org_number(pnr)["normalized"] is None
    assert classify_org_number("5567321700")["status"] in ("invalid_checksum", "invalid_luhn")
    assert classify_org_number("12345")["status"] in ("malformed", "invalid_format")
    assert classify_org_number("")["status"] == "missing"

    # Punctuation-before-suffix bug fix ("ek. för.")
    assert normalize_company_name("Coop Sverige ek. för.") == "coop"
    assert normalize_company_name("Acme Tech AB (publ)") == "acme tech"
    assert normalize_legal_name("Coop Sverige ek. för.") == "coop sverige ek för"


def test_employer_overrides_seed_loads_cleanly():
    overrides = load_employer_overrides()
    assert "lever/jobgether" in overrides
    assert overrides["lever/jobgether"]["override_type"] == "mark_foreign"
    assert "smartrecruiters/DeloitteNordic" in overrides
    assert overrides["smartrecruiters/DeloitteNordic"]["override_type"] == "mark_corporate_group"


def test_swedish_geography_normalization():
    assert len(COUNTY_MUNICIPALITIES) == 21
    assert len(MUNICIPALITY_TO_COUNTY) == 290

    # Exonyms, ASCII folding & unambiguous districts
    assert normalize_location("Gothenburg, Sweden") == ("Göteborg", "Västra Götalands län", "municipality_resolved")
    assert normalize_location("Linkoping") == ("Linköping", "Östergötlands län", "municipality_resolved")
    assert normalize_location("Malmo") == ("Malmö", "Skåne län", "municipality_resolved")
    assert normalize_location("Kista") == ("Stockholm", "Stockholms län", "municipality_resolved")
    assert normalize_location("Kungens Kurva") == ("Huddinge", "Stockholms län", "municipality_resolved")
    assert normalize_location("Visby") == ("Gotland", "Gotlands län", "municipality_resolved")
    assert normalize_location("Vällingby") == ("Stockholm", "Stockholms län", "municipality_resolved")
    assert normalize_location("Huskvarna") == ("Jönköping", "Jönköpings län", "municipality_resolved")

    # Multi-location deterministic first-match
    assert normalize_location("Stockholm, Gothenburg, Malmö") == ("Stockholm", "Stockholms län", "municipality_resolved")
    assert normalize_location("Remote / Linkoping") == ("Linköping", "Östergötlands län", "municipality_resolved")

    # County-only NEVER fabricates a municipality
    assert normalize_location("Skåne") == (None, "Skåne län", "county_only")
    assert normalize_location("Uppsala län") == (None, "Uppsala län", "county_only")
    assert normalize_location("Stockholm County") == (None, "Stockholms län", "county_only")
    assert normalize_location("Greater Stockholm") == (None, "Stockholms län", "county_only")
    assert normalize_location(region="Västra Götalands län") == (None, "Västra Götalands län", "county_only")

    # Remote / Nationwide / Unresolved scopes
    assert normalize_location("Remote, Sweden") == (None, None, "remote")
    assert normalize_location("Hela Sverige") == (None, None, "nationwide")
    assert normalize_location("Sweden") == (None, None, "nationwide")
    assert normalize_location("") == (None, None, "unresolved")
    assert normalize_location("Berlin, Germany") == (None, None, "unresolved")


def test_jsearch_monthly_budget_cap_and_interrupted_accounting(tmp_path, monkeypatch):
    from helpers.storage import ingest_run, rawstore

    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    checkpoints: dict[tuple[str, str], str] = {}

    def fake_get_cp(source_id: str, partition_key: str = "default"):
        val = checkpoints.get((source_id, partition_key))
        return {"checkpoint_value": val} if val is not None else None

    def fake_commit_cp(source_id: str, *, partition_key: str = "default", checkpoint_type: str = "cursor", checkpoint_value: str, **_kw):
        checkpoints[(source_id, partition_key)] = str(checkpoint_value)

    monkeypatch.setattr(ingest_run, "get_checkpoint", fake_get_cp)
    monkeypatch.setattr(ingest_run, "commit_checkpoint", fake_commit_cp)
    monkeypatch.setattr(jsearch, "org_by_employer", lambda: {})

    # 1. Exhausted monthly budget skips immediately without making HTTP calls
    checkpoints[("jsearch", "monthly_budget:2026-12")] = "200"

    class FailIfCalledHttp:
        def get(self, *a, **kw):
            raise AssertionError("HTTP should not be called when monthly budget is exhausted")

    res = jsearch.run(http=FailIfCalledHttp(), key="test-key", monthly_cap=200, today="2026-12-20")
    assert res is None
    assert jsearch._LAST_SKIP_REASON == "monthly_budget_exhausted"
    assert jsearch._LAST_BUDGET["remaining_budget"] == 0

    # 2. Interrupted batch still commits requests made before failure
    checkpoints[("jsearch", "monthly_budget:2026-12")] = "10"
    calls = {"n": 0}

    class FlakyHttp:
        def get(self, url, **_kw):
            calls["n"] += 1
            if calls["n"] == 1:
                return SimpleNamespace(
                    status_code=200,
                    url=url,
                    raise_for_status=lambda: None,
                    json=lambda: {"status": "OK", "data": {"jobs": [{"job_id": "j1", "job_title": "Data Engineer", "employer_name": "Acme"}]}},
                )
            raise RuntimeError("Simulated timeout on query #2")

    with pytest.raises(RuntimeError, match="Simulated timeout"):
        jsearch.run(http=FlakyHttp(), key="test-key", monthly_cap=200, today="2026-12-20")

    # Both query #1 and query #2 attempted -> 10 + 2 = 12 recorded persistently!
    assert checkpoints[("jsearch", "monthly_budget:2026-12")] == "12"
    assert jsearch._LAST_BUDGET["used_month"] == 12
    assert jsearch._LAST_BUDGET["remaining_budget"] == 188
