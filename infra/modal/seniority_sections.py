"""Train the section-aware encoders of Sprint 3.12 on one L4 (research only).

    modal run infra/modal/seniority_sections.py --data <sections.json> --out <scores.json> [--keep attention-s1]

`data` holds CC0 ads only, redacted and with names removed. Scores come back; the weights of --keep are
written to a private volume, from which `modal volume get` fetches them.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[2] if modal.is_local() else Path("/")
RATE = 0.80 + 2 * 0.0473 + 16 * 0.008

app = modal.App("jobbricks-seniority")
models = modal.Volume.from_name("jobbricks-seniority-models", create_if_missing=True)
image = (modal.Image.debian_slim(python_version="3.12").pip_install("torch==2.8.0", "transformers==5.6.2", "pandas", "accelerate", "scikit-learn")
         .env({"HF_HOME": "/models", "TOKENIZERS_PARALLELISM": "false"})
         .add_local_file(ROOT / "platform/silver/job_assistant/seniority_sections.py", "/root/seniority_sections_model.py"))


@app.function(gpu="L4", cpu=2, memory=16384, timeout=2400, retries=0, max_containers=1, image=image, volumes={"/models": models})
def run(data: str, only: list[str], keep: str) -> dict:
    import io

    import pandas as pd
    import torch
    from seniority_sections_model import plan, predict, train

    rows = pd.read_json(io.StringIO(data), dtype={"id": str, "org": str})
    out: dict = {"ids": rows[rows.part != "silver"].id.tolist(), "runs": {}}
    for name, cfg in plan().items():
        if only and name not in only:
            continue
        model, tok, seconds = train(cfg, rows)
        p, z = predict(model, tok, rows[rows.part != "silver"].reset_index(drop=True), "cuda")
        out["runs"][name] = {"seconds": seconds, "p": p.round(4).tolist(), "z": z.round(3).tolist() if name.endswith("s1") else None}
        if name == keep:
            torch.save({"cfg": cfg, "state": {k: v.half() if v.is_floating_point() else v for k, v in model.state_dict().items()}}, "/models/kept.pt")
            models.commit()
        del model
        torch.cuda.empty_cache()
        print(name, seconds, flush=True)
    return out


@app.local_entrypoint()
def main(data: str, out: str, only: str = "", keep: str = "") -> None:
    start = time.monotonic()
    found = run.remote(Path(data).read_text(encoding="utf-8"), only.split(",") if only else [], keep)
    minutes = (time.monotonic() - start) / 60
    Path(out).write_text(json.dumps(found), encoding="utf-8")
    print(json.dumps({"runs": len(found["runs"]), "minutes": round(minutes, 1), "usd_at_most": round(minutes / 60 * RATE, 2)}))
