"""The graduate (true junior) fact: no senior title, no experience asked beyond a range from zero,
and a junior word in the title or new-graduate wording in the text."""
import pytest

from helpers.job_roles import facts


@pytest.mark.parametrize("title, text", [
    ("Junior Data Engineer", ""),
    ("Junior Data Engineer", "Har du 0-2 års erfarenhet?"),
    ("Trainee inom data", "Ett år med rotation mellan team."),
    ("Utvecklare", "Passar dig som är nyexaminerad."),
    ("Utvecklare", "Ingen tidigare erfarenhet krävs."),
    ("Software Engineer", "No prior experience required."),
    ("Data Analyst", "Our graduate program starts in August."),
])
def test_graduate(title, text):
    assert facts(title, text).get("graduate") is True


@pytest.mark.parametrize("title, text", [
    ("Junior Data Engineer", "Vi söker dig med 1-3 års erfarenhet."),
    ("Junior utvecklare", "Minst 2 års erfarenhet av Java."),
    ("Junior utvecklare", "Du har flera års erfarenhet av SQL."),
    ("Data Engineer", "Du coachar juniora kollegor."),
    ("Utvecklare", "Dina blivande kollegor sitter i Linköping."),
    ("Data Scientist", "Master's or graduate degree in statistics."),
    ("Senior Trainee Lead", ""),
    ("Data Engineer", ""),
])
def test_not_graduate(title, text):
    assert facts(title, text).get("graduate") is None
