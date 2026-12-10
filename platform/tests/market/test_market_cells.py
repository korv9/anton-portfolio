"""ingest_market.cells on the occupation shapes the archives write.

The 2020 and 2021 archives give some ads an occupation field and group whose values are all
null (2021 ad 24931714; 2020 ads carry only a legacy occupation id). Such an ad counts with
null occupation keys and keeps its month and county, the same whether the taxonomy value is
an object or a list of objects.
"""
from bronze.jobtech.ingest_market import cells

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
