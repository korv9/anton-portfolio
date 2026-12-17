"""texts-remaining.json: the full public text of every open, non-duplicate ad, read on demand by
the board, from gold.fact_job_ad. Texts pending name checks or still containing a phone number are withheld
(their ids under `withheld`); the board links them to Platsbanken meanwhile.
"""
from __future__ import annotations

import re

from helpers.job_content import EMAIL, PHONE, redact_names


def rows(db, sql: str) -> list[dict]:
    result = db.execute(sql)
    names = [d[0] for d in result.description]
    return [dict(zip(names, r)) for r in result.fetchall()]


def iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def build(
    db,
    generated_at: str,
    unchecked: set[str],
    checked_hashes: dict[str, str] | None = None,
) -> dict:
    texts = {
        t.pop("ad_id"): t
        for t in rows(
            db,
            """select external_job_id as ad_id, description, text_origin, contact_redactions, content_hash
               from gold.fact_job_ad
               where source = 'platsbanken' and source_origin = 'store'
                 and is_open and not is_duplicate
               order by external_job_id""",
        )
    }
    withheld = set(unchecked)
    if checked_hashes is not None:
        for k, v in texts.items():
            if checked_hashes.get(k) != v.get("content_hash"):
                withheld.add(k)
    # A stored hash can still match after the phone detector changes. Keep the approved
    # bytes intact and link to the source until the text has been reprocessed.
    withheld.update(k for k, v in texts.items() if re.search(PHONE, v.get("description") or ""))
    return {"schema_version": 1, "generated_at": generated_at,
            "texts": {k: v for k, v in texts.items() if k not in withheld}, "withheld": sorted(withheld)}


def contacts(texts: dict) -> list[str]:
    """An e-mail address, phone number or marked contact name left in a published text, by ad id."""
    return [f"texts-remaining.json: {kind} in ad {key}" for key, t in texts.items()
            for kind, pattern in (("an e-mail address", EMAIL), ("a phone number", PHONE))
            if re.search(pattern, t.get("description") or "")] + [
        f"texts-remaining.json: a contact name in ad {key}" for key, t in texts.items()
        if redact_names(t.get("description") or "")[1]]


def problems(remaining: dict, ads: dict) -> list[str]:
    """Every open, non-duplicate ad has its text unless withheld, no other ad has one, and no text
    keeps a contact detail."""
    if remaining.get("schema_version") != 1:
        return ["texts-remaining.json needs schema_version 1"]
    wanted = {a["id"] for a in ads["ads"] if not a["removed_at"] and not a["expired"] and not a["duplicate_of"]}
    out = []
    if set(remaining["texts"]) != wanted - set(remaining.get("withheld", [])):
        out.append("texts-remaining.json: ids differ from the open, non-duplicate ads")
    return out + contacts(remaining["texts"])
