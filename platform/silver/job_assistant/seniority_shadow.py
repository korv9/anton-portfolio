"""The seniority candidate of Sprint 3.12, run beside the published labels. Nothing published reads its answers.

    python platform/silver/job_assistant/seniority_shadow.py --limit 20

For open Platsbanken ads, newest first, it asks the evidence prompt (helpers/seniority_evidence.py), takes the
existing prompt's cached answer or asks for it, and lets judge() weigh both with the rules. The result goes to
raw/job_assistant/seniority_shadow.json, which holds levels, reason codes and scores but no text and no quote.
An ad is asked once per text, prompt and model, and judged again on every run, so new rules or weights cost
nothing. The spend is counted apart from the published steps' and has its own cap: together they stay below
the 10,000 free neurons a day. Ads from other sources are not sent anywhere.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter

from bronze.job_assistant.ads import load_ads, store_dir
from helpers import workers_ai
from helpers.job_roles import CLASSIFIER_VERSION, STUDENT, facts, with_ai
from helpers.seniority_evidence import PROMPT, PROMPT_VERSION, SCHEMA, judge, read_answer, vector, weights
from helpers.storage import ingest_run
from silver.job_assistant import seniority

AGENT = "job-assistant-seniority-shadow"
CAP = 2500
TEXT_CHARS = 4000


def digest(*parts: str) -> str:
    return hashlib.sha256("".join(parts).encode()).hexdigest()[:16]


def judged(entry: dict, found: dict, live: dict | None) -> dict:
    """The stored answers with a fresh verdict, and the level the site shows today."""
    return {**entry, **judge(vector(found.get("experience_level"), found.get("level_reason"), entry["direct"], entry["answer"])),
            "published": with_ai(found, live).get("experience_level"), "rule": found.get("experience_level"),
            "reason": found.get("level_reason"), "classifier_version": CLASSIFIER_VERSION, "weights_version": weights()["version"]}


def run(store: dict[str, dict], cached: dict[str, dict], live: dict[str, dict], http, limit: int, cap: float = CAP) -> tuple[dict[str, dict], int]:
    rows = [r for r in store.values() if not (r.get("removed_at") or r.get("duplicate_of")) and (r.get("description") or "").strip()]
    out, asked, stopped = {}, 0, False
    for row in sorted(rows, key=lambda r: (r.get("published") or "", r["id"]), reverse=True):
        ad, title, body = row["id"], row.get("headline") or "", row["description"]
        entry = cached.get(ad)
        if not entry and (stopped or asked >= limit):
            continue
        found, snippet = facts(title, body), seniority.extract_snippet(title, body)
        if found.get("opportunity") in STUDENT:
            continue
        text = f"{title}\n{body[:TEXT_CHARS]}"
        key = digest(PROMPT, json.dumps(SCHEMA, sort_keys=True), seniority.SYSTEM, seniority.MODEL, text, snippet)
        hit = live.get(ad) or {}
        hit = hit if hit.get("text_hash") == digest(seniority.SYSTEM, snippet) else None
        if entry and entry["text_hash"] == key:
            out[ad] = judged(entry, found, hit)
            continue
        if stopped or asked >= limit:
            continue
        try:
            raw = seniority.complete(PROMPT, f"Title: {text}", http, cap, max_tokens=450, schema=SCHEMA, agent=AGENT)
            direct = (hit or seniority.ask(snippet, http, cap=cap, agent=AGENT)) if raw is not None else None
        except (RuntimeError, OSError) as error:
            print(f"seniority shadow: stopped asking ({workers_ai.safe(error)})", flush=True)
            stopped = True
            continue
        if raw is None or direct is None:  # no credentials, or the day's budget or the time is used up
            stopped = True
            continue
        asked += 1
        answer = read_answer(text, raw)
        if answer:
            answer["evidence"] = [{k: e[k] for k in ("signal", "strength")} for e in answer["evidence"]]
        out[ad] = judged({"answer": answer, "direct": direct.get("level"), "text_hash": key, "prompt_version": PROMPT_VERSION}, found, hit)
    return out, asked


def main() -> None:
    from helpers.validation.raw_contract import load_persistent_json_strict, write_validated_json

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--cap", type=float, default=CAP)
    args = ap.parse_args()
    where = {"source_id": "seniority_shadow", "relative_path": "job_assistant/seniority_shadow.json"}
    path = store_dir() / "seniority_shadow.json"
    cached = (load_persistent_json_strict(path, **where).get("ads") or {}) if path.exists() else {}
    live = ingest_run.read_status(store_dir() / "seniority.json").get("ads") or {}
    found, asked = run(load_ads(store_dir() / "ads.json"), cached, live, seniority.session(), args.limit, args.cap)
    write_validated_json(path, {"schema_version": 1, "model": seniority.MODEL, "ads": found}, **where,
                         expected_type=dict, required_keys=("ads",), min_shrink_ratio=0.5)
    moves = Counter(f"{r['published'] or 'unspecified'} to {r['level'] or 'unspecified'}" for r in found.values() if r["published"] != r["level"])
    print(f"seniority shadow: {len(found)} judged, {asked} new, {seniority.spent(AGENT):.0f} neurons today; {dict(moves)}")


if __name__ == "__main__":
    main()
