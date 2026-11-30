"""Gold reads silver, seeds and other gold, never bronze staging (docs/platform/pipeline.md,
"Medallion layers"). The gold models that still read a stg_ model are listed in
platform/architecture/gold_reads_bronze.txt; the list may only shrink. A new gold read of bronze
fails here, and so does a listed read that no longer exists, so the list stays exact."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GOLD = ROOT / "platform/models/gold"
DEBT = ROOT / "platform/architecture/gold_reads_bronze.txt"
REF = re.compile(r"""ref\(\s*['"](stg_[a-z0-9_]+)['"]\s*\)""")


def gold_reads_of_bronze() -> set[str]:
    return {f"{path.stem} {name}"
            for path in GOLD.rglob("*") if path.suffix in (".sql", ".py")
            for name in REF.findall(path.read_text(encoding="utf-8"))}


def listed() -> set[str]:
    return {line.strip() for line in DEBT.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")}


def test_no_new_gold_reads_of_bronze():
    new = sorted(gold_reads_of_bronze() - listed())
    assert not new, f"Gold reads bronze; build a silver model instead: {new}"


def test_the_debt_list_is_exact():
    gone = sorted(listed() - gold_reads_of_bronze())
    assert not gone, f"Remove from {DEBT.name}, the read is gone: {gone}"


def test_the_pattern_finds_sql_and_python_refs():
    assert REF.findall("from {{ ref('stg_market_ads') }} join {{ ref('int_x') }}") == ["stg_market_ads"]
    assert REF.findall('dbt.ref("stg_concept_chunks")') == ["stg_concept_chunks"]
