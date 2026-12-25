"""Generate static portfolio demo assets using the installed korv9/htr-tables library.

Usage:
    python -m uv run python generate_demo.py
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

import htr_tables as ht
from htr_tables import ledger

PAGE_ID = "07393-f007"
DOCUMENT_ID = "SE_SSA_0032-H07393"
LIBRARY_COMMIT = "a2054b89f77535bb7192a649ed17387a7449f2a4"

CREDIT_ROTEMAN = (
    "Stockholms stadsarkiv, Rotemansarkivet, SE/SSA/0032, ledger 07393, folio 7 "
    "via Stockholmskällan (post 8502), CC BY. Crops and overlays added."
)
CREDIT_DARE = (
    "DARE Swedish historical dates, CC BY 4.0 (original archive credits in figure)."
)
DISCLAIMER = (
    "All Rotemansarkivet readings are unverified machine predictions. "
    "No institution (Riksarkivet, SwedPop, Stockholms stadsarkiv) commissioned or endorsed this project."
)

# Strictly allowlisted public figures from htr-tables/docs/figures/ (never Finnish scans).
PUBLIC_FIGURES = [
    {
        "file": "ledger_anatomy.jpg",
        "title_en": "Ledger 07393 structure",
        "title_sv": "Uppslagets fyra paneler",
        "license": "CC BY",
        "credit": "Stockholms stadsarkiv · Stockholmskällan post 8502 · CC BY",
    },
    {
        "file": "dates_examples.png",
        "title_en": "Swedish DARE date cells",
        "title_sv": "Svenska DARE-datumceller",
        "license": "CC BY 4.0",
        "credit": CREDIT_DARE,
    },
    {
        "file": "dates_quality_flags.png",
        "title_en": "Quality flags on date crops",
        "title_sv": "Kvalitetsflaggor på datumutklipp",
        "license": "CC BY 4.0",
        "credit": CREDIT_DARE,
    },
    {
        "file": "dates_layout_examples.png",
        "title_en": "Calendar-guided date decoding",
        "title_sv": "Kalenderstyrd datumtolkning",
        "license": "CC BY 4.0",
        "credit": CREDIT_DARE,
    },
    {
        "file": "ledger_records.jpg",
        "title_en": "Competing birth date readings",
        "title_sv": "Avvikande läsningar av födelsedatum",
        "license": "CC BY",
        "credit": "Stockholms stadsarkiv · Stockholmskällan post 8502 · CC BY · Unverified",
    },
]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _save_crop(image: np.ndarray, box: list[int], dest: Path, pad: int = 4) -> bool:
    h, w = image.shape[:2]
    x1, y1, x2, y2 = box
    x1 = max(0, x1 - pad)
    y1 = max(0, y1 - pad)
    x2 = min(w, x2 + pad)
    y2 = min(h, y2 + pad)
    if x2 <= x1 or y2 <= y1:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    return bool(cv2.imwrite(str(dest), image[y1:y2, x1:x2]))


def generate(htr_repo: Path, out_dir: Path) -> dict[str, Any]:
    roteman_dir = htr_repo / "results" / "rotemansarkivet"
    figures_dir = htr_repo / "docs" / "figures"
    source_img = roteman_dir / "images" / f"{PAGE_ID}.jpg"
    if not source_img.exists():
        raise FileNotFoundError(f"Missing Rotemansarkivet folio image: {source_img}")

    raw_bytes = source_img.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    # Decode both grayscale (for ledger.read_page) and color BGR (for aesthetic visual crops).
    grey = ledger.decode(raw_bytes)
    color = cv2.imdecode(np.frombuffer(raw_bytes, np.uint8), cv2.IMREAD_COLOR)
    if color is None:
        raise RuntimeError(f"Failed to decode color image: {source_img}")
    img_h, img_w = color.shape[:2]

    # Run htr-tables form-specific ledger detector.
    page = ledger.read_page(grey, PAGE_ID, DOCUMENT_ID)
    page = replace(page, image_filename=source_img.name, image_sha256=sha256, run_id="portfolio-demo")

    # Verify live coordinates against published Rotemansarkivet cells.csv.
    expected = {
        (int(r["row"]) - 1, int(r["column"]) - 1): tuple(
            (int(r[f"x{i}"]), int(r[f"y{i}"])) for i in range(1, 5)
        )
        for r in _read_csv(roteman_dir / "cells.csv")
        if r["folio"] == "7"
    }
    found = {(c.row, c.col): tuple((round(x), round(y)) for x, y in c.polygon) for c in page.cells}
    if len(page.grids) != 1 or len(page.cells) != 189 or found != expected:
        raise ValueError("Live grid differs from published Rotemansarkivet coordinates.")

    # Join published precomputed readings using htr_tables.with_readings + row_records.
    records_by_id = {
        r["record_id"]: r for r in _read_csv(roteman_dir / "records.csv") if r["folio"] == "7"
    }
    by_eye = {r["record_id"]: r["by_eye"] for r in _read_csv(roteman_dir / "birth-dates-by-reader.csv")}

    readings: dict[str, ht.Reading] = {}
    for cell in page.cells:
        if cell.col == 0:
            rec = records_by_id[f"{PAGE_ID}-r{cell.row + 1:02}"]
            raw_name = rec["name_text_raw"]
            readings[page.cell_id(cell)] = ht.Reading(
                "" if raw_name == "(empty)" else raw_name,
                "predicted",
                source=rec["name_model"],
                confidence=float(rec["name_confidence"]) if rec["name_confidence"] else None,
            )
    page = ht.with_readings(page, readings)

    # Prepare output directories.
    images_out = out_dir / "images"
    figures_out = images_out / "figures"
    crops_out = out_dir / "crops"
    data_out = out_dir / "data"
    for d in (images_out, figures_out, crops_out, data_out):
        d.mkdir(parents=True, exist_ok=True)

    # Copy full folio scan.
    shutil.copy2(source_img, images_out / f"{PAGE_ID}.jpg")

    # Copy allowlisted public figures.
    figures_meta = []
    for fig in PUBLIC_FIGURES:
        src = figures_dir / fig["file"]
        if src.exists():
            shutil.copy2(src, figures_out / fig["file"])
            figures_meta.append(
                {
                    **fig,
                    "src": f"/projects/htr-tables/images/figures/{fig['file']}",
                }
            )

    # Export real library artifacts (JSONL + PAGE XML) for pipeline inspection.
    page.write.jsonl(path=data_out / "cells.jsonl", level="cell", mode="overwrite")
    page.write.page_xml(path=data_out / "page.xml", mode="overwrite")

    sample_jsonl = (data_out / "cells.jsonl").read_text(encoding="utf-8").splitlines()[:2]
    sample_xml = "\n".join((data_out / "page.xml").read_text(encoding="utf-8").splitlines()[:16])

    # Run opt-in deterministic PII redaction (redact_cells + mask_image) on column 0.
    redacted_page = ht.redact_cells(page, columns=[0], replacement="[MASKERAD]")
    masked_color = ht.mask_image(color, redacted_page, padding=4, color=(18, 21, 26))
    # Crop rows 21-26 across the left table so visitors clearly see masked names beside intact dates.
    r_slice = [c for c in page.cells if 20 <= c.row <= 25]
    rx1 = max(0, round(min(c.box[0] for c in r_slice)) - 24)
    ry1 = max(0, round(min(c.box[1] for c in r_slice)) - 20)
    rx2 = min(img_w, round(max(c.box[2] for c in r_slice)) + 24)
    ry2 = min(img_h, round(max(c.box[3] for c in r_slice)) + 20)
    cv2.imwrite(str(images_out / "redacted_before.jpg"), color[ry1:ry2, rx1:rx2])
    cv2.imwrite(str(images_out / "redacted_after.jpg"), masked_color[ry1:ry2, rx1:rx2])
    redacted_row24 = next(
        rec
        for rec in ht.cell_records(redacted_page, run_id="portfolio-demo")
        if rec["row_index"] == 23 and rec["col_index"] == 0
    )

    # Build structured rows + cut real crops via htr_tables.cut() and strip bounding boxes.
    rows_payload: list[dict[str, Any]] = []
    for row_rec in ht.row_records(page, {0: "name_and_occupation"}):
        row_idx = int(row_rec["row_index"])
        record_id = f"{PAGE_ID}-r{row_idx + 1:02}"
        saved = records_by_id[record_id]
        name_box = list(map(int, saved["name_box_px"].split()))
        birth_box = list(map(int, saved["birth_box_px"].split()))
        flags = [f for f in saved["flags"].split(";") if f]

        name_crop_rel = f"/projects/htr-tables/crops/r{row_idx + 1:02}_name.png"
        birth_crop_rel = f"/projects/htr-tables/crops/r{row_idx + 1:02}_birth.png"

        # Use ht.crop_cell() on col 0 cell for library verification, and save color crops for UI.
        col0_cell = next(c for c in page.cells if c.row == row_idx and c.col == 0)
        _ = ht.crop_cell(grey, col0_cell)
        has_name_crop = _save_crop(color, name_box, crops_out / f"r{row_idx + 1:02}_name.png", pad=6)
        has_birth_crop = _save_crop(color, birth_box, crops_out / f"r{row_idx + 1:02}_birth.png", pad=6)

        birth_raw = saved["birth_text_raw"]
        birth_norm = saved["birth_date_normalized"] or None
        norm_check = (
            ht.normalize_date(birth_raw, "year month day")
            if birth_raw and birth_raw != "(empty)"
            else None
        )

        rows_payload.append(
            {
                "record_id": record_id,
                "row_index": row_idx,
                "row_number": row_idx + 1,
                "flags": flags,
                "name": {
                    "cell_id": page.cell_id(col0_cell),
                    "raw": "" if saved["name_text_raw"] == "(empty)" else saved["name_text_raw"],
                    "surname": saved["surname"] or None,
                    "given_names": saved["given_names"] or None,
                    "occupation": saved["occupation"] or None,
                    "confidence": float(saved["name_confidence"]) if saved["name_confidence"] else None,
                    "model": saved["name_model"],
                    "box": name_box,
                    "crop": name_crop_rel if has_name_crop else None,
                },
                "birth": {
                    "cell_ids": [
                        page.cell_id(c)
                        for c in page.cells
                        if c.row == row_idx and c.col in (3, 4, 5)
                    ],
                    "raw": "" if birth_raw == "(empty)" else birth_raw,
                    "normalized": birth_norm,
                    "norm_status": norm_check.status if norm_check else None,
                    "confidence": float(saved["birth_confidence"]) if saved["birth_confidence"] else None,
                    "model": saved["birth_model"],
                    "skipped": saved["birth_not_read_because"] or None,
                    "assistant_comparison": by_eye.get(record_id) or None,
                    "box": birth_box,
                    "crop": birth_crop_rel if has_birth_crop else None,
                },
            }
        )

    # Serialize all 189 cells with coordinates and attached metadata.
    cells_payload: list[dict[str, Any]] = []
    for cell in page.cells:
        row_info = rows_payload[cell.row]
        reading_text = None
        reading_conf = None
        reading_norm = None
        if cell.col == 0 and row_info["name"]["raw"]:
            reading_text = row_info["name"]["raw"]
            reading_conf = row_info["name"]["confidence"]
        elif cell.col in (3, 4, 5) and row_info["birth"]["raw"]:
            reading_text = row_info["birth"]["raw"]
            reading_conf = row_info["birth"]["confidence"]
            reading_norm = row_info["birth"]["normalized"]

        cells_payload.append(
            {
                "cell_id": page.cell_id(cell),
                "table": cell.table,
                "row": cell.row,
                "col": cell.col,
                "box": [round(v) for v in cell.box],
                "polygon": [[round(x), round(y)] for x, y in cell.polygon],
                "flags": sorted(set(list(cell.flags) + row_info["flags"])),
                "reading": reading_text,
                "normalized": reading_norm,
                "confidence": reading_conf,
            }
        )

    # Compute table, column, and row bounding boxes from the 189 cells for SVG overlay layers.
    table_box = [
        min(c["box"][0] for c in cells_payload),
        min(c["box"][1] for c in cells_payload),
        max(c["box"][2] for c in cells_payload),
        max(c["box"][3] for c in cells_payload),
    ]
    col_boxes = []
    for col_idx in range(7):
        col_cells = [c for c in cells_payload if c["col"] == col_idx]
        col_boxes.append(
            {
                "col": col_idx,
                "box": [
                    min(c["box"][0] for c in col_cells),
                    min(c["box"][1] for c in col_cells),
                    max(c["box"][2] for c in col_cells),
                    max(c["box"][3] for c in col_cells),
                ],
            }
        )
    row_boxes = []
    for row_idx in range(27):
        r_cells = [c for c in cells_payload if c["row"] == row_idx]
        row_boxes.append(
            {
                "row": row_idx,
                "box": [
                    min(c["box"][0] for c in r_cells),
                    min(c["box"][1] for c in r_cells),
                    max(c["box"][2] for c in r_cells),
                    max(c["box"][3] for c in r_cells),
                ],
            }
        )

    # Curated handwriting gallery: select rich non-empty name + birth crops across rows.
    gallery_items: list[dict[str, Any]] = []
    for r in rows_payload:
        if r["name"]["raw"] and r["name"]["crop"] and len(gallery_items) < 12:
            gallery_items.append(
                {
                    "id": f"{r['record_id']}-name",
                    "kind": "name",
                    "row_number": r["row_number"],
                    "crop": r["name"]["crop"],
                    "text": r["name"]["raw"],
                    "confidence": r["name"]["confidence"],
                    "flags": r["flags"],
                }
            )
        if r["birth"]["raw"] and r["birth"]["crop"] and r["row_number"] in (2, 5, 8, 12, 15, 17, 20, 24):
            gallery_items.append(
                {
                    "id": f"{r['record_id']}-birth",
                    "kind": "date",
                    "row_number": r["row_number"],
                    "crop": r["birth"]["crop"],
                    "text": r["birth"]["raw"],
                    "normalized": r["birth"]["normalized"],
                    "confidence": r["birth"]["confidence"],
                    "flags": r["flags"],
                }
            )

    row24 = rows_payload[23]
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "library_version": importlib.metadata.version("htr-tables"),
        "library_commit": LIBRARY_COMMIT[:12],
        "document_id": DOCUMENT_ID,
        "page_id": PAGE_ID,
        "credit": {
            "rotemansarkivet": CREDIT_ROTEMAN,
            "dare": CREDIT_DARE,
            "disclaimer": DISCLAIMER,
            "license": "Apache-2.0",
        },
        "image": {
            "src": f"/projects/htr-tables/images/{PAGE_ID}.jpg",
            "width": img_w,
            "height": img_h,
            "sha256": sha256,
        },
        "geometry": {
            "table_box": table_box,
            "columns": col_boxes,
            "rows": row_boxes,
        },
        "cells": cells_payload,
        "rows": rows_payload,
        "gallery": gallery_items,
        "challenge": {
            "record_id": row24["record_id"],
            "row_number": 24,
            "crop": row24["birth"]["crop"],
            "box": row24["birth"]["box"],
            "options": ["29", "27"],
            "swedish_lion": {
                "text": row24["birth"]["raw"],
                "normalized": row24["birth"]["normalized"],
                "confidence": row24["birth"]["confidence"],
                "model": row24["birth"]["model"],
            },
            "assistant": {
                "text": row24["birth"]["assistant_comparison"],
            },
        },
        "pipeline_samples": {
            "cell_count": len(cells_payload),
            "row_count": len(rows_payload),
            "jsonl_preview": sample_jsonl,
            "page_xml_preview": sample_xml,
            "date_norm_example": {
                "input": "1850 Juni 29",
                "normalized": ht.normalize_date("1850 Juni 29", "year month day").normalized_date,
                "status": ht.normalize_date("1850 Juni 29", "year month day").status,
            },
            "redaction": {
                "before_src": "/projects/htr-tables/images/redacted_before.jpg",
                "after_src": "/projects/htr-tables/images/redacted_after.jpg",
                "redacted_cells": sum("redacted" in c.flags for c in redacted_page.cells),
                "sample_cell": {
                    "cell_id": redacted_row24["cell_id"],
                    "row_index": redacted_row24["row_index"],
                    "col_index": redacted_row24["col_index"],
                    "flags": redacted_row24["flags"],
                    "readings": redacted_row24["readings"],
                },
            },
        },
        "figures": figures_meta,
        "evaluation": {
            "finnish_cascade": [
                {"key": "given_cells", "pct": 64.1, "n": 4063},
                {"key": "auto_seg", "pct": 59.3, "n": 4063},
                {"key": "right_person_var", "pct": 51.8, "n": 4063},
            ],
            "swedish_dare": [
                {"key": "plain", "pct": 78.0, "n": 1775},
                {"key": "calendar_guided", "pct": 86.8, "n": 1775},
            ],
        },
    }

    (data_out / "demo.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--htr-repo",
        type=Path,
        default=Path(r"C:\Users\46762\VSCODE\htrflow-research\htr-tables"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "frontend" / "public" / "projects" / "htr-tables",
    )
    args = parser.parse_args()
    payload = generate(args.htr_repo, args.out)
    print(
        f"Generated {args.out}: {len(payload['cells'])} cells, {len(payload['rows'])} rows, "
        f"{len(payload['gallery'])} gallery items, {len(payload['figures'])} public figures."
    )


if __name__ == "__main__":
    main()
