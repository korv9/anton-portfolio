"""The seniority benchmark: signals, masking, splits, thresholds and metrics, on synthetic text."""
import numpy as np
import pandas as pd
import pytest

from helpers.seniority_nlp import (
    MASK, assign_split, cluster_bootstrap, focus_text, kappa, language, mask, metrics, near_duplicates, rule_level,
    sections, wilson,
)
from silver.job_assistant import seniority_benchmark as bench


@pytest.mark.parametrize("text, level", [
    # An opening for graduates is often one of several, so it stops a level instead of giving one.
    ("Du är nyexaminerad eller har några års erfarenhet.", None),
    ("Du behöver inte ha tidigare arbetslivserfarenhet.", None),
    # Mentorship has a direction: giving it is no junior vacancy, and receiving it is no senior one.
    ("Du kommer att handleda juniora utvecklare.", None),
    ("Du kommer att få handledning av erfarna utvecklare.", None),
    # The employer's experience, the team and wishes are not demands on the candidate.
    ("Vi har över 30 års gedigen erfarenhet inom branschen.", None),
    ("Du blir en del av vårt seniora utvecklingsteam.", None),
    ("Dokumenterad erfarenhet av Azure är meriterande.", None),
    ("Du har dokumenterad erfarenhet av systemutveckling.", None),
    ("You have solid professional experience of Java.", None),
    ("Du har gedigen erfarenhet av backend.\nDu sätter den tekniska riktningen.", "senior"),
    ("5+ years in the software industry.", "senior"),
    ("Du har några års erfarenhet inom it.", "mid"),
    ("Since launching 11 years ago, we have grown.", None),
    # Contradicting demands give no level.
    ("Du är nyexaminerad.\nDu har mångårig och gedigen erfarenhet av arkitektur.", None),
    ("", None),
])
def test_rule_level(text, level):
    assert rule_level("Utvecklare", text)[0] == level


def test_a_placement_or_degree_project_is_for_students():
    for title in ("Praktikplats - Anläggning", "Webbutvecklare (LIA) React", "Master thesis: anomaly detection", "Exjobb inom AI"):
        assert rule_level(title, "Du har gedigen erfarenhet av Java.")[0] == "junior", title
    assert rule_level("Internal tools developer", "Du kan Java.")[0] is None


def test_rules_skip_what_the_employer_offers_and_says_about_itself():
    text = "Om oss\nGedigen erfarenhet av it.\nVi erbjuder\nDokumenterad erfarenhet i teamet.\nKvalifikationer\nEn relevant utbildning."
    assert rule_level("Utvecklare", text) == (None, None)
    assert [k for k, _ in sections(text)] == ["employer", "employer", "offer", "offer", "requirements", "requirements"]
    assert "utbildning" in focus_text("Utvecklare", text) and "teamet" not in focus_text("Utvecklare", text)


def test_masking_leaves_no_level_word_or_year():
    for text in ("Senior utvecklare, minst 5 års erfarenhet", "Junior developer with 1-3 years of experience",
                 "Nyexaminerad trainee, flerårig erfarenhet", "Principal engineer, several years, early-career"):
        assert not MASK.search(mask(text)), mask(text)
    assert "erfarenhet" in mask("minst 5 års erfarenhet")


def test_language():
    assert language("Vi söker dig som är utvecklare och har arbetat med det") == "sv"
    assert language("We are looking for you to work with the team on our platform") == "en"
    assert language("Entwickler gesucht für München") == "other"


def test_an_employer_never_lands_on_both_sides():
    groups = [f"org{i % 37}" for i in range(400)]
    split = assign_split(groups, 0.6, 1)
    assert not {g for g, s in zip(groups, split) if s == "dev"} & {g for g, s in zip(groups, split) if s == "test"}
    assert (split == assign_split(groups, 0.6, 1)).all() and 0.5 < (split == "test").mean() < 0.7


def test_reposts_are_found_as_duplicates():
    ad = " ".join(f"ord{i}" for i in range(120))
    assert near_duplicates([ad + " ny kontakt", "helt annan annons om något annat här"], [ad]).tolist() == [True, False]


def test_leaking_ads_leave_the_training_pool(tmp_path):
    body = [" ".join(f"w{i}x{j}" for j in range(80)) for i in range(60)]
    level = ["junior", "mid", "senior"] * 20
    pool = pd.DataFrame({"org": [f"o{i}" for i in range(60)], "title": [f"t{i}" for i in range(60)], "text": body, "rule": level})
    sample = pd.DataFrame({"id": ["a", "b"], "org": ["o0", "new"], "title": ["x", "y"], "cohort": ["C", "C"],
                           "text": ["helt egen text i den här annonsen", body[1]]})
    pool.to_parquet(tmp_path / "pool.parquet")
    sample.to_parquet(tmp_path / "sample.parquet")
    pd.DataFrame({"id": ["a", "b"], "level": ["junior", "unspecified"]}).to_parquet(tmp_path / "labels.parquet")
    d = bench.load(tmp_path)
    used = set(d["train"].org) | set(d["masked"].org)
    assert d["excluded"] == 2 and not used & {"o0", "o1"}  # the same employer, and a repost by another
    assert not set(d["train"].org) & set(d["masked"].org)
    alone = pd.read_parquet(tmp_path / "sample.parquet")
    assert d["sample"].split.tolist()[:2] == assign_split(alone.org, 0.6, bench.SEED).tolist()  # cohort D moves nobody
    assert d["sample"].truth.tolist()[0] == "junior" and pd.isna(d["sample"].truth[1])


def test_thresholds_need_precision_on_enough_ads_and_otherwise_abstain():
    scores = np.array([[0.9 - i / 100, 0.05, 0.05] for i in range(20)])
    truth = ["junior"] * 10 + [None] * 10
    th = bench.choose_thresholds(scores, truth)
    assert bench.decide(scores, th) == ["junior"] * 11 + [None] * 9  # 10 of 11 is still 90%
    assert th["mid"] == th["senior"] == 2.0
    assert bench.choose_thresholds(scores[:5], ["junior"] * 5)["junior"] == 2.0  # five ads prove nothing


def test_metrics_count_a_level_without_evidence_as_an_error():
    m = metrics(["junior", "senior", None, "mid"], ["junior", "mid", "junior", None])
    assert m["per_class"]["junior"]["precision"] == 0.5 and m["per_class"]["junior"]["recall"] == 1
    assert m["coverage"] == 0.75 and m["correct"] == 1 and m["accepted"] == 3
    assert m["per_class"]["junior"]["false_positive_rate"] == pytest.approx(1 / 3)
    assert sum(map(sum, m["confusion"])) == 4
    assert metrics([None], [None])["accepted_precision"] is None


def test_intervals_and_agreement():
    low, high = wilson(9, 10)
    assert 0.55 < low < 0.6 and high > 0.98
    assert cluster_bootstrap(["a", "a", "b"], lambda i: float(len(i)), 50, 1) == cluster_bootstrap(["a", "a", "b"], lambda i: float(len(i)), 50, 1)
    assert kappa(["x", "y"], ["x", "y"]) == 1 and kappa(["x", "x", "y", "y"], ["x", "y", "x", "y"]) == 0


def test_cache_key_follows_model_text_and_preprocessing(tmp_path, monkeypatch):
    made = []

    def make():
        made.append(1)
        return np.zeros(1)

    for name, texts in (("m", ["a"]), ("m", ["a"]), ("m", ["b"]), ("n", ["a"])):
        bench.cached(tmp_path, "emb", name, texts, make)
    assert len(made) == 3
    monkeypatch.setattr(bench, "PREPROCESSING_VERSION", "next")
    bench.cached(tmp_path, "emb", "m", ["a"], make)
    assert len(made) == 4
