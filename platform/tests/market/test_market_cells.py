"""ingest_market.cells on the occupation shapes the archives write.

The 2020 and 2021 archives give some ads an occupation field and group whose values are all
null (2021 ad 24931714; 2020 ads carry only a legacy occupation id). Such an ad counts with
null occupation keys and keeps its month and county, the same whether the taxonomy value is
an object or a list of objects.
"""
import json
import zipfile

import pytest

from bronze.jobtech.ingest_market import cells, count

EMPTY = {"concept_id": None, "label": None, "legacy_ams_taxonomy_id": None}
GROUP = {"concept_id": "DJh5_yyF_hEM", "label": "Mjukvaru- och systemutvecklare m.fl.",
         "legacy_ams_taxonomy_id": "2512"}
FIELD = {"concept_id": "apaJ_2ja_LuF", "label": "Data/IT", "legacy_ams_taxonomy_id": "3"}


def ad(field, group):
    return {"id": "24931714", "publication_date": "2021-07-01T00:00:10",
            "occupation_field": field, "occupation_group": group,
            "occupation": {"concept_id": "DHo9_qpj_owx", "label": "Personalansvarig",
                           "legacy_ams_taxonomy_id": "401"},
            "workplace_address": {"region": "Västra Götalands län"},
            "employment_type": {"label": "Vanlig anställning"}, "experience_required": None}


def test_archive_without_occupation_counts_with_null_keys():
    ads_key, conditions_key, vacancies = cells(ad(EMPTY, EMPTY))
    assert ads_key == ("2021-07", None, None, None, None, None, "Västra Götalands län")
    assert conditions_key == ("2021-07", None, "Vanlig anställning", None, None)
    assert vacancies == 1


def test_object_and_list_shapes_count_alike():
    for field, group in ((EMPTY, EMPTY), (FIELD, GROUP)):
        assert cells(ad(field, group)) == cells(ad([field], [group]))
    assert cells(ad(FIELD, GROUP))[0][1:6] == (
        "apaJ_2ja_LuF", "Data/IT", "DJh5_yyF_hEM", "2512", "Mjukvaru- och systemutvecklare m.fl.")


def test_unknown_optional_shapes_are_not_stringified_as_categories():
    item = ad("unknown", [None, "bad", {**GROUP, "legacy_ams_taxonomy_id": 2512}])
    item.update(number_of_vacancies=" 12 ", experience_required="unknown",
                workplace_address={"region": ["region"]}, working_hours_type=7)
    ads, conditions, vacancies = cells(item)
    assert ads == ("2021-07", None, None, GROUP["concept_id"], "2512", GROUP["label"], None)
    assert conditions == ("2021-07", None, "Vanlig anställning", None, None)
    assert vacancies == 12


def test_archive_rejects_corruption_or_missing_keys_and_counts_each_id_once(tmp_path):
    path = tmp_path / "2021.zip"
    path.write_bytes(b"not a zip")
    with pytest.raises(zipfile.BadZipFile):
        count(path)

    def archive(*rows):
        with zipfile.ZipFile(path, "w") as file:
            file.writestr("2021.jsonl", "\n".join(map(json.dumps, rows)))

    item = ad(None, None)
    for bad in ({"id": None}, {"id": []}, {"publication_date": "2021-02-31"}):
        archive(item | bad)
        with pytest.raises(ValueError, match="JobTech ad"):
            count(path)
    archive()
    with pytest.raises(ValueError, match="no ads"):
        count(path)
    archive(item, item | {"id": int(item["id"])})
    ads, conditions, stats = count(path)
    assert stats == {"ads_read": 2, "duplicates": 1, "ads": 1}
    assert list(ads.values()) == list(conditions.values()) == [[1, 1]]
