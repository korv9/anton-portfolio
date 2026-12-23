"""Runs the seniority experiments on a Modal GPU, inside a fixed budget. No endpoint, no schedule.

    modal run infra/modal/seniority.py --data train.parquet --only smoke
    modal run infra/modal/seniority.py --data train.parquet --budget 5

All ML code is platform/silver/job_assistant/seniority_training.py; this file gives it a GPU, a model
cache and a volume. Results stay on the volume seniority-runs, so a second call skips finished runs:
    modal volume get seniority-runs / tmp/runs
"""
import json
import time
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[2] if modal.is_local() else Path("/")
CODE = "platform/silver/job_assistant/seniority_training.py"
# USD an hour, modal billing rates 2026-12-23: the GPU, two cores and 12 GiB of memory.
RATE = {"L4": 0.74, "T4": 0.54}
OVERHEAD = 2 * 0.0473 + 12 * 0.008

app = modal.App("seniority-experiments")
models = modal.Volume.from_name("seniority-models", create_if_missing=True)
runs = modal.Volume.from_name("seniority-runs", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("torch==2.5.1", "transformers==5.6.2", "sentence-transformers==5.4.1", "setfit==1.2.0", "peft", "accelerate",
                 "datasets", "pandas", "pyarrow", "scikit-learn", "safetensors")
    .env({"HF_HOME": "/models", "TOKENIZERS_PARALLELISM": "false"})
    .add_local_file(ROOT / CODE, "/root/seniority_training.py")
)
common = dict(image=image, volumes={"/models": models, "/runs": runs}, cpu=2, memory=12288, max_containers=1, retries=0)


@app.function(image=image, volumes={"/models": models}, timeout=900)
def download() -> None:
    """Weights are fetched without a GPU."""
    from huggingface_hub import snapshot_download

    import seniority_training as t

    for name, revision in t.REVISIONS.items():
        snapshot_download(name, revision=revision, ignore_patterns=["onnx/*", "openvino/*", "*.bin"])
    models.commit()


def _work(names: list[str], data: bytes, seconds: float) -> list[dict]:
    import seniority_training as t

    path = Path("/tmp/train.parquet")
    path.write_bytes(data)
    start, out = time.monotonic(), []
    for name in names or [n for n in t.plan() if n != "smoke"]:
        # The slowest run seen takes a few minutes: never start one that could pass the limit.
        if time.monotonic() - start > seconds - 300:
            break
        out.append(t.run(name, path, Path("/runs")))
        runs.commit()
        print(json.dumps({k: v for k, v in out[-1].items() if k != "epochs"}), flush=True)
    return out


@app.function(gpu="L4", timeout=3600, **common)
def on_l4(names: list[str], data: bytes, seconds: float) -> list[dict]:
    return _work(names, data, seconds)


@app.function(gpu="L4", timeout=600, **common)
def throughput_l4(data: bytes) -> dict:
    return _throughput(data)


@app.function(gpu="T4", timeout=600, **common)
def throughput_t4(data: bytes) -> dict:
    return _throughput(data)


def _throughput(data: bytes) -> dict:
    """Ads embedded a second by each encoder on this GPU."""
    import io

    import pandas as pd
    import torch
    from sentence_transformers import SentenceTransformer

    import seniority_training as t

    texts = ["query: " + x for x in pd.read_parquet(io.BytesIO(data)).text.tolist()[:512]]
    out: dict = {"gpu": torch.cuda.get_device_name()}
    for name, revision in t.REVISIONS.items():
        model = SentenceTransformer(name, revision=revision, device="cuda").half()
        model.encode(texts[:32])
        start = time.perf_counter()
        model.encode(texts, batch_size=32)
        out[name] = round(len(texts) / (time.perf_counter() - start), 1)
    return out


@app.local_entrypoint()
def main(data: str, only: str = "", budget: float = 5.0, bench: bool = False) -> None:
    payload = Path(data).read_bytes()
    download.remote()
    if bench:
        print(json.dumps([throughput_l4.remote(payload), throughput_t4.remote(payload)]))
        return
    names = only.split(",") if only else []
    seconds = min(3500.0, budget / (RATE["L4"] + OVERHEAD) * 3600)
    start = time.monotonic()
    done = on_l4.remote(names, payload, seconds)
    hours = (time.monotonic() - start) / 3600
    print(f"{len(done)} finished runs; at most ${hours * (RATE['L4'] + OVERHEAD):.2f} for {hours * 60:.1f} minutes")
