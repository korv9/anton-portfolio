"""Ad texts read from the public ad page when a provider's list leaves them out (ats.DetailReader)."""
from __future__ import annotations

from types import SimpleNamespace

from bronze.job_assistant import ats

PAGE = f"<nav>Meny</nav><div class='job-desc'><p>{'Krav på Python och SQL. ' * 12}<script>x()</script></div><p>Sidfot</p>".encode()


class Http:
    def __init__(self, status=200):
        self.status, self.urls = status, []

    def get(self, url, **_):
        self.urls.append(url)
        robots = url.endswith("robots.txt")
        return SimpleNamespace(status_code=200 if robots else self.status, content=b"" if robots else PAGE,
                               text="", headers={}, url=url, is_redirect=False, raise_for_status=lambda: None)


def row(n=1, **extra):
    return {"title": "Data Engineer", "url": f"https://x.varbi.com/se/job/{n}", "data_it": True, "published": "2026-12-01", **extra}


def test_text_is_read_once_and_then_kept():
    http, first = Http(), [row(), row(2, data_it=False)]
    ats.DetailReader(http, resolve_dns=False).fill("varbi", first, [])
    assert "Krav på Python" in first[0]["description"]
    assert not {"Meny", "Sidfot", "x()"} & set(first[0]["description"].split())
    assert "description" not in first[1]
    again, reader = [row()], ats.DetailReader(Http(), resolve_dns=False)
    reader.fill("varbi", again, first)
    assert again[0]["description"] == first[0]["description"] and reader.stats["requests"] == 0


def test_a_refusal_stops_the_provider_and_the_limit_holds():
    refused = ats.DetailReader(Http(429), resolve_dns=False)
    refused.fill("varbi", [row(1), row(2)], [])
    assert refused.stats["requests"] == 1 and refused.stats["left"] == 1
    capped = ats.DetailReader(Http(), limit=1, resolve_dns=False)
    capped.fill("varbi", [row(1), row(2)], [])
    assert capped.stats["recovered"] == 1 and capped.stats["left"] == 1
