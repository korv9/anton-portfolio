"""Transfer learning for the seniority benchmark: SetFit, partial, full and LoRA fine-tuning.

    python platform/silver/job_assistant/seniority_training.py --data train.parquet --out runs --only smoke

Plain PyTorch, so it runs on any machine; infra/modal/seniority.py only gives it a GPU. train.parquet
has text (masked), label, org and part (train, or val: other employers, for early stopping). The
reviewed ads are not in it: the trained weights are scored against them locally.

A finished run leaves <run>.json (what was measured) and <run>.safetensors (the tensors that changed,
half precision, and the linear head). A run whose json exists is skipped, and an interrupted
fine-tuning continues after its last whole epoch.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd

LEVELS = ("junior", "mid", "senior")
SMALL, BASE = "intfloat/multilingual-e5-small", "intfloat/multilingual-e5-base"
REVISIONS = {SMALL: "614241f622f53c4eeff9890bdc4f31cfecc418b3", BASE: "d128750597153bb5987e10b1c3493a34e5a4502a"}
MAX_LEN, BATCH, EPOCHS, PATIENCE = 512, 16, 6, 2


def plan() -> dict[str, dict]:
    """run name: configuration. per_class None is every training ad."""
    runs = {"smoke": dict(method="full", model=SMALL, per_class=16, seed=1, epochs=1)}
    for seed in (1, 2, 3):
        for n in (16, 32, 64, 128):
            runs[f"setfit-small-{n}-s{seed}"] = dict(method="setfit", model=SMALL, per_class=n, seed=seed)
        for method in ("head", "partial", "full"):
            runs[f"{method}-small-all-s{seed}"] = dict(method=method, model=SMALL, per_class=None, seed=seed)
        for n in (32, 128):
            runs[f"full-small-{n}-s{seed}"] = dict(method="full", model=SMALL, per_class=n, seed=seed)
    for seed in (1, 2):
        for method in ("full", "lora"):
            runs[f"{method}-base-all-s{seed}"] = dict(method=method, model=BASE, per_class=None, seed=seed)
    return runs


def subset(frame: pd.DataFrame, per_class: int | None, seed: int) -> pd.DataFrame:
    """The same ads for every method at a given size and seed."""
    if per_class is None:
        return frame
    return pd.concat([g.sample(min(len(g), per_class), random_state=seed) for _, g in frame.groupby("label")])


def pooled(encoder, batch):
    out = encoder(**batch).last_hidden_state
    m = batch["attention_mask"].unsqueeze(-1).to(out.dtype)
    return (out * m).sum(1) / m.sum(1)


def batches(tok, texts: list[str], size: int, device: str):
    for i in range(0, len(texts), size):
        yield tok(["query: " + t for t in texts[i:i + size]], truncation=True, max_length=MAX_LEN, padding=True, return_tensors="pt").to(device)


def macro_f1(truth: np.ndarray, pred: np.ndarray) -> float:
    return float(np.mean([2 * ((truth == c) & (pred == c)).sum() / max(1, (truth == c).sum() + (pred == c).sum()) for c in range(3)]))


def run_setfit(cfg: dict, train: pd.DataFrame, device: str):
    from datasets import Dataset
    from setfit import SetFitModel, Trainer, TrainingArguments

    model = SetFitModel.from_pretrained(cfg["model"], revision=REVISIONS[cfg["model"]], labels=list(LEVELS), device=device)
    body = model.model_body
    body.max_seq_length = MAX_LEN
    for name, p in body.named_parameters():
        p.requires_grad = "word_embeddings" not in name
    data = Dataset.from_dict({"text": ["query: " + t for t in train.text], "label": [LEVELS.index(x) for x in train.label]})
    args = TrainingArguments(batch_size=BATCH, num_iterations=10, num_epochs=1, seed=cfg["seed"], use_amp=True, report_to="none",
                             save_strategy="no", logging_steps=20, output_dir="/tmp/setfit")
    trainer = Trainer(model=model, args=args, train_dataset=data)
    trainer.train()
    head = model.model_head
    rows = [list(head.classes_).index(c) for c in range(3)]
    return body[0].auto_model, head.coef_[rows], head.intercept_[rows], {"epochs": [], "normalised": True}


def run_fine_tuning(cfg: dict, train: pd.DataFrame, val: pd.DataFrame, device: str, state: Path):
    import torch
    from transformers import AutoModel, AutoTokenizer, get_linear_schedule_with_warmup

    name = cfg["model"]
    tok = AutoTokenizer.from_pretrained(name, revision=REVISIONS[name])
    enc = AutoModel.from_pretrained(name, revision=REVISIONS[name]).float()
    layers = enc.config.num_hidden_layers
    keep = {"head": lambda n: False, "partial": lambda n: any(f"layer.{i}." in n for i in range(layers - 4, layers)),
            "full": lambda n: "word_embeddings" not in n, "lora": lambda n: False}[cfg["method"]]
    for n, p in enc.named_parameters():
        p.requires_grad = keep(n)
    if cfg["method"] == "lora":
        from peft import LoraConfig, get_peft_model
        enc = get_peft_model(enc, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.1, target_modules=["query", "value"]))
    enc = enc.to(device)
    head = torch.nn.Linear(enc.config.hidden_size, 3).to(device)
    y = torch.tensor([LEVELS.index(x) for x in train.label])
    yv = np.array([LEVELS.index(x) for x in val.label])
    texts, vt = train.text.tolist(), val.text.tolist()
    count = torch.bincount(y, minlength=3).float()
    loss_of = torch.nn.CrossEntropyLoss(weight=(len(y) / (3 * count)).to(device))
    body = [p for p in enc.parameters() if p.requires_grad]
    opt = torch.optim.AdamW([{"params": body, "lr": 2e-4 if cfg["method"] == "lora" else 2e-5},
                             {"params": head.parameters(), "lr": 1e-3}], weight_decay=0.01)
    epochs = cfg.get("epochs", EPOCHS)
    steps = epochs * -(-len(y) // BATCH)
    sched = get_linear_schedule_with_warmup(opt, steps // 10, steps)
    amp = torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda" and torch.cuda.is_bf16_supported())
    log, best, best_state, start = [], -1.0, None, 0
    trained = lambda: {k: v.detach().cpu().clone() for k, v in enc.named_parameters() if v.requires_grad}  # noqa: E731
    if state.exists():
        ck = torch.load(state, weights_only=True)
        enc.load_state_dict(ck["body"], strict=False)
        head.load_state_dict(ck["head"])
        opt.load_state_dict(ck["opt"])
        sched.load_state_dict(ck["sched"])
        log, best, best_state, start = ck["log"], ck["best"], ck["best_state"], ck["epoch"]
    for epoch in range(start, epochs):
        if len(log) - 1 - int(np.argmax([e["val_macro_f1"] for e in log] or [0])) >= PATIENCE:
            break
        enc.train()
        order = np.random.default_rng(cfg["seed"] * 100 + epoch).permutation(len(y))
        total = 0.0
        for j, enc_batch in enumerate(batches(tok, [texts[i] for i in order], BATCH, device)):
            with amp:
                loss = loss_of(head(pooled(enc, enc_batch)).float(), y[order[j * BATCH:(j + 1) * BATCH]].to(device))
            loss.backward()
            torch.nn.utils.clip_grad_norm_([*body, *head.parameters()], 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item()
        enc.eval()
        with torch.inference_mode(), amp:
            logits = torch.cat([head(pooled(enc, b)).float().cpu() for b in batches(tok, vt, 32, device)])
        f1 = macro_f1(yv, logits.argmax(1).numpy())
        log.append({"epoch": epoch + 1, "train_loss": round(total / (j + 1), 4), "val_macro_f1": round(f1, 4),
                    "val_loss": round(float(torch.nn.functional.cross_entropy(logits, torch.tensor(yv))), 4)})
        print(log[-1], flush=True)
        if f1 > best:
            best, best_state = f1, {"body": trained(), "head": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()}}
        torch.save({"body": trained(), "head": head.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "log": log,
                    "best": best, "best_state": best_state, "epoch": epoch + 1}, state)
    enc.load_state_dict(best_state["body"], strict=False)
    head.load_state_dict(best_state["head"])
    if cfg["method"] == "lora":
        enc = enc.merge_and_unload()
    return enc, head.weight.detach().cpu().numpy(), head.bias.detach().cpu().numpy(), {"epochs": log, "normalised": False}


def run(name: str, data: Path, out: Path) -> dict:
    import torch
    from safetensors.torch import save_file
    from transformers import AutoModel

    done = out / f"{name}.json"
    if done.exists():
        return json.loads(done.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    cfg = plan()[name]
    random.seed(cfg["seed"])
    np.random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    frame = pd.read_parquet(data)
    train, val = subset(frame[frame.part == "train"], cfg["per_class"], cfg["seed"]), frame[frame.part == "val"]
    start, state = time.perf_counter(), out / f"{name}.ckpt"
    if cfg["method"] == "setfit":
        enc, w, b, extra = run_setfit(cfg, train, device)
    else:
        enc, w, b, extra = run_fine_tuning(cfg, train, val, device, state)
    seconds = time.perf_counter() - start
    old = AutoModel.from_pretrained(cfg["model"], revision=REVISIONS[cfg["model"]]).state_dict()
    changed = {k: v.detach().cpu().half().contiguous().clone() for k, v in enc.state_dict().items()
               if k in old and not torch.equal(v.detach().cpu().float(), old[k].float())}
    save_file({**changed, "head.weight": torch.tensor(np.asarray(w), dtype=torch.float32), "head.bias": torch.tensor(np.asarray(b), dtype=torch.float32)},
              out / f"{name}.safetensors")
    result = {"run": name, **cfg, "revision": REVISIONS[cfg["model"]], "train_ads": len(train), "seconds": round(seconds, 1),
              "gpu": torch.cuda.get_device_name() if device == "cuda" else None,
              "peak_gpu_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2) if device == "cuda" else None,
              "changed_tensors": len(changed), **extra}
    done.write_text(json.dumps(result, indent=1), encoding="utf-8")
    state.unlink(missing_ok=True)
    return result


def score(name: str, runs: Path, texts: list[str], device: str = "cpu", size: int = 32) -> np.ndarray:
    """P(level) for texts from a finished run."""
    import torch
    from safetensors.torch import load_file
    from transformers import AutoModel, AutoTokenizer

    meta = json.loads((runs / f"{name}.json").read_text(encoding="utf-8"))
    weights = {k: v.float() for k, v in load_file(runs / f"{name}.safetensors").items()}
    w, b = weights.pop("head.weight"), weights.pop("head.bias")
    enc = AutoModel.from_pretrained(meta["model"], revision=meta["revision"]).float()
    enc.load_state_dict(weights, strict=False)
    enc = enc.to(device).eval()
    tok = AutoTokenizer.from_pretrained(meta["model"], revision=meta["revision"])
    order = np.argsort([len(t) for t in texts])
    with torch.inference_mode():
        x = torch.cat([pooled(enc, q).cpu() for q in batches(tok, [texts[i] for i in order], size, device)])
    if meta["normalised"]:
        x = torch.nn.functional.normalize(x)
    p = (x @ w.T + b).softmax(1).numpy()
    out = np.empty_like(p)
    out[order] = p
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", nargs="+", default=[n for n in plan() if n != "smoke"])
    args = ap.parse_args()
    for name in args.only:
        r = run(name, args.data, args.out)
        print(name, r["seconds"], "s", r["peak_gpu_gb"], "GB")


if __name__ == "__main__":
    main()
