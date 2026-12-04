"""Fetch the AI Act sources from Cellar.

    python platform/bronze/eu_ai_act/run.py

Safe to run on a schedule: unchanged texts are not rewritten, changed Cellar answers
are kept as new versions, and the requests are few and spaced out.
"""
from __future__ import annotations

import sys

from bronze.eu_ai_act import ingest_cellar

if __name__ == "__main__":
    sys.exit(ingest_cellar.main())
