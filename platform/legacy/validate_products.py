"""Check published product data against pinned upstream exports."""
import csv
import json
import re
from pathlib import Path

# Line-ending-normalised, so a hash taken on a Windows checkout matches on Linux and in CI.
from portfolio.core.io import sha_of  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "frontend/public"


def main():
    catalog = json.loads((PUBLIC / "data/products/catalog.json").read_text(encoding="utf-8"))
    assert {row["id"] for row in catalog} == {"politics", "welfare", "jobs", "drugcomb", "allegoria",
                                               "thesis", "homie", "symbolic-atlas"}
    assert len(catalog) == 8
    datasets = json.loads((PUBLIC / "data/products/datasets.json").read_text(encoding="utf-8"))
    assert len({row["id"] for row in datasets}) == len(datasets) == 22
    for dataset in datasets:
        path = PUBLIC / dataset["csv"].lstrip("/")
        assert sha_of(path.read_bytes()) == dataset["sha256"], path
        with path.open(encoding="utf-8-sig", newline="") as handle:
            original = list(csv.DictReader(handle))
        records = json.loads((PUBLIC / dataset["path"].lstrip("/")).read_text(encoding="utf-8"))
        assert len(records) == len(original) == dataset["rows"]
        assert all(set(record) == set(dataset["columns"]) for record in records)
        for source, record in zip(original, records):
            for key, value in source.items():
                if value == "" or value.lower() == "nan":
                    assert record[key] is None
                elif isinstance(record[key], (int, float)):
                    assert float(value) == record[key], (path, key, value)
                else:
                    assert value == record[key], (path, key, value)
    report = json.loads((PUBLIC / "data/products/drugcomb/report.json").read_text(encoding="utf-8"))
    assert len(report["source"]["revision"]) == 40
    assert report["source"]["raw_data_included"] is False
    assert report["funnel"][-1]["rows"] == report["overview"]["combinations"] == 396498
    assert all(a["rows"] >= b["rows"] for a, b in zip(report["funnel"], report["funnel"][1:]))
    for model in {row["model"] for row in report["metrics"]}:
        rows = [row for row in report["metrics"] if row["model"] == model]
        assert {row["scheme"] for row in rows} == {"random", "cold_pair", "cold_drug", "cold_cell"}
        assert all(row["pearson"] is None or -1 <= row["pearson"] <= 1 for row in rows)
    # Every figure the report links, and only those, ships as a PNG and SVG pair.
    drugcomb = PUBLIC / 'data/products/drugcomb'
    linked = set(re.findall(r'\(figures/([\w-]+)\.png\)', (drugcomb / 'REPORT.md').read_text(encoding='utf-8')))
    assert len(linked) == 17, sorted(linked)
    assert {f.stem for f in (drugcomb / 'figures').glob('*.png')} == linked
    assert {f.stem for f in (drugcomb / 'figures').glob('*.svg')} == linked
    print('Verified eight project contracts, 22 DrugComb tables, evaluation splits and 17 figure pairs.')


if __name__ == '__main__':
    main()
