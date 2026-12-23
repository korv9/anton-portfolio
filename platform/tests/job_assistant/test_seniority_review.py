from __future__ import annotations

import pandas as pd
import pytest

from silver.job_assistant.seniority_review import build, merge


def test_the_page_is_blind_and_an_ad_cannot_break_out_of_it():
    ads = pd.DataFrame([{"id": "1", "title": "Utvecklare", "text": "</script><script>alert(1)</script>", "level": "SECRET-LABEL"}])
    page = build(ads)
    assert "SECRET-LABEL" not in page and "<script>alert" not in page and "__" not in page.split("application/json", 1)[1]


def test_merge_keeps_finished_labels_and_their_provenance():
    found = {"batch": "b", "guide": 2, "method": "human", "labels": {"1": {"level": "mid", "access": "possible"}, "2": {"skipped": True}}}
    got = merge(found)
    assert got.id.tolist() == ["1"] and got.method.tolist() == ["human"]
    with pytest.raises(ValueError):
        merge({**found, "method": "model"})
    with pytest.raises(ValueError):
        merge({**found, "labels": {"1": {"level": "expert"}}})
