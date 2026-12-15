"""AI-assisted classification of Swedish TED public IT contract notices via Cloudflare Workers AI.

    python platform/silver/job_assistant/ted_nlp.py             # updates raw/job_assistant/ted_nlp.json
    python platform/silver/job_assistant/ted_nlp.py --limit 150 # custom batch size

Reads stored TED monthly award notices (`warehouse/raw/ted/awards/*.json`), newest first:
- Extracts a compact text snippet (procedure title, description, lot titles/descriptions, CPV).
- Asks Gemma on Cloudflare Workers AI to classify:
  * `category`: data_bi | cloud_infra | app_web | cybersecurity | ai_ml | erp_license | hardware_network | it_general
  * `delivery_model`: consultancy | managed_service | product_license | mixed | unclear
  * `roles`: up to 3 likely Data/IT role families (from helpers.job_roles.ROLE_PATTERNS)
  * `quote`: an exact short phrase copied verbatim from the notice snippet
- Keeps an answer only when `category` and `delivery_model` are valid AND `fold(quote) in fold(text)`.
- Caches by `(publication_number, text_hash)` in `warehouse/raw/job_assistant/ted_nlp.json` so each
  notice is classified at most once, inside the project's shared Workers AI daily neuron ledger.
- Degrades gracefully when credentials are missing or the daily neuron cap is reached.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

from bronze.job_assistant.ads import store_dir, write_atomic  # noqa: E402
from helpers import workers_ai  # noqa: E402
from helpers.job_roles import ROLE_PATTERNS  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

AGENT = "job-assistant-ted-nlp"
# Shared project daily neuron cap (of the 10,000 free neurons/day on Workers AI).
CAP = 4500
MODEL = "@cf/google/gemma-4-26b-a4b-it"
GEMMA_IN, GEMMA_OUT = 9091 / 1e6, 27273 / 1e6
PER_RUN = 150
TEXT_CHARS = 1200

CATEGORIES = frozenset({
    "data_bi",
    "cloud_infra",
    "app_web",
    "cybersecurity",
    "ai_ml",
    "erp_license",
    "hardware_network",
    "it_general",
})
DELIVERY_MODELS = frozenset({
    "consultancy",
    "managed_service",
    "product_license",
    "mixed",
    "unclear",
})
VALID_ROLES = frozenset({name for name, _ in ROLE_PATTERNS} | {"software"})

SYSTEM = " ".join([
    "You classify a Swedish public IT procurement contract notice (TED) from its title, description, and lots.",
    'Answer with JSON only: {"category": <category>, "delivery_model": <delivery_model>, "roles": [<role keys>], "quote": <exact short phrase copied verbatim from the text>}.',
    "Categories: "
    "data_bi (data warehouse, analytics, BI, ETL, data platform), "
    "cloud_infra (cloud hosting, Azure/AWS/GCP, DevOps, servers, infrastructure), "
    "app_web (custom software, web/mobile apps, system development, e-services), "
    "cybersecurity (security, SOC, IAM, audits, penetration testing), "
    "ai_ml (AI, machine learning, NLP, automation), "
    "erp_license (ERP/HR/CRM/case-management SaaS or software licenses), "
    "hardware_network (hardware, laptops, telecom, cabling, switches), "
    "it_general (general IT consulting or support).",
    "Delivery models: "
    "consultancy (hiring IT consultants / T&M resource staffing), "
    "managed_service (outsourced operations, hosting, maintenance, support), "
    "product_license (buying software licenses, SaaS subscriptions, or hardware), "
    "mixed (combination of consultancy/implementation and product/operations), "
    "unclear (not stated).",
    "Valid role keys (0 to 3 most likely roles needed to deliver this contract): "
    + ", ".join(sorted(VALID_ROLES))
    + ".",
    "The quote MUST be copied verbatim from the notice text and justify your classification.",
])


def ledger() -> Path:
    return store_dir() / "ledger.jsonl"


def spent() -> float:
    return workers_ai.spent_today(ledger())


def session():
    """Workers AI HTTP session using CLOUDFLARE_AI_TOKEN (preferred) or CLOUDFLARE_API_TOKEN."""
    token = (
        os.environ.get("CLOUDFLARE_AI_TOKEN", "").strip()
        or os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    )
    if not token or not os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip():
        return None
    http = rawstore.session()
    http.headers["Authorization"] = "Bearer " + token
    return http


def fold(text: str) -> str:
    return " ".join(text.replace("\u201c", '"').replace("\u201d", '"').split()).casefold()


def _flatten_ted_field(value) -> list[str]:
    """TED search fields can be a string, list of strings, or {lang: str|list} mapping."""
    if not value:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            out.extend(_flatten_ted_field(item))
        return out
    if isinstance(value, dict):
        # Prefer Swedish ('swe') then English ('eng'), then any remaining language.
        out = []
        for key in ("swe", "eng"):
            if key in value:
                out.extend(_flatten_ted_field(value[key]))
        if not out:
            for v in value.values():
                out.extend(_flatten_ted_field(v))
        return out
    return []


def extract_notice_snippet(notice: dict) -> str:
    """Build a compact, deterministic text snippet from a TED award notice."""
    parts: list[str] = []
    titles = _flatten_ted_field(notice.get("title-proc"))
    if titles:
        parts.append("Title: " + " | ".join(dict.fromkeys(titles)))
    descs = _flatten_ted_field(notice.get("description-proc"))
    if descs:
        parts.append("Description: " + " ".join(dict.fromkeys(descs)))
    lot_titles = _flatten_ted_field(notice.get("title-lot"))
    if lot_titles:
        parts.append("Lots: " + " | ".join(dict.fromkeys(lot_titles[:6])))
    lot_descs = _flatten_ted_field(notice.get("description-lot"))
    if lot_descs:
        parts.append("Lot details: " + " ".join(dict.fromkeys(lot_descs[:4])))
    cpvs = _flatten_ted_field(notice.get("classification-cpv"))
    if cpvs:
        parts.append("CPV: " + ", ".join(dict.fromkeys(cpvs[:6])))
    return "\n".join(parts)[:TEXT_CHARS]


def _extract_json(raw: str) -> dict | None:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S).strip()
    match = re.search(r"\{.*\}", text, flags=re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def ask(text: str, http, cap: float = CAP) -> dict | None:
    """Ask Gemma to classify a TED notice with verbatim quote verification; None if budget blocks."""
    estimate = (len(SYSTEM) + len(text)) // 3 * GEMMA_IN + 100 * GEMMA_OUT
    if http is None or spent() + estimate > cap:
        return None
    response = http.post(
        workers_ai.run_url(MODEL),
        json={
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": text},
            ],
            "max_tokens": 180,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout=60,
    )
    response.raise_for_status()
    result = response.json().get("result") or {}
    usage = result.get("usage") or {}
    tokens_in = int(usage.get("prompt_tokens") or (len(SYSTEM) + len(text)) // 3)
    tokens_out = int(usage.get("completion_tokens") or 80)
    workers_ai.append_ledger(
        AGENT,
        tokens_in,
        tokens_in * GEMMA_IN + tokens_out * GEMMA_OUT,
        ledger(),
        model=MODEL,
        tokens_out=tokens_out,
    )
    raw = (
        result.get("response")
        or ((result.get("choices") or [{}])[0].get("message") or {}).get("content")
        or ""
    )
    parsed = raw if isinstance(raw, dict) else _extract_json(str(raw or ""))
    if not isinstance(parsed, dict):
        return None

    category = str(parsed.get("category") or "").strip().lower()
    delivery_model = str(parsed.get("delivery_model") or "").strip().lower()
    quote = str(parsed.get("quote") or "").strip()
    if category not in CATEGORIES or delivery_model not in DELIVERY_MODELS:
        return None
    if not quote or fold(quote) not in fold(text):
        return None

    raw_roles = parsed.get("roles")
    roles: list[str] = []
    if isinstance(raw_roles, list):
        for r in raw_roles:
            rk = str(r or "").strip().lower()
            if rk in VALID_ROLES and rk not in roles:
                roles.append(rk)
            if len(roles) >= 3:
                break

    return {
        "category": category,
        "delivery_model": delivery_model,
        "roles": roles,
        "quote": quote[:220],
    }


def cache_path() -> Path:
    return store_dir() / "ted_nlp.json"


def load_ted_nlp(path: Path | None = None) -> dict[str, dict]:
    p = path or cache_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def iter_ted_notices(awards_dir: Path | None = None) -> list[tuple[str, str]]:
    """Return unique (publication_number, snippet) pairs from stored TED monthly files, newest first."""
    root = awards_dir or (rawstore.dir("ted") / "awards")
    if not root.exists():
        return []
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for path in sorted(root.glob("*.json"), reverse=True):
        try:
            notices = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(notices, list):
            continue
        for notice in notices:
            if not isinstance(notice, dict):
                continue
            pub = str(notice.get("publication-number") or "").strip()
            if not pub or pub in seen:
                continue
            snippet = extract_notice_snippet(notice)
            if len(snippet) < 20:
                continue
            seen.add(pub)
            out.append((pub, snippet))
    return out


def run(limit: int = PER_RUN, cap: float = CAP, http=None, awards_dir: Path | None = None) -> dict:
    cached = load_ted_nlp()
    candidates = iter_ted_notices(awards_dir=awards_dir)
    client = http if http is not None else session()
    asked, classified, skipped_budget = 0, 0, 0
    for pub, snippet in candidates:
        th = hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:16]
        prev = cached.get(pub)
        if prev and prev.get("text_hash") == th:
            continue
        if asked >= limit:
            break
        if client is None:
            skipped_budget += 1
            break
        try:
            ans = ask(snippet, client, cap=cap)
        except Exception:
            break
        if ans is None:
            skipped_budget += 1
            break
        asked += 1
        cached[pub] = {"text_hash": th, **ans}
        classified += 1

    if asked > 0 or not cache_path().exists():
        write_atomic(cache_path(), cached)

    return {
        "notices_total": len(candidates),
        "cached": len(cached),
        "asked": asked,
        "classified": classified,
        "skipped_budget": skipped_budget,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Classify TED public IT notices with Workers AI")
    parser.add_argument("--limit", type=int, default=PER_RUN)
    parser.add_argument("--cap", type=float, default=CAP)
    args = parser.parse_args(argv)
    with ingest_run(AGENT) as log:
        result = run(limit=args.limit, cap=args.cap)
        log.update(result)
        print(f"ted_nlp: {result['cached']} cached ({result['classified']} new, {result['asked']} asked)")


if __name__ == "__main__":
    main()
