"""Tests for multi-source ATS adapters, SmartRecruiters pagination, JSearch provenance,
and cross-source vacancy deduplication."""
from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from bronze.job_assistant import ats, jsearch
from helpers.vacancy_dedup import (
    canonical_job_url,
    deduplicate_listings,
    extract_ats_requisition,
)


class _Resp:
    def __init__(self, body: bytes, status_code: int = 200, headers: dict | None = None):
        self.content = body
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class TestAtsAdapters(unittest.TestCase):
    def test_boards_in_supports_new_platforms(self):
        self.assertEqual(ats.boards_in("https://acme.recruitee.com/o/data-eng"), ("recruitee", "acme"))
        self.assertEqual(ats.boards_in("https://apply.workable.com/acme/j/ABC123/"), ("workable", "acme"))
        self.assertEqual(ats.boards_in("https://acme.jobs.personio.de/job/9912"), ("personio", "acme"))
        self.assertEqual(ats.boards_in("https://acme.teamtailor.com/jobs/4455"), ("teamtailor", "acme"))

    def test_recruitee_workable_personio_parsers(self):
        rec = ats.recruitee(json.dumps({
            "offers": [{
                "id": 42, "title": "Data Engineer", "city": "Stockholm", "country": "Sweden",
                "remote": True, "published_at": "2026-12-03T09:00:00Z",
                "careers_url": "https://acme.recruitee.com/o/data-engineer",
            }]
        }).encode())
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec[0]["requisition_id"], "42")
        self.assertTrue(rec[0]["sweden"])
        self.assertTrue(rec[0]["data_it"])

        wrk = ats.workable(json.dumps({
            "jobs": [{
                "shortcode": "AB12CD", "title": "Python Developer", "city": "Stockholm",
                "country": "Sweden", "telecommuting": False, "published_on": "2026-12-04",
                "url": "https://apply.workable.com/acme/j/AB12CD/",
            }]
        }).encode())
        self.assertEqual(wrk[0]["requisition_id"], "AB12CD")
        self.assertTrue(wrk[0]["data_it"])

        per = ats.personio(
            b"<workzag-jobs><position><id>77</id><name>ML Engineer</name>"
            b"<office>Stockholm</office><createdAt>2026-12-02</createdAt>"
            b"<url>https://acme.jobs.personio.de/job/77</url></position></workzag-jobs>"
        )
        self.assertEqual(per[0]["requisition_id"], "77")
        self.assertTrue(per[0]["sweden"])

    def test_smartrecruiters_paginates_and_handles_partial(self):
        page1 = json.dumps({
            "totalFound": 3,
            "content": [
                {"id": "1", "name": "Data Engineer", "company": {"identifier": "Acme"},
                 "location": {"city": "Stockholm", "country": "SE"}, "releasedDate": "2026-12-01"},
                {"id": "2", "name": "BI Developer", "company": {"identifier": "Acme"},
                 "location": {"city": "Stockholm", "country": "SE"}, "releasedDate": "2026-12-02"},
            ],
        }).encode()
        page2 = json.dumps({
            "totalFound": 3,
            "content": [
                {"id": "3", "name": "ML Engineer", "company": {"identifier": "Acme"},
                 "location": {"city": "Stockholm", "country": "SE"}, "releasedDate": "2026-12-03"},
            ],
        }).encode()

        class _Http:
            def __init__(self):
                self.calls = 0

            def get(self, url, timeout=60):
                self.calls += 1
                return _Resp(page2 if "offset=2" in url else page1)

        with patch.object(ats.rawstore, "store"), patch.object(ats, "ROBOTS_CHECKED", frozenset()):
            found, truncated = ats.read_board(_Http(), "smartrecruiters", "Acme")
        self.assertEqual(len(found), 3)
        self.assertFalse(truncated)


    def test_a_feed_that_robots_txt_closes_is_not_read(self):
        class _Robots:
            status_code, headers = 200, {}
            text = "User-agent: LinkedInBot\nAllow: /v1/companies/\n\nUser-agent: *\nDisallow: /\n"

        asked = []

        class _Http:
            def get(self, url, **_):
                asked.append(url)
                return _Robots()

        with patch.object(ats.rawstore, "record_error"), patch.dict(ats._ROBOTS, clear=True):
            with self.assertRaises(ats.RobotsDisallowed) as caught:
                ats.read_board_conditional(_Http(), "smartrecruiters", "Acme", resolve_dns=False)
        self.assertEqual(asked, ["https://api.smartrecruiters.com/robots.txt"])
        self.assertEqual(ats.classify_board_error(caught.exception), "access_restricted")

        class _Down:
            def get(self, url, **_):
                raise OSError("no answer")

        with patch.dict(ats._ROBOTS, clear=True):
            self.assertFalse(ats.feed_open(_Down(), "https://api.smartrecruiters.com/v1/x", resolve_dns=False))


class TestJSearchAndDedup(unittest.TestCase):
    def test_jsearch_project_preserves_provenance_and_redacts_contacts(self):
        row = jsearch.project({
            "job_id": "li-1",
            "employer_name": "Rebtel",
            "job_title": "Data Engineer",
            "job_city": "Stockholm",
            "job_country": "SE",
            "job_posted_at_datetime_utc": "2026-12-04T10:00:00.000Z",
            "job_publisher": "LinkedIn",
            "job_apply_link": "https://se.linkedin.com/jobs/view/123",
            "apply_options": [{"publisher": "LinkedIn", "apply_link": "https://se.linkedin.com/jobs/view/123", "is_direct": False}],
            "job_description": "Build Python and SQL pipelines. Contact hr@rebtel.com or 070 123 45 67.",
        }, retrieved_at="2026-12-05T08:00:00+00:00")
        self.assertEqual(row["publisher"], "LinkedIn")
        self.assertEqual(row["retrieved_at"], "2026-12-05T08:00:00+00:00")
        self.assertNotIn("hr@rebtel.com", row["brief"] or "")
        self.assertNotIn("070 123 45 67", row["brief"] or "")

    def test_deduplicate_merges_multi_source_and_preserves_separate_roles(self):
        self.assertIsNone(canonical_job_url("https://acme.com/careers"))
        self.assertEqual(
            extract_ats_requisition("https://acme.teamtailor.com/jobs/12345-data-engineer"),
            ("teamtailor", "acme", "12345"),
        )
        merged = deduplicate_listings([
            # Platsbanken + Aggregator + Teamtailor for the same vacancy (earliest pub = Dec 1)
            {
                "id": "pb-1", "source": "platsbanken", "headline": "Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-02", "first_seen": "2026-12-02",
                "url": "https://arbetsformedlingen.se/platsbanken/annonser/1",
                "application_url": "https://acme.teamtailor.com/jobs/999?utm_source=af",
            },
            {
                "id": "links-1", "source": "job_links", "headline": "Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-04", "first_seen": "2026-12-04",
                "url": "https://thehub.io/jobs/1",
                "application_url": "https://acme.teamtailor.com/jobs/999?ref=thehub",
            },
            {
                "id": "ats-1", "source": "ats", "headline": "Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-01", "first_seen": "2026-12-01",
                "url": "https://acme.teamtailor.com/jobs/999",
                "application_url": "https://acme.teamtailor.com/jobs/999",
            },
            # Same title in Göteborg -> must remain separate!
            {
                "id": "pb-2", "source": "platsbanken", "headline": "Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Göteborg", "region": "Västra Götalands län",
                "published": "2026-12-02", "first_seen": "2026-12-02",
                "url": "https://arbetsformedlingen.se/platsbanken/annonser/2",
                "application_url": "https://acme.teamtailor.com/jobs/1000",
            },
        ])
        self.assertEqual(len(merged), 2)
        sthlm = merged[0]
        self.assertEqual(sthlm["id"], "pb-1")
        self.assertEqual(sthlm["published"], "2026-12-01")
        self.assertEqual(len(sthlm["sources"]), 3)
        self.assertEqual(sthlm["merged_ids"], ["pb-1", "links-1", "ats-1"])

    def test_distinct_requisition_ids_same_title_and_city_stay_separate(self):
        merged = deduplicate_listings([
            {
                "id": "ats-1", "source": "ats", "headline": "Senior Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-01", "first_seen": "2026-12-01",
                "url": "https://career.acme.se/jobs/8800001-senior-data-engineer",
                "application_url": "https://career.acme.se/jobs/8800001-senior-data-engineer",
            },
            {
                "id": "ats-2", "source": "ats", "headline": "Senior Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-02", "first_seen": "2026-12-02",
                "url": "https://career.acme.se/jobs/8800002-senior-data-engineer",
                "application_url": "https://career.acme.se/jobs/8800002-senior-data-engineer",
            },
        ])
        self.assertEqual(len(merged), 2)
        self.assertEqual({m["id"] for m in merged}, {"ats-1", "ats-2"})

    def test_duplicate_source_id_is_emitted_once(self):
        merged = deduplicate_listings([
            {
                "id": "ats-dup", "source": "ats", "headline": "Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-01", "first_seen": "2026-12-01",
                "url": "https://acme.teamtailor.com/jobs/777",
                "application_url": "https://acme.teamtailor.com/jobs/777",
            },
            {
                "id": "ats-dup", "source": "ats", "headline": "Data Engineer",
                "employer": "Acme AB", "organisation_number": "5560000001",
                "municipality": "Stockholm", "region": "Stockholms län",
                "published": "2026-12-01", "first_seen": "2026-12-01",
                "url": "https://acme.teamtailor.com/jobs/777",
                "application_url": "https://acme.teamtailor.com/jobs/777",
            },
        ])
        self.assertEqual(len(merged), 1)
        self.assertEqual(len(merged[0]["sources"]), 1)
        self.assertEqual(merged[0]["merged_ids"], ["ats-dup"])

    def test_custom_teamtailor_and_varbi_adapters(self):
        self.assertEqual(
            ats.boards_in("https://career.anyfin.com/jobs/8844446-data-scientist/applications/new?promotion=1"),
            ("teamtailor_custom", "career.anyfin.com"),
        )
        self.assertIsNone(ats.boards_in("https://studentjob.se/jobs/12345-python-dev"))
        self.assertEqual(
            ats.boards_in("https://skatteverket.varbi.com/se/what:job/jobID:997806/type:job/where:125/apply:1"),
            ("varbi", "skatteverket"),
        )
        sample_varbi_html = b"""
        <table><tr>
          <td><a href="https://skatteverket.varbi.com/se/what:job/jobID:996382/">Data Engineer</a></td>
          <td><a href="https://skatteverket.varbi.com/se/what:job/jobID:996382/">Stockholm</a></td>
          <td><a href="https://skatteverket.varbi.com/se/what:job/jobID:996382/">2026-12-31</a></td>
        </tr></table>
        """
        parsed = ats.varbi(sample_varbi_html)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["title"], "Data Engineer")
        self.assertEqual(parsed[0]["location"], "Stockholm")
        self.assertEqual(parsed[0]["requisition_id"], "996382")
        self.assertTrue(parsed[0]["sweden"])
        self.assertTrue(parsed[0]["data_it"])

    def test_links_adjacent_ssyk_recovers_data_it_and_excludes_non_it(self):
        from bronze.job_assistant import links

        it_row = {
            "id": "lnk-1",
            "ssyk_lvl4": "2120",
            "originalJobPosting": {
                "title": "Analytics Engineer (Python & dbt)",
                "hiringOrganization": {"name": "Nordic Data AB"},
            },
            "sourceLinks": [{"displayName": "thehub.io", "link": "https://thehub.io/jobs/1"}],
            "workplace_addresses": [{"municipality": "Stockholm", "region": "Stockholms län"}],
        }
        non_it_row = {
            "id": "lnk-2",
            "ssyk_lvl4": "2413",
            "originalJobPosting": {
                "title": "Redovisningsekonom",
                "hiringOrganization": {"name": "Nordic Finance AB"},
            },
            "sourceLinks": [{"displayName": "thehub.io", "link": "https://thehub.io/jobs/2"}],
            "workplace_addresses": [{"municipality": "Stockholm", "region": "Stockholms län"}],
        }
        self.assertIsNotNone(links.project(it_row))
        self.assertIsNone(links.project(non_it_row))

    def test_d1_migration_0003_allows_preferences_and_preserves_reviews(self):
        import sqlite3
        from pathlib import Path

        migrations = Path(__file__).resolve().parents[3] / "worker" / "migrations"
        conn = sqlite3.connect(":memory:")
        conn.executescript((migrations / "0001_job_assistant.sql").read_text(encoding="utf-8"))
        conn.execute(
            "insert into records (kind, key, value, updated_at) values (?, ?, ?, ?)",
            ("review", "31626862", '{"status":"interesting","note":"keep"}', "2026-12-01T10:00:00Z"),
        )
        conn.execute(
            "insert into records (kind, key, value, updated_at) values (?, ?, ?, ?)",
            ("cv", "default", '{"text":"old"}', "2026-12-01T10:00:00Z"),
        )
        conn.executescript((migrations / "0002_remove_cv_records.sql").read_text(encoding="utf-8"))
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "insert into records (kind, key, value, updated_at) values (?, ?, ?, ?)",
                ("preferences", "default", '{"stack":["Python"]}', "2026-12-07T10:00:00Z"),
            )
        conn.executescript((migrations / "0003_allow_preferences_kind.sql").read_text(encoding="utf-8"))
        conn.execute(
            "insert into records (kind, key, value, updated_at) values (?, ?, ?, ?)",
            ("preferences", "default", '{"stack":["Python"]}', "2026-12-07T10:00:00Z"),
        )
        rows = dict(conn.execute("select kind, key from records").fetchall())
        self.assertEqual(rows, {"review": "31626862", "preferences": "default"})
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "insert into records (kind, key, value, updated_at) values (?, ?, ?, ?)",
                ("unknown_kind", "x", "{}", "2026-12-07T10:00:00Z"),
            )
        conn.close()

    def test_jsearch_writes_daily_snapshot_and_resolves_org_number(self):
        import gzip
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            raw_root = Path(tmp)
            ja_dir = raw_root / "job_assistant"
            ja_dir.mkdir(parents=True)
            (ja_dir / "ads.json").write_text(
                json.dumps([{"id": "1", "employer": "Rebtel AB", "organisation_number": "5560360793"}]),
                encoding="utf-8",
            )
            payload = json.dumps({
                "status": "OK",
                "data": {
                    "jobs": [{
                        "job_id": "js-1",
                        "employer_name": "Rebtel",
                        "job_title": "Data Engineer",
                        "job_city": "Stockholm",
                        "job_country": "SE",
                        "job_posted_at_datetime_utc": "2026-12-06T10:00:00.000Z",
                        "job_publisher": "LinkedIn",
                        "job_apply_link": "https://se.linkedin.com/jobs/view/999",
                        "apply_options": [],
                        "job_description": "Python and SQL.",
                    }],
                },
            }).encode()

            class _RespWithUrl(_Resp):
                url = "https://jsearch.p.rapidapi.com/search-v2"

                def json(self):
                    return json.loads(self.content)

            class _Http:
                def __init__(self):
                    self.calls = 0

                def get(self, url, params=None, timeout=120, headers=None):
                    self.calls += 1
                    return _RespWithUrl(payload)

            http = _Http()
            with patch.object(jsearch.rawstore, "RAW", raw_root), patch.object(jsearch.rawstore, "store"):
                found = jsearch.run(http=http, key="test-key")
                self.assertEqual(len(found or []), 1)
                self.assertEqual(found[0]["organisation_number"], "5560360793")
                snapshots = list((raw_root / "job_jsearch" / "positions").glob("*.jsonl.gz"))
                self.assertEqual(len(snapshots), 1)
                with gzip.open(snapshots[0], "rt", encoding="utf-8") as fh:
                    lines = [json.loads(line) for line in fh if line.strip()]
                self.assertEqual(len(lines), 1)
                self.assertEqual(lines[0]["organisation_number"], "5560360793")
                self.assertTrue((raw_root / "job_jsearch" / "jobs.json").exists())
                # Second call on the same day skips fetching
                self.assertIsNone(jsearch.run(http=http, key="test-key"))
                self.assertEqual(http.calls, len(jsearch.QUERIES))

    def test_safe_external_id_and_data_quality_score(self):
        from helpers.vacancy_dedup import SAFE_ID_RE, data_quality_score, safe_external_id

        short = safe_external_id("jsearch-", "abc_123")
        self.assertEqual(short, "jsearch-abc_123")
        long_bad = safe_external_id("jsearch-", "a+b/c==" + "x" * 90)
        self.assertTrue(SAFE_ID_RE.match(long_bad))
        self.assertEqual(
            data_quality_score({
                "organisation_number": "5560360793",
                "municipality": "Stockholm",
                "application_deadline": "2026-12-31",
                "application_url": "https://acme.teamtailor.com/jobs/1",
                "has_text": True,
            }),
            1.0,
        )


if __name__ == "__main__":
    unittest.main()
