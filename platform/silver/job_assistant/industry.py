"""The kind of employer and its industry, from what its own ads say, for the employer panel.

    python platform/silver/job_assistant/industry.py             # updates raw/job_assistant/industry.json
    python platform/silver/job_assistant/industry.py --evaluate  # against the labelled employers

Reads employer kind and industry from the employer's ads in three steps (SNI codes from SCB's
register are fetched separately in register.py); the first that answers decides:
1. public: the organisation number's group digit is 2 (state, region, municipality);
2. intermediary: a consultancy or staffing firm that places people at clients, by its name
   ("Consulting", "Bemanning", ...) or by its ads speaking of clients and assignments (MIDDLE, at
   least once per ad); the reader is hired by the intermediary, whatever the client's industry;
3. for the others, intermediary or an industry of INDUSTRIES, chosen by gemma on Workers AI from the employer's
   name and the sentences of its ads that describe the company, and kept only when gemma quotes
   words of that text that are found in it. A new text is asked once (cached by its hash), inside
   CAP and at most PER_RUN employers a run; an employer gemma cannot place stays unplaced.

The labels (industry_labels.csv) are this project's reading of 147 employers' texts, not a
register: the 60 with most ads and 90 drawn at random (seed 7) on 2026-12-01; three said too
little to label. With all three steps on 2026-12-01, 27 of 28 public and 56 of 60 intermediary answers were right,
but only 32 of 56 industry answers (38 with industry, energy, transport and building as one), so
`published` (the classes at GATE or above) held public and intermediary only; the industries are
kept here and not shown. A word list for the industries was right for 11 of 23 and is not used.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from bronze.job_assistant import history  # noqa: E402
from bronze.job_assistant.ads import store_dir  # noqa: E402
from helpers import workers_ai  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

AGENT = "job-assistant"
CAP = 1500  # neurons per UTC day for this project, of the 10,000 the account shares
MODEL = "@cf/google/gemma-4-26b-a4b-it"
# Neurons per token, fitted to the measured 30.2 neurons for 2,341 in and 331 out (measured on Workers AI).
GEMMA_IN, GEMMA_OUT = 9091 / 1e6, 27273 / 1e6
LABELS = Path(__file__).with_name("industry_labels.csv")
PER_RUN = 60  # employers gemma is asked about per run, about 340 neurons
GATE = 0.85  # a class is published only when this share of its labelled answers is right
TEXT_CHARS = 1200
# class: (Swedish name, English name, SNI 2025 sections)
INDUSTRIES = {
    "software": ("Mjukvara och internettjänster", "Software and online services", "J 58.2, 62, 63"),
    "telecom": ("Telekom", "Telecommunications", "J 61"),
    "finance": ("Bank, finans och försäkring", "Banking, finance and insurance", "K"),
    "education": ("Utbildning och forskning", "Education and research", "P, M 72"),
    "health": ("Vård, läkemedel och medicinteknik", "Health, pharma and medtech", "Q, C 21, C 32.5"),
    "industry": ("Industri och tillverkning", "Manufacturing and engineering", "C, M 71"),
    "retail": ("Handel och e-handel", "Retail and e-commerce", "G"),
    "energy": ("Energi och miljö", "Energy and utilities", "D, E"),
    "transport": ("Transport och logistik", "Transport and logistics", "H"),
    "media": ("Media, spel och kultur", "Media, games and culture", "J 58-60, R"),
    "real_estate": ("Bygg och fastighet", "Construction and real estate", "F, L"),
    "services": ("Övriga tjänster", "Other services", "M, N, S"),
}
KINDS = {"public": ("Offentlig sektor", "Public sector", "O"),
         "intermediary": ("Konsult och bemanning", "Consultancy and staffing", "J 62, N 78")}
B = lambda words: re.compile(r"\b(?:" + words + r")\b", re.I)  # noqa: E731
NAME = B(r"consult\w*|konsult\w*|rekrytering|bemanning|staffing|personal|recruit\w*|hire|talent|interim|sourcing|"
         r"professionals|resources|careers?|search|academic work|experis|randstad|poolia|manpower|adecco")
MIDDLE = B(r"bemanning\w*|rekryteringsföretag\w*|rekryteringsbolag\w*|personaluthyrning|konsultuppdrag\w*|konsultbolag\w*|"
           r"it-konsult\w*|konsultföretag\w*|vår kund|våra kunders räkning|kundens räkning|kundföretaget|uppdragsgivare\w*|"
           r"our client|our clients|one of our clients|partner company|consultancy|consulting firm|staffing|"
           r"direktrekrytering|konsult hos|uppdrag hos|assignment|on behalf of")
CUE = B(r"vi är|vi har|om oss|om företaget|om bolaget|företaget|bolaget|koncernen|verksamhet|we are|about us|"
        r"our company|is a|is an|är ett|är en|grundades|founded|kunder|customers|leverantör|provider|specialiserade")
SYSTEM = " ".join([
    "You place a Swedish employer in one industry from what its own job ads say about it.",
    "Answer with JSON only: {\"industry\": <one key or \"unknown\">, \"quote\": <a few words copied exactly from the text>}.",
    "Keys: intermediary = a consultancy or staffing firm whose people work at its clients; "
    + "; ".join(f"{k} = {v[1]}" for k, v in INDUSTRIES.items()) + ".",
    "Choose the employer's own business, not its customers'. Answer unknown when the text does not say.",
])
ANSWERS = {*INDUSTRIES, "intermediary"}


def ledger() -> Path:
    """The project's own Workers AI ledger, so its spend is counted on its own."""
    return store_dir() / "ledger.jsonl"


def spent() -> float:
    return workers_ai.spent_today(ledger())


def session():
    """A Workers AI session with retry/backoff, or None without credentials."""
    token = (os.environ.get("CLOUDFLARE_AI_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if not token or not os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip():
        return None
    http = rawstore.session()
    http.headers["Authorization"] = "Bearer " + token
    return http


def fold(text: str) -> str:
    return " ".join(text.replace("“", '"').replace("”", '"').split()).casefold()


def own_words(rows: list[dict], limit: int = 20) -> str:
    """The employer's name and the distinct sentences of its newest ads that describe the company."""
    seen, out = set(), []
    for r in rows[:limit]:
        for s in re.split(r"(?<=[.!?])\s+|\n+", r.get("description") or ""):
            s = s.strip()
            if 30 <= len(s) <= 400 and CUE.search(s) and s.casefold() not in seen:
                seen.add(s.casefold())
                out.append(s)
    return (f"{rows[0]['employer']}. " + " ".join(out))[:TEXT_CHARS]


def kind(number: str, rows: list[dict]) -> str | None:
    """Steps 1 and 2: public or intermediary, else None."""
    if number[0] == "2":
        return "public"
    name = Counter(r["employer"] for r in rows).most_common(1)[0][0]
    asks = sum(len(MIDDLE.findall(r.get("description") or "")) for r in rows[:20]) / min(len(rows), 20)
    return "intermediary" if NAME.search(name) or asks >= 1.0 else None


def ask(text: str, http) -> dict | None:
    """Step 3: gemma's industry with its quote, checked against the text; None when the budget says no."""
    estimate = (len(SYSTEM) + len(text)) // 3 * GEMMA_IN + 60 * GEMMA_OUT
    if http is None or spent() + estimate > CAP:
        return None
    response = http.post(workers_ai.run_url(MODEL), timeout=120, json={
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
        "max_tokens": 60, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}})
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    if not (response.ok and body.get("success")):
        workers_ai.append_ledger(AGENT, (len(SYSTEM) + len(text)) // 3, estimate, ledger(), model=MODEL)
        raise RuntimeError(f"Workers AI {response.status_code}")
    result = body["result"]
    usage = result.get("usage") or {}
    tokens_in, tokens_out = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
    workers_ai.append_ledger(AGENT, tokens_in, tokens_in * GEMMA_IN + tokens_out * GEMMA_OUT, ledger(),
                             model=MODEL, tokens_out=tokens_out)
    answer = (result.get("response") or ((result.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    try:
        found = json.loads(re.search(r"\{.*\}", answer, re.S).group())
    except (AttributeError, ValueError):
        return {"industry": None}
    quote = str(found.get("quote") or "").strip()
    ok = found.get("industry") in ANSWERS and len(quote) >= 4 and fold(quote) in fold(text)
    return {"industry": found["industry"] if ok else None, "quote": quote if ok else None}


def labels() -> dict[str, str]:
    merge = {"staffing": "intermediary", "it_consulting": "intermediary"}
    with LABELS.open(encoding="utf-8") as handle:
        return {r["organisation_number"]: merge.get(r["industry"], r["industry"]) for r in csv.DictReader(handle)}


def run(groups: dict, cached: dict, http, limit: int) -> tuple[dict, int]:
    """Every employer's kind or industry; a text gemma answered before is not asked again."""
    out, asked = {}, 0
    for number, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        found = kind(number, rows)
        if found:
            out[number] = {"industry": found, "method": "number" if found == "public" else "rules"}
            continue
        text = own_words(rows)
        key = hashlib.sha256((SYSTEM + text).encode()).hexdigest()[:16]
        old = cached.get(number) or {}
        if old.get("text_hash") == key:
            out[number] = old
            continue
        if asked >= limit:
            continue
        try:
            answer = ask(text, http)
        except (RuntimeError, OSError) as error:
            # Workers AI down or refusing: keep what is known, ask again next run.
            print(f"industry: stopped asking ({workers_ai.safe(error)})", flush=True)
            break
        if answer is None:
            continue
        asked += 1
        out[number] = {**answer, "method": "gemma", "model": MODEL, "text_hash": key}
    return out, asked


def score(found: dict, known: dict) -> dict:
    per = Counter(); right = Counter()
    for number, label in known.items():
        got = (found.get(number) or {}).get("industry")
        if got:
            per[got] += 1
            right[got] += got == label
    return {k: [right[k], per[k]] for k in sorted(per)} | {
        "all": [sum(right.values()), sum(per.values()), len(known)]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--evaluate", action="store_true", help="ask about the labelled employers only and score them")
    args = ap.parse_args()
    groups = history.employers(str(date.today() - timedelta(days=365)))
    path = store_dir() / "industry.json"
    from helpers.validation.raw_contract import load_persistent_json_strict, write_validated_json

    cached = (load_persistent_json_strict(path, source_id="industry", relative_path="job_assistant/industry.json").get("employers") or {})
    known = labels()
    http = session()
    if args.evaluate:
        found, asked = run({n: g for n, g in groups.items() if n in known}, cached, http, len(known))
        print(json.dumps({"asked": asked, "right_of_answered": score(found, known)}))
        cached.update(found)
    else:
        found, asked = run(groups, cached, http, PER_RUN)
        cached = {**{n: v for n, v in cached.items() if n in groups}, **found}
        print(f"industry: {len(found)} of {len(groups)} employers, {asked} asked")
    evaluation = score(cached, known)
    published = sorted(k for k, v in evaluation.items() if k != "all" and v[1] >= 20 and v[0] / v[1] >= GATE)
    write_validated_json(
        path,
        {"schema_version": 1, "labels_sha256": hashlib.sha256(LABELS.read_bytes()).hexdigest(),
         "gate": GATE, "evaluation": evaluation, "published": published, "employers": cached},
        source_id="industry",
        relative_path="job_assistant/industry.json",
        expected_type=dict,
        required_keys=("employers",),
        min_shrink_ratio=0.5,
    )


if __name__ == "__main__":
    main()
