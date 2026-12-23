"""Evidence extraction with the pipeline's own language model on a rented GPU (Sprint 3.12, research only).

    modal run infra/modal/seniority_llm.py --data <work.json> --out <answers.jsonl> --budget 2.5

`data` is {"ids": [...], "jobs": [{name, system, schema, max_tokens, texts}]}, prepared locally with the
prompts of helpers/seniority_evidence.py and seniority.py. It may hold CC0 ads only: redacted, with names
removed. It is sent as an argument and never stored on a volume. The open weights are the model that
Workers AI runs, so a prompt can be compared on hundreds of ads without using the pipeline's daily budget.
The app stops when it is done.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

MODEL, REVISION = "google/gemma-4-26B-A4B-it", "4d7ae4984b7db7de8f8457170b3f1a419ee76d52"
RATE = 2.50 + 4 * 0.0473 + 64 * 0.008  # USD an hour: A100 80 GB, 4 cores, 64 GB

app = modal.App("jobbricks-seniority")
models = modal.Volume.from_name("jobbricks-seniority-models", create_if_missing=True)
image = (modal.Image.debian_slim(python_version="3.12").pip_install("vllm==0.35.0", "pandas", "pyarrow")
         .env({"HF_HOME": "/models"}))
common = dict(image=image, volumes={"/models": models}, retries=0, max_containers=1)


@app.function(timeout=1800, cpu=4, memory=8192, **common)
def download() -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(MODEL, revision=REVISION)
    models.commit()


@app.function(gpu="A100-80GB", cpu=4, memory=65536, timeout=2400, **common)
def answer(jobs: list[dict]) -> dict:
    """Every answer is returned as the model gave it."""
    from vllm import LLM, SamplingParams
    from vllm.sampling_params import StructuredOutputsParams

    start = time.perf_counter()
    llm = LLM(MODEL, revision=REVISION, dtype="bfloat16", max_model_len=4096, gpu_memory_utilization=0.92, limit_mm_per_prompt={"image": 0})
    out: dict = {"load_seconds": round(time.perf_counter() - start), "answers": {}, "seconds": {}, "tokens": {}}
    for job in jobs:
        start = time.perf_counter()
        extra = {"structured_outputs": StructuredOutputsParams(json=job["schema"])} if job["schema"] else {}
        found = llm.chat([[{"role": "system", "content": job["system"]}, {"role": "user", "content": t}] for t in job["texts"]],
                         SamplingParams(temperature=0, max_tokens=job["max_tokens"], **extra), use_tqdm=False,
                         chat_template_kwargs={"enable_thinking": False})
        out["answers"][job["name"]] = [f.outputs[0].text for f in found]
        out["tokens"][job["name"]] = [sum(len(f.prompt_token_ids) for f in found), sum(len(f.outputs[0].token_ids) for f in found)]
        out["seconds"][job["name"]] = round(time.perf_counter() - start)
    return out


@app.local_entrypoint()
def main(data: str, out: str, budget: float = 2.5) -> None:
    if 2400 / 3600 * RATE > budget:
        raise SystemExit(f"one run may cost ${2400 / 3600 * RATE:.2f}, over the budget")
    work = json.loads(Path(data).read_text(encoding="utf-8"))
    download.remote()
    start = time.monotonic()
    found = answer.remote(work["jobs"])
    minutes = (time.monotonic() - start) / 60
    with Path(out).open("w", encoding="utf-8", newline="\n") as f:
        for i, row in enumerate(work["ids"]):
            f.write(json.dumps({"id": row, **{k: v[i] for k, v in found["answers"].items()}}, ensure_ascii=False) + "\n")
    print(json.dumps({"ads": len(work["ids"]), "minutes": round(minutes, 1), "usd_at_most": round(minutes / 60 * RATE, 2),
                      **{k: found[k] for k in ("load_seconds", "seconds", "tokens")}}))
