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
    ("Junior IT-support (ingen tidigare erfarenhet krävs)", ""),
    ("Junior AI-utvecklare", "Du är tidigt i din karriär med upp till cirka två års erfarenhet."),
    ("Junior Test Engineer", "Up to 3 years of relevant experience through employment or internships."),
    ("Systemutvecklare", "Nyexaminerad välkommen! Meriterande med 1-2 års erfarenhet."),
    ("Mjukvaruutvecklare", "Oavsett om du har flera års erfarenhet eller är i början av din karriär."),
])
def test_graduate(title, text):
    got = facts(title, text)
    assert got.get("graduate") is True
    assert got.get("senior") is None


def test_mentoring_junior_colleagues_is_not_junior_role():
    got = facts("Data Engineer", "Du coachar juniora kollegor och stöttar dina blivande kollegor.")
    assert got.get("junior") is None
    assert got.get("graduate") is None


def test_up_to_years_sets_zero_lower_bound():
    got = facts("Junior AI-utvecklare", "Upp till 2 års erfarenhet.")
    assert got.get("years_min") == 0
    assert got.get("years_max") == 2
    assert got.get("graduate") is True


def test_wide_year_ranges_are_not_classified_as_junior():
    assert facts("DevOps engineer", "Vi söker dig med 1-10 års erfarenhet.").get("experience_level") == "mid"
    assert facts("Fullstackutvecklare Java", "2-8 års erfarenhet krävs.").get("experience_level") == "senior"
    assert facts("IT Projektledare", "2-5 års erfarenhet av IT-projekt.").get("experience_level") == "mid"
    assert facts("Cloud Infrastructure Engineer", "Minst 3 års erfarenhet och mentor för juniora kollegor.").get("experience_level") == "mid"
    assert facts("Junior DevOps Engineer", "1-3 års erfarenhet.").get("experience_level") == "junior"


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
