"""platform/gold/allegora/export_law_corpora.py: the AI Act split per paragraph and point."""
import duckdb

from gold.allegora import export_law_corpora
from gold.allegora.export_law_corpora import ai_act_chunks, split_provision, title

EN = """1. The following AI practices shall be prohibited:
(a) the first practice;
(h) the use of systems, unless strictly necessary for one of the following objectives:
(i) the targeted search;
(ii) the prevention;
(iii) the localisation.
Point (h) of the first subparagraph is without prejudice to Article 9.
2. Second paragraph."""

SV = """1. Följande ska vara förbjudna:
a) Det första.
b) Det andra.
ba) Det insatta.
c) Det tredje."""


def test_paragraphs_points_and_roman_subpoints():
    parts = dict(split_provision("art_5", EN, "en"))
    assert list(parts) == ["art_5-1", "art_5-1-a", "art_5-1-h", "art_5-2"]
    assert parts["art_5-1-h"].endswith("(iii) the localisation.")
    assert parts["art_5-1"].endswith("without prejudice to Article 9.")


def test_inserted_points_and_titles():
    parts = dict(split_provision("art_5", SV, "sv"))
    assert list(parts) == ["art_5-1", "art_5-1-a", "art_5-1-b", "art_5-1-ba", "art_5-1-c"]
    assert title("art_5-1-a", "en", "Prohibited AI practices") == \
        "Article 5(1)(a), Prohibited AI practices"
    assert title("art_5-1-a", "sv", "") == "Artikel 5.1 a"
    assert title("anx_III-1-a", "en", "") == "Annex III, point 1(a)"
    assert title("rct_12", "sv", "") == "Skäl 12"


def test_ai_act_chunks_reads_silver_duckdb_and_oj_recitals(tmp_path, monkeypatch):
    db_path = tmp_path / "portfolio.duckdb"
    with duckdb.connect(str(db_path)) as db:
        db.execute("create schema silver")
        db.execute("create table silver.int_ai_act_documents (celex varchar, is_current boolean, source_url varchar)")
        db.execute(
            "create table silver.int_ai_act_provisions ("
            "version_celex varchar, language varchar, provision_id varchar, provision_kind varchar, "
            "position integer, title varchar, text varchar)"
        )
        db.execute(
            "insert into silver.int_ai_act_documents values "
            "('32024R1689', false, 'https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R1689'), "
            "('02024R1689-20260727', true, 'https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727')"
        )
        db.executemany(
            "insert into silver.int_ai_act_provisions values (?, ?, ?, ?, ?, ?, ?)",
            [
                ("32024R1689", "en", "art_1", "article", 0, "Old", "1. Old text."),
                ("02024R1689-20260727", "en", "art_1", "article", 0, "Subject matter'", "1. Current EN text."),
                ("02024R1689-20260727", "en", "anx_III", "annex", 1, "High-risk AI", "1. First point."),
                ("02024R1689-20260727", "sv", "art_1", "article", 0, "Innehåll", "1. Aktuell SV text."),
                ("02024R1689-20260727", "sv", "anx_III", "annex", 1, "AI-system", "1. Första punkten."),
            ],
        )
    acts = tmp_path / "raw" / "eu_ai_act" / "acts"
    acts.mkdir(parents=True)
    ns = 'xmlns="http://www.w3.org/1999/xhtml"'
    (acts / "32024R1689.en.xhtml").write_text(
        f'<html {ns}><body><div id="rct_1"><p class="oj-normal">(1) EN recital.</p></div></body></html>',
        encoding="utf-8",
    )
    (acts / "32024R1689.sv.xhtml").write_text(
        f'<html {ns}><body><div id="rct_1"><p class="oj-normal">(1) SV skäl.</p></div></body></html>',
        encoding="utf-8",
    )
    monkeypatch.setattr(export_law_corpora, "DATABASE", db_path)
    monkeypatch.setattr(export_law_corpora, "RAW", tmp_path / "raw")

    en = ai_act_chunks("en")
    assert en == [
        {
            "id": "art_1-1",
            "title": "Article 1(1), Subject matter",
            "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:02024R1689-20260727#art_1",
            "text": "1. Current EN text.",
            "lang": "en",
        },
        {
            "id": "anx_III-1",
            "title": "Annex III, point 1",
            "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:02024R1689-20260727#anx_III",
            "text": "1. First point.",
            "lang": "en",
        },
        {
            "id": "rct_1",
            "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32024R1689#rct_1",
            "title": "Recital 1",
            "text": "EN recital.",
            "lang": "en",
        },
    ]
    sv = ai_act_chunks("sv")
    assert sv == [
        {
            "id": "art_1-1",
            "title": "Artikel 1.1, Innehåll",
            "url": "https://eur-lex.europa.eu/legal-content/SV/TXT/HTML/?uri=CELEX:02024R1689-20260727#art_1",
            "text": "1. Aktuell SV text.",
            "lang": "sv",
        },
        {
            "id": "anx_III-1",
            "title": "Bilaga III, punkt 1",
            "url": "https://eur-lex.europa.eu/legal-content/SV/TXT/HTML/?uri=CELEX:02024R1689-20260727#anx_III",
            "text": "1. Första punkten.",
            "lang": "sv",
        },
        {
            "id": "rct_1",
            "url": "https://eur-lex.europa.eu/legal-content/SV/TXT/HTML/?uri=CELEX:32024R1689#rct_1",
            "title": "Skäl 1",
            "text": "SV skäl.",
            "lang": "sv",
        },
    ]
