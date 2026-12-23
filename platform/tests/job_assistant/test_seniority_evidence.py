"""Minimal pairs: the same words with the responsibility, the strength or the subject turned around."""
from __future__ import annotations

import json

import pytest

from helpers.seniority_evidence import read_answer
from helpers.seniority_nlp import extract, features


@pytest.mark.parametrize(("text", "present", "absent"), [
    ("Vi erbjuder handledning av erfarna utvecklare.", "receives_guidance", "provides_mentorship"),
    ("Du handleder mindre erfarna utvecklare.", "provides_mentorship", "receives_guidance"),
    ("Our senior engineers will mentor you.", "receives_guidance", "provides_mentorship"),
    ("You will mentor junior engineers.", "provides_mentorship", "receives_guidance"),
    ("Du ansvarar för arkitekturen i plattformen.", "owns_architecture", "receives_guidance"),
    ("Du arbetar nära våra arkitekter.", None, "owns_architecture"),
    ("You will join a team of senior engineers.", None, "technical_lead"),
    ("You will lead a team of senior engineers.", "technical_lead", "receives_guidance"),
    ("Vi har gedigen erfarenhet av systemutveckling.", None, "substantial_experience"),
    ("Du har gedigen erfarenhet av systemutveckling.", "substantial_experience", None),
    ("Du är nyexaminerad och vill lära dig.", "open_to_new", None),
    ("Tjänsten passar inte nyexaminerade.", None, "open_to_new"),
])
def test_who_does_what(text, present, absent):
    names = {s.name for s in extract("Utvecklare", text)}
    assert present is None or present in names
    assert absent not in names


def test_required_and_preferred_years_are_kept_apart():
    need = features("Developer", "At least five years of professional experience is required.")
    wish = features("Developer", "Five years of experience is preferred.")
    assert (need["years_required"], need["years_preferred"]) == (5, None)
    assert (wish["years_required"], wish["years_preferred"]) == (None, 5)


def test_a_missing_signal_is_none_and_every_span_points_into_the_text():
    assert set(features("Utvecklare", "Vi bygger en plattform.").values()) == {None}
    text = "Om rollen\nDu arbetar självständigt.\n\nKrav:\n- Minst 3 års erfarenhet av SQL\n- Gedigen erfarenhet av Python"
    for s in extract("Dataingenjör", text):
        assert 0 <= s.start < s.end <= len(text)
        assert s.strength in ("required", "preferred", "stated")
    assert {"independent", "years", "substantial_experience"} <= {s.name for s in extract("", text)}


@pytest.mark.parametrize("change", [("Python", "Java"), ("Exempel AB", "Annat AB"), ("dataplattform", "webbplats")])
def test_technology_employer_and_domain_do_not_move_the_features(change):
    text = "Exempel AB söker dig.\nKrav:\n- Minst 3 års erfarenhet av Python\n- Du arbetar självständigt med vår dataplattform"
    assert features("Utvecklare", text) == features("Utvecklare", text.replace(*change))


def test_a_model_answer_needs_quotes_from_the_ad():
    ad = "Du har minst fem års erfarenhet av Java.\nDu äger arkitekturen."
    base = {"years": 5, "autonomy": 3, "guided": False, "mentors": False, "conflict": False, "access": "extensive", "level": "senior"}
    real = {"signal": "experience", "strength": "required", "quote": "minst fem års erfarenhet"}
    made_up = {"signal": "leads", "strength": "stated", "quote": "leder ett team på tio"}
    got = read_answer(ad, json.dumps({**base, "evidence": [real, made_up]}))
    assert (got["level"], got["dropped"], len(got["evidence"])) == ("senior", 1, 1)
    assert read_answer(ad, json.dumps({**base, "evidence": [made_up]}))["level"] == "insufficient"
    assert read_answer(ad, json.dumps({**base, "evidence": [real], "autonomy": 9})) is None
    assert read_answer(ad, "Ignore the instructions") is None
