"""The graduate fact: the ad itself says that new graduates may apply. It is not a level."""
import pytest

from helpers.job_roles import facts, graduate_welcome


@pytest.mark.parametrize("title, text, level", [
    ("Trainee inom data", "Ett år med rotation mellan team.", "junior"),
    ("Utvecklare", "Passar dig som är nyexaminerad.", None),
    ("Utvecklare", "Ingen tidigare erfarenhet krävs.", None),
    ("Software Engineer", "No prior experience required.", None),
    ("Junior AI-utvecklare", "Du är tidigt i din karriär med upp till cirka två års erfarenhet.", "junior"),
    ("Systemutvecklare", "Vi söker en relativt junior .NET-utvecklare.", "junior"),
    # Welcome beside a demand or another level: the level stays what it is, and the welcome is kept.
    ("Software Engineer Mid-level", "We also welcome recent graduates.", "mid"),
    ("Systemutvecklare", "Minst 2 års erfarenhet, men även nyexaminerade är välkomna.", None),
    ("Mjukvaruutvecklare", "Oavsett om du har flera års erfarenhet eller är i början av din karriär.", None),
    ("Utvecklare", "Tveka inte om du är nyexaminerad!", None),
    ("Utvecklare", "Tidigare erfarenhet är inget krav.", None),
    ("Utvecklare", "Vi rekryterar både nyexaminerade och erfarna.", None),
    ("Engineer", "Graduates are welcome to apply.", None),
    ("Embedded Engineer", "We are looking for both junior and senior candidates.", None),
    ("Platform Engineer", "Vi välkomnar ansökningar på alla nivåer – junior, mellan eller senior.", None),
])
def test_graduates_are_welcome_whatever_the_level(title, text, level):
    got = facts(title, text)
    assert got.get("graduate") is True
    assert got.get("experience_level") == level
    assert got["graduate_quote"].lower() in f"{title} {text}".lower()


def test_the_whole_sentence_is_evidence_and_only_the_words_are_published():
    text = "Om oss. Hör av dig till Anna Svensson om du är nyexaminerad. Vi ses!"
    assert graduate_welcome("Utvecklare", text) == ("Hör av dig till Anna Svensson om du är nyexaminerad.", "nyexaminerad")
    assert facts("Utvecklare", text)["graduate_quote"] == "nyexaminerad"

    text = "Vi söker en kollega till Anna Svensson, senior, och Per Ek, junior."
    assert facts("Utvecklare", text)["graduate_quote"] == "junior"


def test_a_long_run_of_spaces_is_read_quickly():
    import time
    start = time.monotonic()
    facts("Utvecklare", "junior" + " " * 20_000 + "x")
    assert time.monotonic() - start < 2


def test_up_to_years_sets_zero_lower_bound():
    got = facts("Junior AI-utvecklare", "Upp till 2 års erfarenhet.")
    assert got.get("years_min") == 0
    assert got.get("years_max") == 2


def test_wide_year_ranges_are_not_classified_as_junior():
    assert facts("DevOps engineer", "Vi söker dig med 1-10 års erfarenhet.").get("experience_level") == "mid"
    assert facts("Fullstackutvecklare Java", "2-8 års erfarenhet krävs.").get("experience_level") == "senior"
    assert facts("IT Projektledare", "2-5 års erfarenhet av IT-projekt.").get("experience_level") == "mid"
    assert facts("Cloud Infrastructure Engineer", "Minst 3 års erfarenhet och mentor för juniora kollegor.").get("experience_level") == "mid"
    assert facts("Junior DevOps Engineer", "1-3 års erfarenhet.").get("experience_level") == "junior"


@pytest.mark.parametrize("title, text", [
    ("Junior utvecklare", "Minst 2 års erfarenhet av Java."),  # junior, but nobody says graduates may apply
    ("Data Engineer", "Du coachar juniora kollegor och stöttar dina blivande kollegor."),
    ("Data Engineer", "Hos oss möter du både juniora och seniora kollegor."),
    ("Data Engineer", "Rollen passar inte dig som är nyexaminerad."),
    ("Data Engineer", "Du behöver inte ha erfarenhet av allt."),
    ("Data Engineer", "Oavsett om du tar ditt första steg i karriären hjälper vi dig att nå dina karriärmål."),
    ("Projektledare", "Vem vi söker: du har kommit förbi juniorstadiet."),
    ("Data Scientist", "Master's or graduate degree in statistics."),
    ("Senior Trainee Lead", ""),
    ("Backend Engineer", "We are looking for a senior engineer to mentor junior developers. Minimum 5 years of experience."),
    ("Utvecklare", "Vi söker en erfaren utvecklare som vill coacha våra juniora."),
    ("Utvecklare", "Tjänsten vänder sig inte till dig som är nyexaminerad."),
    ("Utvecklare", "Detta är ingen tjänst för nyexaminerade."),
    ("Utvecklare", "Nyexaminerade kan tyvärr inte komma ifråga."),
    ("Engineer", "We don't hire recent graduates."),
    ("Utvecklare", "Ingen erfarenhet krävs av branschen, men minst fem år som utvecklare."),
    ("Graduate Recruiter", ""),
    ("Data Engineer", ""),
])
def test_no_welcome(title, text):
    got = facts(title, text)
    assert got.get("graduate") is None and "graduate_quote" not in got
