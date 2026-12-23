"""AI-assisted seniority (and missing role) classification for ads that rules leave unspecified.

    python platform/silver/job_assistant/seniority.py             # updates raw/job_assistant/seniority.json
    python platform/silver/job_assistant/seniority.py --limit 300 # larger backfill batch

Runs after deterministic rules in helpers/job_roles.py:
- Only inspects open store ads where deterministic rules leave `experience_level` or `role` unset.
- Extracts the headline plus the most relevant qualification/profile sentences (up to TEXT_CHARS).
- Asks Gemma on Cloudflare Workers AI to classify seniority (`graduate`, `junior`, `mid`, `senior`,
  or `unclear`) and optional role, returning an exact verbatim quote from the snippet.
- Keeps an answer only when the quote actually appears in the snippet (`fold(quote) in fold(text)`).
- Caches by `(ad_id, text_hash)` in `warehouse/raw/job_assistant/seniority.json` so each ad text is
  classified at most once, inside the project's shared Workers AI daily neuron ledger (`ledger.jsonl`).
- Degrades gracefully when credentials are missing or the daily neuron cap is reached.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from itertools import zip_longest
from pathlib import Path

from bronze.job_assistant.ads import load_ads, store_dir  # noqa: E402
from helpers import workers_ai  # noqa: E402
from helpers.job_roles import ROLE_PATTERNS, facts  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

AGENT = "job-assistant-seniority"
# Shared project daily neuron cap (of the 10,000 free neurons/day on Workers AI).
# industry.py caps itself at 1,500; seniority.py allows up to 3,500 total project spend/day.
CAP = 3500
MODEL = "@cf/google/gemma-4-26b-a4b-it"
GEMMA_IN, GEMMA_OUT = 9091 / 1e6, 27273 / 1e6
PER_RUN = 300
TEXT_CHARS = 1200
REQUEST_SECONDS = 45
STARTED = time.monotonic()

LEVELS = frozenset({"graduate", "junior", "mid", "senior", "unclear"})
VALID_ROLES = frozenset({name for name, _ in ROLE_PATTERNS} | {"software"})

CUE = re.compile(
    r"\b(?:erfarenhet|experience|kvalifikation|qualification|profil|profile|vem är du|who you are"
    r"|vi söker|we are looking|krav|requirements|bakgrund|background|utbildning|education"
    r"|examen|degree|nyex|junior|senior|lead|arkitekt|architect|självgående|independent"
    r"|mentor|ansvar|responsib|roll|role|team|karriär|career|kompetens|skills)\b",
    re.I,
)

SYSTEM = " ".join([
    "You classify a Swedish Data/IT job ad's experience level (and optionally its role family) from its headline and qualification snippet.",
    'Answer with JSON only: {"level": "graduate"|"junior"|"mid"|"senior"|"unclear", "role": <role key or null>, "quote": <exact short phrase copied verbatim from the text>}.',
    "Levels:",
    "graduate = entry-level / new grad / trainee / 0 years required (welcomes recent graduates or no prior experience);",
    "junior = early-career / 0-2 years experience, learning/growing with mentorship;",
    "mid = independent practitioner / 2-4 years experience, solid production experience without senior leadership;",
    "senior = 5+ years, lead/principal/architect responsibility, driving architecture or mentoring others;",
    "unclear = the text genuinely gives no signal of seniority.",
    "Valid role keys (only fill if clearly stated, else null): " + ", ".join(sorted(VALID_ROLES)) + ".",
    "The quote MUST be copied verbatim from the text and justify your level choice. Never guess without evidence.",
])


def ledger() -> Path:
    return store_dir() / "ledger.jsonl"


def spent(agent: str = AGENT) -> float:
    """Neurons spent today by the published steps together, or by a shadow agent alone."""
    return workers_ai.spent_today(ledger(), agent=agent if agent.endswith("-shadow") else None)


def session():
    """Workers AI HTTP session using CLOUDFLARE_AI_TOKEN (preferred) or CLOUDFLARE_API_TOKEN."""
    token = (
        os.environ.get("CLOUDFLARE_AI_TOKEN", "").strip()
        or os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    )
    if not token or not os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip():
        return None
    http = rawstore.session(retries=1)  # five retries alone can take a minute of a step of 210 seconds
    http.headers["Authorization"] = "Bearer " + token
    return http


def fold(text: str) -> str:
    return " ".join(text.replace("\u201c", '"').replace("\u201d", '"').split()).casefold()


def extract_snippet(headline: str, description: str) -> str:
    """Headline + the most relevant qualification/profile sentences, capped at TEXT_CHARS."""
    head = (headline or "").strip()
    desc = (description or "").strip()
    if not desc:
        return head[:TEXT_CHARS]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", desc) if len(s.strip()) >= 15]
    prioritized: list[str] = []
    rest: list[str] = []
    seen: set[str] = set()
    for s in sentences:
        key = s.casefold()
        if key in seen:
            continue
        seen.add(key)
        if CUE.search(s):
            prioritized.append(s)
        else:
            rest.append(s)
    ordered = prioritized + rest
    prefix = f"Title: {head}\n" if head else ""
    body = " ".join(ordered)
    return (prefix + body)[:TEXT_CHARS]


def out_of_time() -> bool:
    """Whether the pipeline's limit for this step is so near that one more answer could be cut off. Answers are
    saved when the asking ends, so a step that is killed has spent its neurons and keeps nothing."""
    limit = os.environ.get("PORTFOLIO_STEP_TIMEOUT_SECONDS", "").strip()
    return limit.isdigit() and time.monotonic() - STARTED > int(limit) - 2 * REQUEST_SECONDS - 10


def complete(system: str, text: str, http, cap: float, *, max_tokens: int, schema: dict | None = None, agent: str = AGENT) -> str | None:
    """One answer from the model, with its cost in the ledger; None without credentials, budget or time."""
    estimate = (len(system) + len(text)) // 3 * GEMMA_IN + max_tokens * 0.9 * GEMMA_OUT
    if http is None or out_of_time() or spent(agent) + estimate > cap:
        return None
    response = http.post(
        workers_ai.run_url(MODEL),
        timeout=REQUEST_SECONDS,
        json={
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
            "max_tokens": max_tokens,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
            **({"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}} if schema else {}),
        },
    )
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    if not (response.ok and body.get("success")):
        workers_ai.append_ledger(agent, (len(system) + len(text)) // 3, estimate, ledger(), model=MODEL)
        raise RuntimeError(f"Workers AI {response.status_code}")
    result = body["result"]
    usage = result.get("usage") or {}
    tokens_in = int(usage.get("prompt_tokens") or 0)
    tokens_out = int(usage.get("completion_tokens") or 0)
    workers_ai.append_ledger(
        agent,
        tokens_in,
        tokens_in * GEMMA_IN + tokens_out * GEMMA_OUT,
        ledger(),
        model=MODEL,
        tokens_out=tokens_out,
    )
    answer = (
        result.get("response")
        or ((result.get("choices") or [{}])[0].get("message") or {}).get("content")
        or ""
    )
    return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


def ask(text: str, http, cap: float = CAP, agent: str = AGENT) -> dict | None:
    """Ask Gemma to classify seniority + optional role with a verbatim quote; None if budget blocks."""
    answer = complete(SYSTEM, text, http, cap, max_tokens=90, agent=agent)
    if answer is None:
        return None
    match = re.search(r"\{.*\}", answer, re.S)
    if not match:
        return {"level": "unclear", "role": None, "quote": None}
    try:
        found = json.loads(match.group())
    except ValueError:
        return {"level": "unclear", "role": None, "quote": None}
    raw_level = str(found.get("level") or "").strip().casefold()
    raw_role = str(found.get("role") or "").strip().casefold() or None
    quote = str(found.get("quote") or "").strip()
    quote_ok = len(quote) >= 4 and fold(quote) in fold(text)
    level = raw_level if (raw_level in LEVELS and (raw_level == "unclear" or quote_ok)) else "unclear"
    role_val = raw_role if (raw_role in VALID_ROLES and quote_ok) else None
    return {
        "level": level,
        "role": role_val,
        "quote": quote if quote_ok else None,
    }


def missing(row: dict) -> str | None:
    """'level' or 'role': what the rules leave open for this ad and the model may answer; else None.

    An ad for several levels or for students gets no level from the model (job_roles.with_ai), so it is
    not asked for one. Without a description there is nothing to read."""
    if row.get("removed_at") or row.get("duplicate_of") or not (row.get("description") or "").strip():
        return None
    f = facts(row.get("headline") or "", row.get("description") or "", row.get("workplace_model"))
    if "level_reason" not in f and "opportunity" not in f:
        return "level"
    return None if "role" in f else "role"


def queue(store: dict[str, dict]) -> list[dict]:
    """The ads to ask about: a missing level before a missing role, and within each the newest and the
    oldest in turn, so fresh ads are read at once and none waits forever."""
    waiting: dict[str, list[dict]] = {"level": [], "role": []}
    for row in store.values():
        if need := missing(row):
            waiting[need].append(row)
    out = []
    for rows in waiting.values():
        rows.sort(key=lambda r: (r.get("published") or r.get("first_seen") or "", r["id"]), reverse=True)
        half = (len(rows) + 1) // 2
        pairs = zip_longest(rows[:half], reversed(rows[half:]))
        out += [r for pair in pairs for r in pair if r is not None]
    return out


def run(store: dict[str, dict], cached: dict[str, dict], http, limit: int = PER_RUN, cap: float = CAP) -> tuple[dict[str, dict], int]:
    """Classify unspecified open ads; cached by text_hash so each ad is asked at most once."""
    out: dict[str, dict] = {}
    asked = waiting = 0
    candidates = queue(store)

    for row in candidates:
        ad_id = row["id"]
        snippet = extract_snippet(row.get("headline") or "", row.get("description") or "")
        if not snippet:
            continue
        key = hashlib.sha256((SYSTEM + snippet).encode("utf-8")).hexdigest()[:16]
        old = cached.get(ad_id) or {}
        if old.get("text_hash") == key:
            out[ad_id] = old
            continue
        waiting += 1
        if asked >= limit:
            continue
        try:
            answer = ask(snippet, http, cap=cap)
        except (RuntimeError, OSError) as error:
            print(f"seniority: stopped asking ({workers_ai.safe(error)})", flush=True)
            break
        if answer is None:
            # No credentials, or the daily neuron cap or the time is used up: keep existing cache for remaining ads.
            break
        asked += 1
        out[ad_id] = {**answer, "method": "gemma", "model": MODEL, "text_hash": key}

    # Preserve cached entries for other still-open ads not reached within this batch's limit.
    open_ids = {r["id"] for r in store.values() if not r.get("removed_at")}
    for ad_id, entry in cached.items():
        if ad_id in open_ids and ad_id not in out:
            out[ad_id] = entry
    print(f"seniority: {len(candidates)} ads need an answer, {waiting} had none before this run", flush=True)
    return out, asked


def load_cached(path: Path | None = None) -> dict[str, dict]:
    """Read cached AI seniority classifications for features.py; empty dict when absent."""
    target = path or (store_dir() / "seniority.json")
    return ingest_run.read_status(target).get("ads") or {}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=PER_RUN, help="max new ads to classify this run")
    ap.add_argument("--cap", type=float, default=CAP, help="daily project neuron cap on Workers AI")
    args = ap.parse_args()
    store = load_ads(store_dir() / "ads.json")
    path = store_dir() / "seniority.json"
    from helpers.validation.raw_contract import load_persistent_json_strict, write_validated_json

    cached = load_persistent_json_strict(path, source_id="seniority", relative_path="job_assistant/seniority.json").get("ads") or {}
    http = session()
    found, asked = run(store, cached, http, limit=args.limit, cap=args.cap)
    write_validated_json(
        path,
        {
            "schema_version": 1,
            "model": MODEL,
            "cap": args.cap,
            "ads": found,
        },
        source_id="seniority",
        relative_path="job_assistant/seniority.json",
        expected_type=dict,
        required_keys=("ads",),
        min_shrink_ratio=0.5,
    )
    resolved = sum(1 for v in found.values() if v.get("level") not in (None, "unclear"))
    print(f"seniority: {len(found)} cached ({resolved} classified), {asked} asked")


if __name__ == "__main__":
    main()
