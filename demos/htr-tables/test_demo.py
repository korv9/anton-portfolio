"""Contract & license-boundary tests for the generated HTR Tables demo bundle."""

from __future__ import annotations

import json
from pathlib import Path

PUBLIC_DIR = (
    Path(__file__).resolve().parents[2] / "frontend" / "public" / "projects" / "htr-tables"
)


def test_demo_json_contract() -> None:
    demo_path = PUBLIC_DIR / "data" / "demo.json"
    assert demo_path.exists(), "Run generate_demo.py first"
    data = json.loads(demo_path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "1.0"
    assert data["page_id"] == "07393-f007"
    assert len(data["cells"]) == 189
    assert len(data["rows"]) == 27
    assert len(data["geometry"]["columns"]) == 7
    assert len(data["geometry"]["rows"]) == 27

    w, h = data["image"]["width"], data["image"]["height"]
    assert w > 0 and h > 0
    for cell in data["cells"]:
        x1, y1, x2, y2 = cell["box"]
        assert 0 <= x1 < x2 <= w
        assert 0 <= y1 < y2 <= h
        assert len(cell["polygon"]) == 4

    # Verify Row 24 challenge (29 vs 27)
    ch = data["challenge"]
    assert ch["row_number"] == 24
    assert "29" in ch["swedish_lion"]["text"]
    assert "27" in (ch["assistant"]["text"] or "")


def test_referenced_assets_exist_and_respect_license_boundary() -> None:
    data = json.loads((PUBLIC_DIR / "data" / "demo.json").read_text(encoding="utf-8"))
    assert "CC BY" in data["credit"]["rotemansarkivet"]
    assert "unverified" in data["credit"]["disclaimer"].lower()

    public_root = PUBLIC_DIR.parents[1]
    red = data["pipeline_samples"]["redaction"]
    assert red["redacted_cells"] == 27
    assert "redacted" in red["sample_cell"]["flags"]
    assert red["sample_cell"]["readings"][0]["text"] == "[MASKERAD]"

    # Check full folio image, redaction previews & all figure/crop files exist
    for rel in [
        data["image"]["src"],
        red["before_src"],
        red["after_src"],
        *(f["src"] for f in data["figures"]),
    ]:
        asset = public_root / rel.lstrip("/")
        assert asset.exists(), f"Missing asset: {asset}"

    for item in data["gallery"]:
        asset = public_root / item["crop"].lstrip("/")
        assert asset.exists(), f"Missing gallery crop: {asset}"

    # License boundary: never redistribute restricted Finnish migration scans
    for path in PUBLIC_DIR.rglob("*"):
        if path.is_file():
            name = path.name.lower()
            assert "finnish" not in name and "migration" not in name, (
                f"Restricted asset name found in public directory: {path}"
            )
