"""Sprint 3.14 counterfactual, minimal-pair, and contract tests for early-career evidence extraction."""
from __future__ import annotations

import pytest

from helpers import early_career


class TestCounterfactualMinimalPairs:
    """Controlled minimal-pair robustness tests (Section 11): verifies model responds to actual meaning."""

    def test_required_vs_preferred_years(self) -> None:
        base = "Vi söker en Data Engineer till vårt team i Stockholm. Du jobbar med Python och SQL. "
        req = early_career.assess_rule_baseline("Data Engineer", base + "Minst tre års arbetslivserfarenhet krävs.")
        pref = early_career.assess_rule_baseline("Data Engineer", base + "Tre års erfarenhet är meriterande. Du kommer arbeta nära erfarna kollegor.")
        assert req["hard_barriers"], "Required 3 years must trigger hard barrier"
        assert req["assessment"] in ("likely_inaccessible", "explicitly_inaccessible")
        assert not pref["hard_barriers"], "Preferred 3 years must NOT trigger hard barrier"
        assert pref["assessment"] in ("likely_accessible", "explicitly_accessible")
        assert pref["score"] > req["score"]

    def test_mentorship_direction_receive_vs_provide(self) -> None:
        base = "Vi söker en utvecklare till vårt plattformsteam med Python och dbt i Stockholm. "
        recv = early_career.assess_rule_baseline(
            "Data Engineer",
            base + "Du får en egen mentor och arbetar nära erfarna utvecklare med strukturerad introduktion.",
        )
        prov = early_career.assess_rule_baseline(
            "Data Engineer",
            base + "Du kommer att vara mentor för juniora utvecklare och coacha teamet.",
        )
        assert "receives_guidance" in {e["signal"] for e in recv["evidence"]}
        assert not recv["hard_barriers"]
        assert recv["assessment"] == "likely_accessible"
        assert "provides_mentorship" in prov["hard_barriers"]
        assert prov["assessment"] in ("likely_inaccessible", "explicitly_inaccessible")
        assert recv["score"] > prov["score"]

    def test_negation_experience_required_vs_not_required(self) -> None:
        base = "Join our data platform team in Stockholm working with Python, SQL and cloud tooling. "
        req = early_career.assess_rule_baseline("Data Engineer", base + "Professional experience is required.")
        not_req = early_career.assess_rule_baseline("Data Engineer", base + "Professional experience is not required.")
        assert "experience_explicitly_required" in req["hard_barriers"]
        assert req["assessment"] in ("likely_inaccessible", "explicitly_inaccessible")
        assert not not_req["hard_barriers"]
        assert not_req["assessment"] == "explicitly_accessible"
        assert not_req["score"] > req["score"]

    def test_autonomy_day_one_vs_gradual_responsibility(self) -> None:
        base = "Rollen innebär utveckling av datapipelines i Python och SQL tillsammans med plattformsteamet. "
        day1 = early_career.assess_rule_baseline("Data Engineer", base + "Du måste vara självgående från start och leverera självständigt från dag ett.")
        grad = early_career.assess_rule_baseline("Data Engineer", base + "Du kommer successivt ta större ansvar och arbeta tillsammans med erfarna utvecklare.")
        assert "independent_day_one" in day1["hard_barriers"]
        assert day1["assessment"] in ("likely_inaccessible", "explicitly_inaccessible")
        assert not grad["hard_barriers"]
        assert grad["assessment"] == "likely_accessible"
        assert grad["score"] > day1["score"]

    def test_negated_years_requirement_swedish(self) -> None:
        text = (
            "Vi söker en nyfiken utvecklare till vårt datateam i Stockholm. "
            "Du behöver inte ha 3 års erfarenhet för att söka, vi värdesätter potential och vilja att utvecklas."
        )
        res = early_career.assess_rule_baseline("Utvecklare", text)
        assert not res["hard_barriers"]
        assert res["assessment"] == "explicitly_accessible"

    def test_contradiction_welcoming_language_cannot_override_hard_barrier(self) -> None:
        text = (
            "We welcome curious people who want to grow and learn! We value curiosity and the ability to learn. "
            "Requirements: You must have at least 5 years of professional experience and own the technical architecture."
        )
        res = early_career.assess_rule_baseline("Data Engineer", text)
        assert res["hard_barriers"], "5 years + architecture ownership must remain hard barriers"
        assert res["contradictions"], "Must track contradiction between welcoming language and mandatory barriers"
        assert res["assessment"] == "explicitly_inaccessible"
        assert early_career.compact_public_summary("Data Engineer", text) is None

    def test_missing_or_truncated_description_abstains(self) -> None:
        res = early_career.assess_rule_baseline("Software Engineer", "Short text.")
        assert res["assessment"] == "insufficient_evidence"
        assert early_career.compact_public_summary("Software Engineer", "Short text.") is None

    def test_opportunity_type_separates_student_from_employment(self) -> None:
        lia = early_career.assess_rule_baseline(
            "LIA Data Engineer",
            "Söker YH-student för LIA-praktik under våren. Du får egen mentor och ingen tidigare erfarenhet krävs.",
        )
        assert lia["opportunity_type"] == "lia"
        # Student/LIA must not be promoted into regular-employment junior-friendly recommendations
        assert early_career.compact_public_summary("LIA Data Engineer", "Söker YH-student för LIA-praktik. Ingen tidigare erfarenhet krävs.") is None

        grad = early_career.assess_rule_baseline(
            "Graduate Program - Data & AI",
            "Our graduate program welcomes recent graduates. Structured onboarding and dedicated mentor included.",
        )
        assert grad["opportunity_type"] == "graduate_program"
        assert grad["assessment"] == "explicitly_accessible"

    def test_profile_sensitivity_a_vs_b_vs_c(self) -> None:
        text = (
            "Vi söker en analytiker till Stockholm. "
            "Krav: 2 års arbetslivserfarenhet av SQL och BI. "
            "Du arbetar nära erfarna kollegor med strukturerad introduktion."
        )
        pa = early_career.assess_rule_baseline("Data Analyst", text, profile="A")
        pb = early_career.assess_rule_baseline("Data Analyst", text, profile="B")
        pc = early_career.assess_rule_baseline("Data Analyst", text, profile="C")
        assert pa["hard_barriers"], "Profile A (0 yr) should see 2 yr requirement as barrier"
        assert not pb["hard_barriers"], "Profile B (early career) allows <=2 yr"
        assert not pc["hard_barriers"], "Profile C (1-3 yr) allows <=3 yr"
        assert pc["score"] >= pb["score"] > pa["score"]

    def test_verbatim_quote_offset_and_pii_redaction(self) -> None:
        text = (
            "Vi söker en utvecklare till vårt team i Göteborg. "
            "Du kommer att arbeta tillsammans med erfarna utvecklare och successivt ta större ansvar. "
            "Kontakta oss på test.person@example.com eller 070-123 45 67."
        )
        res = early_career.extract_evidence("Utvecklare", text)
        assert res["evidence"]
        for ev in res["evidence"]:
            assert text[ev["start"]:ev["end"]] == ev["text"], "Quote must be exact verbatim substring at [start:end]"
        pub = early_career.compact_public_summary("Utvecklare", text)
        assert pub is not None
        assert "@" not in pub["quote"] and "070" not in pub["quote"]
        assert pub["model_version"] == early_career.MODEL_VERSION

    def test_cache_key_invalidates_on_content_change(self) -> None:
        k1 = early_career.content_cache_key("Data Engineer", "Text A")
        k2 = early_career.content_cache_key("Data Engineer", "Text B")
        assert k1 != k2 and len(k1) == 16
