"""Comprehensive tests for Sprint 3.14.7 multidimensional early-career NLP (Sections 4-11, 15, 28)."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from helpers import early_career as ec

REPO_ROOT = Path(__file__).resolve().parents[3]
CF_PATH = REPO_ROOT / "platform" / "tests" / "fixtures" / "early_career_counterfactuals.json"


def test_all_104_counterfactual_minimal_pairs() -> None:
    data = json.loads(CF_PATH.read_text(encoding="utf-8"))
    pairs = data["pairs"]
    assert len(pairs) >= 52
    for pair in pairs:
        rp = ec.assess_multidimensional(pair["positive"]["title"], pair["positive"]["body"], profile="B")
        rn = ec.assess_multidimensional(pair["negative"]["title"], pair["negative"]["body"], profile="B")
        assert rp["rule_score"] > rn["rule_score"], f"Score inversion on {pair['id']} ({pair['category']})"
        assert not rp["hard_barrier"], f"Unexpected hard barrier on positive {pair['id']}: {rp['hard_barriers']}"
        assert rn["accessibility"] == "EXPERIENCED_REQUIRED", (
            f"Negative {pair['id']} should be EXPERIENCED_REQUIRED, got {rn['accessibility']}"
        )


def test_profile_a_through_e_monotonicity() -> None:
    """For an ad requiring 2 years of experience, Profiles C/D/E must be >= as accessible as A/B."""
    title = "Data Engineer"
    body = "Du har minst 2 års arbetslivserfarenhet av Python och SQL. Du arbetar i ett datateam med moderna molntjänster och Databricks."
    results = {p: ec.assess_multidimensional(title, body, profile=p) for p in ("A", "B", "C", "D", "E")}
    assert results["A"]["hard_barrier"] is True
    assert results["B"]["hard_barrier"] is True
    assert results["C"]["hard_barrier"] is False
    assert results["D"]["hard_barrier"] is False
    assert results["E"]["hard_barrier"] is False
    assert results["E"]["rule_score"] >= results["D"]["rule_score"] >= results["C"]["rule_score"] >= results["B"]["rule_score"] >= results["A"]["rule_score"]


def test_evidence_offsets_match_original_text_exactly() -> None:
    title = "Analytics Platform Developer"
    body = (
        "You will develop scalable data pipelines using Python and SQL. "
        "We welcome recent graduates with relevant education or practical experience from internships. "
        "Previous professional employment is not a mandatory requirement."
    )
    res = ec.assess_multidimensional(title, body, profile="B")
    assert res["accessibility"] in ("EXPLICIT_JUNIOR", "JUNIOR_FRIENDLY")
    assert len(res["evidence"]) >= 1
    for ev in res["evidence"]:
        assert body[ev["start"] : ev["end"]] == ev["text"]


def test_contradictory_junior_title_preserves_orthogonal_fields() -> None:
    title = "Junior Data Engineer"
    body = "Vi söker en Junior Data Engineer med krav på minst 5 års arbetslivserfarenhet och personalansvar för ett team."
    res = ec.assess_multidimensional(title, body, profile="B")
    assert res["explicit_junior_terminology"] is True
    assert res["hard_barrier"] is True
    assert res["accessibility"] == "EXPERIENCED_REQUIRED"
    assert "junior_title_contradicts_mandatory_barrier" in res["uncertainty_reasons"]


def test_short_or_missing_description_abstains_safely() -> None:
    res = ec.assess_multidimensional("Data Engineer", "Short text.", profile="B")
    assert res["accessibility"] == "INSUFFICIENT_EVIDENCE"
    assert "short_or_missing_description" in res["uncertainty_reasons"]


def test_trailing_garna_does_not_downgrade_mandatory_requirement() -> None:
    for title, body in (
        ("Androidutvecklare", "Din profil (Skall krav) • Du har flera års erfarenhet av Androidutveckling, gärna med Kotlin."),
        ("Pythonutvecklare", "Du har flera års erfarenhet av Python, gärna inom molntjänster och Azure."),
        ("Hårdvaruutvecklare", "Har minst tre års relevant arbetslivserfarenhet inom hårdvara, gärna inom datorelektronik."),
    ):
        res = ec.assess_multidimensional(title, body, profile="B")
        assert res["accessibility"] == "EXPERIENCED_REQUIRED", f"False positive on {title}: {res['accessibility']}"
        assert res["hard_barrier"] is True

    high_pref = ec.assess_multidimensional("Utvecklare", "Gärna minst 5 års erfarenhet av Java och molntjänster.", profile="B")
    assert high_pref["accessibility"] != "JUNIOR_FRIENDLY"


def test_boilerplate_suppression_downweights_generic_but_protects_explicit() -> None:
    generic = "Du får arbeta nära erfarna kollegor i ett fantastiskt team."
    explicit = "Ingen tidigare arbetslivserfarenhet krävs för denna tjänst."
    nq_gen = ec.norm_sentence(generic)
    nq_exp = ec.norm_sentence(explicit)
    bp = ec.BoilerplateIndex(
        emp_sent_df=Counter({("emp1", nq_gen): 5, ("emp1", nq_exp): 5}),
        emp_sent_senior=Counter({("emp1", nq_gen): 3, ("emp1", nq_exp): 2}),
    )
    assert bp.is_boilerplate(generic, employer_key="emp1", signal="team_support_experienced", section="offer") is True
    assert bp.is_boilerplate(explicit, employer_key="emp1", signal="no_experience_required", section="requirements") is False
