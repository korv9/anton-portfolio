"""Cloudflare Workers AI over REST: the model URL and a spend ledger kept within the free daily quota.

Every call appends {utc, agent, model, tokens_in, tokens_out, neurons_est} to
warehouse/features/workers_ai/workers_ai_ledger.jsonl, so a caller can stop before the UTC day's
free neurons run out (silver/job_assistant/industry.py).

CLOUDFLARE_ACCOUNT_ID (and CLOUDFLARE_API_TOKEN for the caller's request) come from the environment.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from helpers.core.config import ROOT

LEDGER = ROOT / "warehouse/features/workers_ai/workers_ai_ledger.jsonl"


def spent_today(ledger: Path = LEDGER, now: datetime | None = None) -> float:
    """Neurons the ledger records for the current UTC day."""
    day = (now or datetime.now(timezone.utc)).date().isoformat()
    if not ledger.is_file():
        return 0.0
    rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    return sum(r.get("neurons_est") or 0 for r in rows if r["utc"][:10] == day)


def append_ledger(agent: str, tokens: int, neurons: float, ledger: Path = LEDGER, *, model: str,
                  tokens_out: int = 0) -> None:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "agent": agent,
                              "model": model, "tokens_in": tokens, "tokens_out": tokens_out,
                              "neurons_est": round(neurons, 4)}) + "\n")


def run_url(model: str) -> str:
    return f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID'].strip()}/ai/run/{model}"
