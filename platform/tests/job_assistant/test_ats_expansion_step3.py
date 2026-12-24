"""Tests for Steg 3: Workday CXS, Jobylon, Breezy HR adapters, PII-redacted ATS text + skills,
SSRF protection, HTML board detection, and broader SSYK scope."""
from __future__ import annotations

import json
import pytest

from bronze.job_assistant import ats, ats_adapters, ats_discover, links
from helpers.job_skills import find_skills
from helpers.vacancy_dedup import extract_ats_requisition


class _Resp:
    def __init__(self, content: bytes, status_code: int = 200, headers: dict | None = None):
        self.content = content
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_workday_url_detection_ignores_locale_and_paginates():
    assert ats.boards_in("https://volvogroup.wd3.myworkdayjobs.com/en-US/VolvoGroup_External/job/Gothenburg/Data_JR1") == (
        "workday", "wd3|volvogroup|VolvoGroup_External"
    )
    assert ats.boards_in("https://sebank.wd3.myworkdayjobs.com/sv-SE/External") == (
        "workday", "wd3|sebank|External"
    )
    assert extract_ats_requisition(
        "https://volvogroup.wd3.myworkdayjobs.com/en-US/VolvoGroup_External/job/Gothenburg/Data-Engineer_JR-12345"
    ) == ("workday", "volvogroup", "jr-12345")

    page0 = json.dumps({
        "total": 21,
        "jobPostings": [
            {
                "title": f"Data Engineer {i}",
                "externalPath": f"/job/Stockholm/Data-Engineer-{i}_JR{i}",
                "locationsText": "Stockholm, Sweden",
                "postedOn": "2026-12-05",
                "bulletFields": [f"JR{i}"],
            }
            for i in range(20)
        ],
    }).encode()
    page1 = json.dumps({
        "total": 21,
        "jobPostings": [{
            "title": "HR Business Partner",
            "externalPath": "/job/Stockholm/HR-BP_JR20",
            "locationsText": "Stockholm, Sweden",
            "postedOn": "2026-12-06",
            "bulletFields": ["JR20"],
        }],
    }).encode()
    detail = json.dumps({
        "jobPostingInfo": {
            "jobDescription": "<p>Build <b>Python</b> and <b>Snowflake</b> pipelines. Contact hr@acme.se or 070 123 45 67.</p>",
            "timeType": "Full time",
            "startDate": "2026-12-05",
            "endDate": "2026-12-31",
            "remoteType": "Hybrid",
        }
    }).encode()

    class _Http:
        def __init__(self):
            self.offsets = []

        def post(self, url, json=None, headers=None, timeout=60):
            self.offsets.append(json["offset"])
            return _Resp(page0 if json["offset"] == 0 else page1)

        def get(self, url, timeout=30):
            return _Resp(detail)

    http = _Http()
    rows, truncated, _ = ats_adapters.fetch_workday(
        http, "wd3|volvogroup|VolvoGroup_External", ats.posting, max_pages=5, fetch_details=True,
    )
    assert http.offsets == [0, 20]
    assert not truncated
    assert len(rows) == 21
    # First row enriched with redacted description & skills
    assert rows[0]["data_it"] is True
    assert rows[0]["workplace_model"] == "hybrid"
    assert rows[0]["application_deadline"] == "2026-12-31"
    assert "hr@acme.se" not in rows[0]["description"]
    assert "070 123 45 67" not in rows[0]["description"]
    assert rows[0]["contact_redactions"] >= 2
    skills = {s for s, _ in find_skills(rows[0]["description"])}
    assert {"Python", "Snowflake"} <= skills
    # Non-IT Swedish role preserved with data_it=False, sweden=True
    assert rows[-1]["title"] == "HR Business Partner"
    assert rows[-1]["sweden"] is True
    assert rows[-1]["data_it"] is False


def test_jobylon_json_and_xml_parsing_with_pii_redaction():
    assert ats.boards_in("https://developer.jobylon.com/feeds/abc123XYZ/?format=json") == ("jobylon", "abc123XYZ")
    payload = json.dumps([{
        "id": 9876,
        "title": "Analytics Engineer",
        "department": "Data Platform",
        "employment_type": "Full-time",
        "from_date": "2026-12-01",
        "to_date": "2026-12-30",
        "locations": [{"location": {"city": "Stockholm", "country": "Sweden"}}],
        "urls": {"ad": "https://emp.jobylon.com/jobs/9876/"},
        "descr": "<div>Use dbt and BigQuery daily. Mail recruiter@nordic.se</div>",
    }]).encode()
    rows = ats.jobylon(payload)
    assert len(rows) == 1
    r = rows[0]
    assert r["requisition_id"] == "9876"
    assert r["department"] == "Data Platform"
    assert r["application_deadline"] == "2026-12-30"
    assert "recruiter@nordic.se" not in r["description"]
    assert r["text_origin"] == "ats_board"
    assert {"dbt", "BigQuery"} <= {s for s, _ in find_skills(r["description"])}

    xml_payload = b"""
    <jobs><job>
      <id>55</id><title>Python Developer</title><department>Tech</department>
      <from_date>2026-12-02</from_date><to_date>2026-12-20</to_date>
      <locations><location><city>Lund</city><country>Sweden</country></location></locations>
      <urls><ad>https://emp.jobylon.com/jobs/55/</ad></urls>
      <descr>Python and SQL</descr>
    </job></jobs>
    """
    xml_rows = ats.jobylon(xml_payload)
    assert len(xml_rows) == 1
    assert xml_rows[0]["sweden"] is True
    assert xml_rows[0]["data_it"] is True


def test_breezy_and_reachmee_adapters():
    assert ats.boards_in("https://nordicai.breezy.hr/p/abc123") == ("breezy", "nordicai")
    assert ats.boards_in("https://web103.reachmee.com/ext/I001/1234/job?site=1&job_id=99") == ("reachmee", "I001/1234")
    assert extract_ats_requisition("https://nordicai.breezy.hr/p/deadbeef12") == ("breezy", "nordicai", "deadbeef12")
    assert extract_ats_requisition("https://web103.reachmee.com/ext/I001/1234/job?site=1&job_id=99") == ("reachmee", "i001", "99")

    payload = json.dumps([{
        "id": "b1",
        "friendly_id": "deadbeef12",
        "name": "ML Engineer",
        "department": "AI",
        "type": {"name": "Full-Time"},
        "salary": "65 000 SEK/month",
        "published_date": "2026-12-03T12:00:00Z",
        "url": "https://nordicai.breezy.hr/p/deadbeef12",
        "location": {"city": "Stockholm", "country": {"name": "Sweden"}, "is_remote": True},
        "description": "<p>PyTorch and Kubernetes. Call +46 70 555 44 33.</p>",
    }]).encode()
    rows = ats.breezy(payload)
    assert len(rows) == 1
    assert rows[0]["remote"] is True
    assert rows[0]["workplace_model"] == "remote"
    assert rows[0]["compensation"] == "65 000 SEK/month"
    assert "555 44 33" not in rows[0]["description"]
    assert {"PyTorch", "Kubernetes"} <= {s for s, _ in find_skills(rows[0]["description"])}


def test_ssrf_guard_blocks_internal_ips_and_redirects():
    for bad in [
        "file:///etc/passwd",
        "ftp://example.com/jobs.rss",
        "http://localhost/jobs.rss",
        "http://127.0.0.1/jobs.rss",
        "http://10.0.0.5/jobs.rss",
        "http://192.168.1.10/jobs.rss",
        "http://169.254.169.254/latest/meta-data/",
        "https://metadata.google.internal/computeMetadata/v1/",
    ]:
        with pytest.raises(ats_discover.UnsafeUrlError):
            ats_discover.validate_public_url(bad, resolve_dns=False)

    # Redirect to metadata IP must also be blocked by safe_get
    class _RedirectHttp:
        def get(self, url, timeout=20, allow_redirects=False):
            return _Resp(b"", status_code=302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    with pytest.raises(ats_discover.UnsafeUrlError):
        ats_discover.safe_get(_RedirectHttp(), "https://example.com/careers", resolve_dns=False)


def test_detect_ats_from_html_finds_custom_teamtailor_workday_jobylon_and_varbi():
    tt_html = '<html><head><link rel="alternate" type="application/rss+xml" href="/jobs.rss"></head></html>'
    assert ats_discover.detect_ats_from_html(tt_html, "https://careers.acme.se/") == ("teamtailor_custom", "careers.acme.se")

    wd_html = '<a href="https://ericsson.wd3.myworkdayjobs.com/en-US/Ericsson_External">Apply</a>'
    assert ats_discover.detect_ats_from_html(wd_html, "https://ericsson.com/careers") == (
        "workday", "wd3|ericsson|Ericsson_External"
    )

    jb_html = '<script>fetch("https://developer.jobylon.com/feeds/feed99/?format=json")</script>'
    assert ats_discover.detect_ats_from_html(jb_html, "https://company.se/jobs") == ("jobylon", "feed99")

    vb_html = '<iframe src="https://regionstockholm.varbi.com/se/what:job/jobID:123/"></iframe>'
    assert ats_discover.detect_ats_from_html(vb_html, "https://regionstockholm.se/jobb") == ("varbi", "regionstockholm")


def test_links_project_supports_all_ssyk_scope():
    nurse_row = {
        "id": "lnk-nurse-1",
        "ssyk_lvl4": "2221",
        "originalJobPosting": {
            "title": "Legitimerad sjuksköterska",
            "hiringOrganization": {"name": "Region Stockholm"},
        },
        "sourceLinks": [{"displayName": "offentligajobb.se", "link": "https://offentligajobb.se/1"}],
        "workplace_addresses": [{"municipality": "Stockholm", "region": "Stockholms län"}],
    }
    assert links.project(nurse_row) is None
    kept = links.project(nurse_row, all_ssyk=True)
    assert kept is not None
    assert kept["ssyk"] == "2221"


@pytest.mark.parametrize("system, slug, page", [
    ("varbi", "acme", '<a href="https://acme.varbi.com/se/what:job/jobID:7/">Systemutvecklare</a>'),
    ("jsonld_career_page", "https%3A%2F%2Facme.se%2Fjobb", '<script type="application/ld+json">' + json.dumps({
        "@type": "JobPosting", "title": "Systemutvecklare", "url": "https://acme.se/jobb/7"}) + "</script>"),
])
def test_a_board_that_is_a_web_page_passes_the_raw_contract(system, slug, page, tmp_path, monkeypatch):
    """The contract refuses a web page in a .json file, which stopped every such board on 2026-12-23."""
    monkeypatch.setattr(ats.rawstore, "RAW", tmp_path)
    answer = _Resp(f"<!DOCTYPE html><html><body>{page}</body></html>".encode())
    monkeypatch.setattr(ats, "safe_get", lambda *a, **k: answer)
    monkeypatch.setattr(ats, "_get_with_retry", lambda *a, **k: answer)
    rows, *_ = ats.read_board_conditional(object(), system, slug, resolve_dns=False)
    assert [r["title"] for r in rows] == ["Systemutvecklare"]
    assert len(list(tmp_path.rglob("*.html"))) == 1
