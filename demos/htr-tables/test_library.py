"""Consumer test suite exercising korv9/htr-tables from an external uv environment.

Run with:
    python -m uv run pytest -v -s test_library.py
"""

from __future__ import annotations

import csv
import importlib
import json
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq
import pytest

import htr_tables as ht
from htr_tables import ledger

ROTEMAN_DIR = Path(r"C:\Users\46762\VSCODE\htrflow-research\htr-tables\results\rotemansarkivet")


def _make_ruled_table(
    rows: int = 8,
    cols: int = 4,
    *,
    width: int = 1200,
    height: int = 900,
    margin: int = 100,
    with_ink: bool = True,
    angle_deg: float = 0.0,
) -> np.ndarray:
    """Create a synthetic ruled ledger image for generic CPU detector testing."""
    img = np.full((height, width), 245, dtype=np.uint8)
    xs = np.linspace(margin, width - margin, cols + 1, dtype=int)
    ys = np.linspace(margin, height - margin, rows + 1, dtype=int)
    for x in xs:
        cv2.line(img, (int(x), int(ys[0])), (int(x), int(ys[-1])), 35, 3)
    for y in ys:
        cv2.line(img, (int(xs[0]), int(y)), (int(xs[-1]), int(y)), 35, 3)
    if with_ink:
        for r in range(rows):
            for c in range(cols):
                org = (int(xs[c]) + 14, int((ys[r] + ys[r + 1]) / 2) + 6)
                cv2.putText(
                    img,
                    f"185{r}-0{(c % 9) + 1}-1{(r % 9)}",
                    org,
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    50,
                    1,
                    cv2.LINE_AA,
                )
    if angle_deg:
        center = (width / 2, height / 2)
        mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
        img = cv2.warpAffine(img, mat, (width, height), borderValue=245)
    return img


def test_public_api_and_packaging() -> None:
    """Verify wheel packaging: clean top-level namespace and excluded experiments."""
    public = sorted(dir(ht))
    print(f"\n[API] Public symbols ({len(public)}): {public}")
    for expected in (
        "detect_cells",
        "crop_cell",
        "attach_cells",
        "register_htrflow",
        "mask_image",
        "redact_cells",
        "with_readings",
        "row_records",
        "normalize_date",
        "from_json",
        "process_batch",
        "Reading",
    ):
        assert hasattr(ht, expected), f"Missing public symbol: {expected}"

    for leaked in ("CodeType", "ModuleType", "Path", "importlib", "sys"):
        assert leaked not in public, f"Leaked stdlib symbol in dir(htr_tables): {leaked}"

    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("htr_tables.experiments")


def test_rotemansarkivet_folio7_ledger_vs_generic() -> None:
    """Compare form-specific ledger.read_page vs generic ht.detect_cells on 07393-f007."""
    source = ROTEMAN_DIR / "images" / "07393-f007.jpg"
    assert source.exists(), f"Missing source image: {source}"

    t0 = time.perf_counter()
    raw = source.read_bytes()
    image = ledger.decode(raw)
    page = ledger.read_page(image, "07393-f007", "SE_SSA_0032-H07393")
    t_ledger = time.perf_counter() - t0

    with (ROTEMAN_DIR / "cells.csv").open(encoding="utf-8", newline="") as f:
        expected = {
            (int(r["row"]) - 1, int(r["column"]) - 1): tuple(
                (int(r[f"x{i}"]), int(r[f"y{i}"])) for i in range(1, 5)
            )
            for r in csv.DictReader(f)
            if r["folio"] == "7"
        }
    found = {(c.row, c.col): tuple((round(x), round(y)) for x, y in c.polygon) for c in page.cells}
    assert len(page.grids) == 1
    assert len(page.cells) == 189
    assert found == expected

    t1 = time.perf_counter()
    generic = ht.detect_cells(source=source, document_id="SE_SSA_0032-H07393", page_id="07393-f007")
    t_generic = time.perf_counter() - t1

    print(
        f"\n[FOLIO 7] ledger.read_page: {len(page.cells)} cells, {len(page.grids)} grid, "
        f"refused={len(page.refused)}, {t_ledger:.2f}s"
    )
    print(
        f"[FOLIO 7] ht.detect_cells (generic): {len(generic.cells)} cells, {len(generic.grids)} grids, "
        f"refused={len(generic.refused)}, {t_generic:.2f}s"
    )


def test_rotemansarkivet_all_15_folios() -> None:
    """Run ledger.read_page across all 15 public folios in volume 07393."""
    images = sorted((ROTEMAN_DIR / "images").glob("07393-f*.jpg"))
    assert len(images) == 15
    summary = []
    t0 = time.perf_counter()
    for img_path in images:
        image = ledger.decode(img_path.read_bytes())
        page = ledger.read_page(image, img_path.stem, "SE_SSA_0032-H07393")
        rows = len({c.row for c in page.cells})
        cols = len({c.col for c in page.cells})
        summary.append((img_path.stem, len(page.cells), rows, cols, len(page.refused)))
    elapsed = time.perf_counter() - t0
    print(f"\n[15 FOLIOS] Processed 15 folios in {elapsed:.2f}s ({elapsed / 15:.2f}s/page):")
    for stem, cells, rows, cols, refused in summary:
        print(f"  {stem}: cells={cells} ({rows}x{cols}), refused={refused}")
    assert all(cells > 0 for _, cells, _, _, _ in summary)


def test_generic_detector_on_synthetic_and_edge_cases() -> None:
    """Test ht.detect_cells on synthetic ruled tables (clean, skewed) and a blank page."""
    clean = _make_ruled_table(rows=8, cols=4, with_ink=True, angle_deg=0.0)
    skewed = _make_ruled_table(rows=8, cols=4, with_ink=True, angle_deg=1.5)
    blank = np.full((800, 1000), 250, dtype=np.uint8)

    p_clean = ht.detect_cells(clean, document_id="synth", page_id="clean-8x4")
    p_skewed = ht.detect_cells(skewed, document_id="synth", page_id="skewed-1.5deg")
    p_blank = ht.detect_cells(blank, document_id="synth", page_id="blank")

    print(
        f"\n[SYNTHETIC] clean 8x4 (32 expected): cells={len(p_clean.cells)}, "
        f"grids={len(p_clean.grids)}, refused={len(p_clean.refused)}"
    )
    print(
        f"[SYNTHETIC] skewed 1.5deg 8x4: cells={len(p_skewed.cells)}, "
        f"grids={len(p_skewed.grids)}, refused={len(p_skewed.refused)}"
    )
    print(
        f"[SYNTHETIC] blank page: cells={len(p_blank.cells)}, "
        f"grids={len(p_blank.grids)}, refused={len(p_blank.refused)}"
    )
    assert len(p_clean.cells) == 32
    assert len(p_blank.cells) == 0


def test_readings_normalization_crops_and_exports(tmp_path: Path) -> None:
    """Test cut, with_readings (multi-reading), normalize_date, row_records, and all 5 writers."""
    source = ROTEMAN_DIR / "images" / "07393-f007.jpg"
    image = ledger.decode(source.read_bytes())
    page = ledger.read_page(image, "07393-f007", "SE_SSA_0032-H07393")

    # Test crop_cell() on cell (row 23, col 0) -> printed row 24
    target = next(c for c in page.cells if c.row == 23 and c.col == 0)
    crop = ht.crop_cell(image, target)
    assert crop.image.size > 0
    print(f"\n[CROP] Row 24 col 0 crop shape: {crop.image.shape}, box={target.box}")

    # Test multi-reading attachment & date normalization
    date_cell = next(c for c in page.cells if c.row == 23 and c.col == 3)
    readings = {
        page.cell_id(date_cell): [
            ht.Reading(
                "1850 Juni 29",
                "predicted",
                source="swedish-lion",
                confidence=0.993,
                model_id="Riksarkivet/swedish-lion-trocr-large-handwritten-char",
                model_version="211e6b9c",
            ),
            ht.Reading(
                "1850 Juni 27",
                "predicted",
                source="ai-assistant",
                confidence=None,
            ),
        ]
    }
    page = ht.with_readings(page, readings, date_layout="year month day")
    rows = list(ht.row_records(page, {0: "name_and_occupation", 3: "birth_day"}))
    assert len(rows) == 27

    # Date normalization spot checks
    d_sv = ht.normalize_date("1850 Juni 29", "year month day")
    d_fi = ht.normalize_date("28/8 74", "day month year")
    d_bad = ht.normalize_date("1850 Feb 30", "year month day")
    print(
        f"[DATES] '1850 Juni 29' -> {d_sv.normalized_date} ({d_sv.status}); "
        f"'28/8 74' -> {d_fi.normalized_date} ({d_fi.status}); "
        f"'1850 Feb 30' -> {d_bad.normalized_date} ({d_bad.status})"
    )
    assert d_sv.normalized_date == "1850-06-29" and d_sv.status == "valid"
    assert d_fi.normalized_date == "XX74-08-28"
    assert d_bad.status != "valid"

    # All 5 export formats + JSON round-trip + Parquet append
    out = tmp_path / "exports"
    page.write.json(path=out / "page.json")
    restored = ht.from_json((out / "page.json").read_text(encoding="utf-8"))
    assert restored == page

    page.write.jsonl(path=out / "cells.jsonl", level="cell")
    page.write.jsonl(path=out / "rows.jsonl", level="row")
    page.write.csv(path=out / "cells.csv", level="cell")
    page.write.parquet(path=out / "cells.parquet", level="cell")
    page.write.parquet(path=out / "dataset", level="cell", mode="append")
    page.write.parquet(path=out / "dataset", level="cell", mode="append")
    page.write.page_xml(path=out / "page.xml")

    tbl = pq.read_table(out / "dataset")
    assert tbl.num_rows == 189 * 2
    xml_root = ET.fromstring((out / "page.xml").read_text(encoding="utf-8"))
    assert xml_root.tag.endswith("PcGts")
    jsonl_lines = (out / "cells.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(jsonl_lines) == 189
    first_rec = json.loads(jsonl_lines[0])
    assert "cell_id" in first_rec and "polygon" in first_rec
    print(
        f"[EXPORTS] JSON round-trip OK, JSONL={len(jsonl_lines)} rows, "
        f"Parquet append={tbl.num_rows} rows, PAGE XML root={xml_root.tag}"
    )


def test_batch_processing_and_resume(tmp_path: Path) -> None:
    """Test ht.process_batch on 2 synthetic ruled pages + resume=True skip behavior."""
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    for name in ("p1.png", "p2.png"):
        cv2.imwrite(str(in_dir / name), _make_ruled_table(rows=5, cols=3))

    out_dir = tmp_path / "batch_out"
    r1 = ht.process_batch(
        sources=sorted(in_dir.glob("*.png")),
        path=out_dir,
        document_id="synth-vol",
        run_id="run-1",
        resume=True,
    )
    r2 = ht.process_batch(
        sources=sorted(in_dir.glob("*.png")),
        path=out_dir,
        document_id="synth-vol",
        run_id="run-1",
        resume=True,
    )
    print(
        f"\n[BATCH] Run 1: ok={r1.successful}, failed={r1.failed}, skipped={r1.skipped} | "
        f"Run 2 (resume): ok={r2.successful}, failed={r2.failed}, skipped={r2.skipped}"
    )
    assert r1.successful == 2 and r1.failed == 0 and r1.skipped == 0
    assert r2.skipped == 2 and r2.failed == 0
