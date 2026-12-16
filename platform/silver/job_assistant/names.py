"""People's names in the stored ad texts, found by a Swedish NER model and replaced before publication.

    python platform/silver/job_assistant/names.py                 # the rows not yet checked, up to --limit
    python platform/silver/job_assistant/names.py --limit 0       # every row on the board

job_content.redact already replaces e-mail addresses, phone numbers and the names a contact word
marks ("Kontaktperson: ..."). It misses a name written before its title ("<name>, Sektionschef
[kontaktuppgift utelämnad]"), the union representatives public employers list, and a first name
on its own ("kontakta <name>"). An audit of the 2,356 published texts on 2026-12-01 found such
names in 351 places next to contact wording and 130 elsewhere. Run over the store, the rule below
replaced 3,194 names (full names and their later first names) in 549 ads; of the 429 distinct full
names only two were no person (NOT_PEOPLE).

The model is KBLab/bert-base-swedish-cased-ner (MIT licence, revision pinned below). Its one-word
PER answers were mostly tools ("Jenkins", "Kafka") and its lower-case ones word pieces, so a name
is replaced only when it is
- two to four words on one line, each a capital and then lower-case letters, scored 0.9 or more,
  and not part of the employer's name; or
- a later first name of such a name in the same text ("kontakta <first name>").
Each replacement reads `[namn utelämnat]`.

The rows the board shows (open, or removed in the last 30 days) are checked; a checked row carries
`names_checked`, its content hash after the replacement, and `source_hash`, the hash JobTech's text
had, which ads.apply compares so an unchanged ad sent again keeps its checked text. export.py
leaves out the text of a row not yet checked, so an unchecked name is never published: the ad then
links to Platsbanken until this step has run.
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone

from bronze.job_assistant.ads import duplicates, hashes, load_ads, save_ads, store_dir  # noqa: E402

MODEL = "KBLab/bert-base-swedish-cased-ner"
REVISION = "f3c83af8196b812028fc08e1971a2d289d0a3f1d"
MIN_SCORE = 0.9
MARK = "[namn utelämnat]"
WORD = re.compile(r"[A-ZÅÄÖÉÜØÆ][a-zåäöéüøæ'-]+")
CHUNK = 900  # characters per model call, safely under its 512 tokens
# ponytail: names the model reads as people that are a tool or a firm, found as the only names
# replaced in ads of three or more employers on 2026-12-01; a person's name never recurred so. A
# recurrence count over the store replaces this list if more appear.
NOT_PEOPLE = frozenset({"Claude Code", "Jefferson Wells"})


def model():
    from transformers import pipeline
    return pipeline("token-classification", model=MODEL, revision=REVISION, aggregation_strategy="simple")


def chunks(text: str):
    """(offset, piece) of at most CHUNK characters, cut at line ends where it can."""
    start = 0
    while start < len(text):
        end = min(start + CHUNK, len(text))
        cut = text.rfind("\n", start, end)
        end = cut + 1 if end < len(text) and cut > start else end
        yield start, text[start:end]
        start = end


def person(name: str, employer: str) -> bool:
    words = name.split(" ")
    return ("\n" not in name and 2 <= len(words) <= 4 and all(WORD.fullmatch(w) for w in words)
            and name not in NOT_PEOPLE and name.casefold() not in (employer or "").casefold())


def spans(text: str, employer: str, ner) -> list[tuple[int, int]]:
    """Character spans of the names to replace, in text order, never overlapping."""
    found = []
    for offset, piece in chunks(text):
        for e in ner(piece):
            name = piece[e["start"]:e["end"]]
            if e["entity_group"] == "PER" and e["score"] >= MIN_SCORE and person(name, employer):
                found.append((offset + e["start"], offset + e["end"]))
    for first in {text[a:b].split(" ")[0] for a, b in found}:
        found += [(m.start(), m.end()) for m in re.finditer(rf"(?<!\w){re.escape(first)}(?!\w)", text)
                  if not any(a <= m.start() < b for a, b in found)]
    out = []
    for a, b in sorted(found):
        if not out or a >= out[-1][1]:
            out.append((a, b))
    return out


def replace(text: str, found: list[tuple[int, int]]) -> str:
    for a, b in reversed(found):
        text = text[:a] + MARK + text[b:]
    return text


def check(row: dict, ner) -> int:
    """Replace the names in one row and mark it checked; returns how many were replaced."""
    found = spans(row.get("description") or "", row.get("employer") or "", ner)
    row["source_hash"] = row.get("source_hash") or row["content_hash"]
    if found:
        row["description"] = replace(row["description"], found)
        row["name_redactions"] = (row.get("name_redactions") or 0) + len(found)
        hashes(row)
    row["names_checked"] = row["content_hash"]
    return len(found)


def shown(row: dict, since: str) -> bool:
    return not row.get("removed_at") or row["removed_at"][:10] >= since


def unchecked(ads: dict, now: datetime) -> list[dict]:
    since = str((now - timedelta(days=30)).date())
    return [r for r in ads.values() if shown(r, since) and r.get("names_checked") != r["content_hash"]]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=400, help="rows per run, newest first; 0 for all")
    args = ap.parse_args()
    path = store_dir() / "ads.json"
    ads = load_ads(path)
    todo = sorted(unchecked(ads, datetime.now(timezone.utc)), key=lambda r: r["first_seen"], reverse=True)
    todo = todo[:args.limit] if args.limit else todo
    if not todo:
        print("names: every shown row is checked")
        return
    ner = model()
    # Keep completed redactions if the runner reaches its time limit during catch-up.
    replaced = 0
    for start in range(0, len(todo), 100):
        replaced += sum(check(r, ner) for r in todo[start:start + 100])
        duplicates(ads)
        save_ads(path, ads)
    print(f"names: {len(todo)} rows checked, {replaced} names replaced, "
          f"{len(unchecked(ads, datetime.now(timezone.utc)))} rows left", flush=True)


if __name__ == "__main__":
    main()
