"""Register facts and annual-report figures per employer, from Bolagsverket's open API for high-value
datasets (värdefulla datamängder: free, client credentials from Bolagsverket's developer portal).

    python platform/bronze/job_assistant/companies.py                 # up to MAX_CALLS requests this run
    python platform/bronze/job_assistant/companies.py --env test      # Bolagsverket's test environment

Per legal entity among the employers of the last 365 days (history.employers):
- POST /organisationer: the industry codes (SNI, from SCB), the legal form and whether it is active;
- POST /dokumentlista: the digitally filed annual reports (from 2020);
- GET /dokument/{id}: a report as a ZIP holding its iXBRL file, read once (`figures`) for net
  turnover (Nettoomsattning), the year's result (AretsResultat) and the average number of employees
  (MedelantaletAnstallda), each from the report's own financial year, in contexts without dimensions.
Results go to raw/job_assistant/companies.json with each call's URL, time and the report's SHA-256;
an organisation is asked again after REFRESH_DAYS, a report never. A company without a digital
report has no figures: they are absent, never estimated. Varsel (notices of redundancy) per
employer is not open data; the change in employees between reports is what the page can show.

Bolagsverket's own API description could not be read when this was written (its pages answer
automated reads with a challenge). The paths, field names and token host below follow two
community clients and a reseller's guide, which agree on them; `check` fails loudly on an
answer of another shape, and the first run with real credentials confirms them.
Without BOLAGSVERKET_CLIENT_ID and BOLAGSVERKET_CLIENT_SECRET the step does nothing and exits 0.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import date, datetime, timedelta, timezone

from bronze.job_assistant._store import store_dir, write_atomic  # noqa: E402
from helpers.core.config import load_env  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

HOSTS = {"prod": ("https://portal.api.bolagsverket.se/oauth2/token", "https://gw.api.bolagsverket.se/vardefulla-datamangder/v1"),
         "test": ("https://portal-accept2.api.bolagsverket.se/oauth2/token",
                  "https://gw-accept2.api.bolagsverket.se/vardefulla-datamangder/v1")}
SCOPE = "vardefulla-datamangder:read"
PAUSE = 60 / 55  # seconds between calls: under the 60 a minute the API allows
MAX_CALLS = 300
REFRESH_DAYS = 30
FIGURES = {
    "Nettoomsattning": "revenue",
    "Rorelseresultat": "operating_profit",
    "AretsResultat": "profit",
    "Personalkostnader": "personnel_costs",
    "MedelantaletAnstallda": "employees",
}
INSTANT_FIGURES = {
    "EgetKapital": "equity",
    "Tillgangar": "total_assets",
}
MONETARY_KEYS = frozenset({"revenue", "operating_profit", "profit", "personnel_costs", "equity", "total_assets"})
MAX_REPORT_BYTES = 64 * 1024 * 1024


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def number(text: str, fmt: str, scale: str | None, sign: str | None) -> float:
    """An iXBRL nonFraction value: thousands separators out, the format's decimal mark, scale, sign."""
    raw = re.sub(r"[\s\u00a0\u2009\u202f]", "", text).replace("\u2212", "-")
    if raw in ("", "-", "\u2013", "\u2014") or re.search(r"zero-?dash|num-?dash", fmt or "", re.I):
        return 0.0
    comma_decimal = bool(re.search(r"comma(decimal)?$|numspacecomma|numdotcomma|num-comma-decimal", fmt or "", re.I))
    if not comma_decimal and not fmt and re.fullmatch(r"-?\d+,\d{1,2}", raw):
        comma_decimal = True
    raw = raw.replace(".", "").replace(",", ".") if comma_decimal else raw.replace(",", "")
    value = float(raw) * 10.0 ** int(scale or 0)
    if not math.isfinite(value):
        raise ValueError("nonfinite annual report figure")
    return -value if sign == "-" else value


def figures(xhtml: bytes) -> dict[str, dict]:
    """{period end: {revenue, profit, employees}} from an iXBRL annual report, plain contexts only."""
    return _figures(ET.fromstring(xhtml))


def _figures(root: ET.Element) -> dict[str, dict]:
    periods: dict[str, tuple[str, str]] = {}
    instants: dict[str, str] = {}
    currencies: dict[str, str] = {}
    for elem in root.iter():
        tag = elem.tag
        if tag.endswith("}context"):
            if any(e.tag.endswith(("}segment", "}scenario")) for e in elem.iter()):
                continue
            cid = elem.get("id")
            if not cid:
                continue
            end = next((e.text for e in elem.iter() if e.tag.endswith("}endDate")), None)
            start = next((e.text for e in elem.iter() if e.tag.endswith("}startDate")), None)
            inst = next((e.text for e in elem.iter() if e.tag.endswith("}instant")), None)
            if end and start:
                periods[cid] = (start.strip(), end.strip())
            elif inst:
                instants[cid] = inst.strip()
        elif tag.endswith("}unit"):
            uid = elem.get("id")
            if not uid:
                continue
            for m in elem.iter():
                if m.tag.endswith("}measure") and m.text:
                    hit = re.search(r"iso4217:([A-Za-z]{3})\b", m.text.strip(), re.I)
                    if hit:
                        currencies[uid] = hit.group(1).upper()
                        break

    out: dict[str, dict] = {}
    seen_currencies: dict[str, set[str]] = {}
    for fact in root.iter():
        if not fact.tag.endswith("}nonFraction"):
            continue
        if fact.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true":
            continue
        local = (fact.get("name") or "").split(":")[-1]
        ctx_ref = fact.get("contextRef")
        dur_key = FIGURES.get(local)
        inst_key = INSTANT_FIGURES.get(local)
        end: str | None = None
        start_dt: str | None = None
        key: str | None = None
        if dur_key and ctx_ref in periods:
            start_dt, end = periods[ctx_ref]
            key = dur_key
        elif inst_key and ctx_ref in instants:
            end = instants[ctx_ref]
            key = inst_key
        if not key or not end:
            continue
        bucket = out.setdefault(end, {})
        bucket[key] = number(
            "".join(fact.itertext()),
            fact.get("format"),
            fact.get("scale"),
            fact.get("sign"),
        )
        if start_dt and "start_date" not in bucket:
            bucket["start_date"] = start_dt
        if key in MONETARY_KEYS:
            cur = currencies.get(fact.get("unitRef") or "")
            if cur:
                seen_currencies.setdefault(end, set()).add(cur)

    for end, cur_set in seen_currencies.items():
        if len(cur_set) == 1 and end in out:
            out[end]["currency"] = next(iter(cur_set))
    return out


def archive_figures(archive: bytes) -> dict[str, dict]:
    """The figures of every iXBRL file in a report's ZIP: the annual report and, beside it, often the
    auditor's report, which carries none."""
    out: dict[str, dict] = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        members = [m for m in z.infolist() if m.filename.lower().endswith((".xhtml", ".html", ".htm"))]
        if not members or sum(m.file_size for m in members) > MAX_REPORT_BYTES:
            raise ValueError("missing or oversized iXBRL report")
        has_context = False
        for member in members:
            root = ET.fromstring(z.read(member))
            has_context = has_context or any(node.tag.endswith("}context") for node in root.iter())
            for end, values in _figures(root).items():
                out.setdefault(end, {}).update(values)
        if not has_context:
            raise ValueError("report archive has no iXBRL contexts")
    return out


class Client:
    def __init__(self, env: str, http=None):
        self.token_url, self.base = HOSTS[env]
        self.http = http or rawstore.session()
        self.calls, self.token, self.expires = 0, None, 0.0

    def auth(self) -> dict:
        if not self.token or time.time() > self.expires - 60:
            cid = os.environ["BOLAGSVERKET_CLIENT_ID"].strip()
            secret = os.environ["BOLAGSVERKET_CLIENT_SECRET"].strip()
            r = self.http.post(self.token_url, data={"grant_type": "client_credentials", "scope": SCOPE},
                               auth=(cid, secret),
                               timeout=30)
            r.raise_for_status()
            body = r.json()
            if not isinstance(body, dict) or not isinstance(body.get("access_token"), str) or not body["access_token"].strip():
                raise ValueError("missing Bolagsverket token")
            self.token, self.expires = body["access_token"], time.time() + float(body.get("expires_in", 300))
        return {"Authorization": f"Bearer {self.token}"}

    def call(self, method: str, path: str, body: dict | None = None):
        if self.calls >= MAX_CALLS:
            raise StopIteration
        if self.calls:
            time.sleep(PAUSE)
        self.calls += 1
        for attempt in range(3):
            r = self.http.request(method, self.base + path, json=body, headers=self.auth(), timeout=60)
            if r.status_code != 429:
                break
            time.sleep(30 * (attempt + 1))
        r.raise_for_status()
        return r


def check(org: dict) -> None:
    entries = org.get("organisationer") if isinstance(org, dict) else None
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict) or not entries[0]:
        raise ValueError("/organisationer answered without an organisation record")


def parse_organisation(org: dict, url: str) -> dict:
    """Project one Bolagsverket /organisationer record into our clean Bronze schema."""
    sni = [
        {"code": s.get("kod"), "text": s.get("klartext")}
        for s in ((org.get("naringsgrenOrganisation") or {}).get("sni") or [])
        if s.get("kod")
    ]
    form = org.get("organisationsform") or org.get("juridiskForm") or {}
    active = (org.get("verksamOrganisation") or {}).get("kod")
    names_raw = (org.get("organisationsnamn") or {}).get("organisationsnamnLista") or []
    legal_name = next(
        (n.get("namn") for n in names_raw if (n.get("organisationsnamntyp") or {}).get("kod") == "FORETAGSNAMN"),
        None,
    )
    trade_names = sorted({
        n["namn"].strip()
        for n in names_raw
        if n.get("namn") and n.get("namn") != legal_name
    })
    dereg = org.get("avregistreradOrganisation") or {}
    dereg_reason = org.get("avregistreringsorsak") or {}
    insolvency = org.get("pagaendeAvvecklingsEllerOmstruktureringsforfarande")
    has_insolvency = bool(insolvency) and not (isinstance(insolvency, dict) and insolvency.get("fel"))
    desc = (org.get("verksamhetsbeskrivning") or {}).get("beskrivning")
    hq_city = ((org.get("postadressOrganisation") or {}).get("postadress") or {}).get("postort")
    return {
        "url": url,
        "fetched_at": now(),
        "legal_name": legal_name,
        "trade_names": trade_names,
        "registered_date": (org.get("organisationsdatum") or {}).get("registreringsdatum"),
        "sni": sni,
        "form": form.get("klartext"),
        "form_code": form.get("kod"),
        "active": None if active is None else str(active).upper() == "JA",
        "deregistered_date": dereg.get("avregistreringsdatum") if isinstance(dereg, dict) else None,
        "deregistered_reason": dereg_reason.get("klartext") if isinstance(dereg_reason, dict) else None,
        "insolvency_warning": has_insolvency or bool(dereg),
        "business_description": " ".join(desc.split())[:600] if isinstance(desc, str) and desc.strip() else None,
        "hq_city": hq_city.strip() if isinstance(hq_city, str) and hq_city.strip() else None,
    }


def organisation(client: Client, number: str) -> dict:
    url = f"{client.base}/organisationer"
    body = client.call("POST", "/organisationer", {"identitetsbeteckning": number}).json()
    check(body)
    entry = parse_organisation(body["organisationer"][0], url)
    if not any(entry[k] for k in ("legal_name", "trade_names", "sni", "form", "form_code", "deregistered_date")):
        raise ValueError("unrecognised organisation record")
    return entry


def reports(client: Client, number: str, known: dict) -> dict:
    """The digital annual reports by document id; a report read before is kept as it was."""
    listing = client.call("POST", "/dokumentlista", {"identitetsbeteckning": number}).json()
    if not isinstance(listing, dict) or not isinstance(listing.get("dokument"), list):
        raise ValueError("/dokumentlista answered without a dokument list")
    out = dict(known)
    for doc in listing["dokument"]:
        doc_id = str(doc.get("dokumentId") or "")
        if not doc_id:
            raise ValueError("missing document id")
        if str(doc.get("filformat") or "").lower() == "pdf":
            continue
        if doc_id in known:
            continue
        archive = client.call("GET", f"/dokument/{doc_id}").content
        out[doc_id] = {"url": f"{client.base}/dokument/{doc_id}", "fetched_at": now(),
                       "sha256": hashlib.sha256(archive).hexdigest(), "period_end": doc.get("rapporteringsperiodTom"),
                       "figures": archive_figures(archive)}
    return out


def years(company: dict) -> list[dict]:
    """One row per financial year, from that year's own report where there is one."""
    rows: dict[str, dict] = {}
    for doc in sorted(company.get("reports", {}).values(), key=lambda d: str(d.get("period_end") or "")):
        for end, values in doc["figures"].items():
            rows.setdefault(end, {}).update(values)
    return [{"year_end": end, **rows[end]} for end in sorted(rows)]


def smoke(env: str, number: str) -> None:
    """Fetch one organisation and its document list to verify credentials and response schema."""
    client = Client(env)
    org_raw = client.call("POST", "/organisationer", {"identitetsbeteckning": number}).json()
    check(org_raw)
    org_entry = (org_raw.get("organisationer") or [{}])[0]
    parsed = parse_organisation(org_entry, f"{client.base}/organisationer")
    docs_status, docs = None, []
    try:
        docs_raw = client.call("POST", "/dokumentlista", {"identitetsbeteckning": number}).json()
        docs = docs_raw.get("dokument") if isinstance(docs_raw.get("dokument"), list) else []
        docs_status = "ok"
    except Exception as error:
        docs_status = type(error).__name__
    summary = {
        "env": env,
        "parsed": parsed,
        "dokument_status": docs_status,
        "dokument_count": len(docs),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


def main() -> None:
    load_env()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--env", choices=sorted(HOSTS), default="prod")
    ap.add_argument("--smoke", help="fetch one 10-digit organisation number and print its schema without saving")
    args = ap.parse_args()
    flag = (os.environ.get("BOLAGSVERKET_ENABLED") or "").strip().lower()
    explicitly_disabled = flag in {"0", "false", "no", "off"}
    has_creds = bool((os.environ.get("BOLAGSVERKET_CLIENT_ID") or "").strip()
                     and (os.environ.get("BOLAGSVERKET_CLIENT_SECRET") or "").strip())
    if explicitly_disabled or not has_creds:
        reason = "disabled via BOLAGSVERKET_ENABLED" if explicitly_disabled else "no Bolagsverket credentials"
        ingest_run.record_source_run(
            run_id=ingest_run.new_run_id(),
            source_id="bolagsverket_companies",
            started_at=ingest_run.utc_now(),
            outcome="skipped_disabled",
        )
        print(f"companies: skipped_disabled ({reason}), nothing fetched", flush=True)
        return
    if args.smoke:
        smoke(args.env, re.sub(r"[^0-9]", "", args.smoke))
        return
    from bronze.job_assistant import history
    run_id, started = ingest_run.new_run_id(), ingest_run.utc_now()
    path = store_dir() / "companies.json"
    cache = json.loads(path.read_text(encoding="utf-8"))["companies"] if path.exists() else {}
    snapshot = {"schema_version": 1, "source": "Bolagsverket, värdefulla datamängder v1", "companies": cache}
    numbers = sorted(history.employers(str(date.today() - timedelta(days=365))), key=lambda n: n in cache)
    client, stale = Client(args.env), (datetime.now(timezone.utc) - timedelta(days=REFRESH_DAYS)).isoformat()
    done = 0
    try:
        for number in numbers:
            old = cache.get(number) or {}
            if old.get("fetched_at", "") > stale:
                continue
            entry = {**organisation(client, number)}
            entry["reports"] = reports(client, number, old.get("reports", {})) if number[0] != "2" else {}
            cache[number] = entry
            done += 1
            # The pipeline wall-clock limit can interrupt a run before MAX_CALLS.
            if done % 10 == 0:
                write_atomic(path, snapshot)
    except StopIteration:
        pass
    except (OSError, ValueError, OverflowError, ET.ParseError, zipfile.BadZipFile, zlib.error) as error:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
        ingest_run.record_source_run(
            run_id=run_id,
            source_id="bolagsverket_companies",
            started_at=started,
            outcome="degraded",
            records_fetched=done,
            error_code=f"HTTP_{status_code}" if status_code in (401, 403) else type(error).__name__,
            error_message=str(error),
        )
        if status_code in (401, 403):
            print(
                f"companies: Bolagsverket auth failed (HTTP {status_code}); verify BOLAGSVERKET_CLIENT_ID/SECRET or set BOLAGSVERKET_ENABLED=false",
                flush=True,
            )
        else:
            print(f"companies: stopped ({type(error).__name__}), keeping completed records", flush=True)
        raise SystemExit(ingest_run.DEGRADED) from error
    finally:
        if done % 10:
            write_atomic(path, snapshot)
    ingest_run.record_source_run(
        run_id=run_id,
        source_id="bolagsverket_companies",
        started_at=started,
        outcome="succeeded",
        records_fetched=done,
    )
    print(f"companies: {done} organisations refreshed in {client.calls} calls, {len(cache)} known")


if __name__ == "__main__":
    main()
