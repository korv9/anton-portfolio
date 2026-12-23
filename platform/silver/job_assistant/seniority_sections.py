"""Section-aware encoder for the level of a job ad (Sprint 3.12, research only; no pipeline step runs it).

One shared encoder reads the title, tasks, demands and preferred qualifications apart, and a small head
weighs them. It learns from the labels of the language model step ("silver") and is judged on reviewed ads.
infra/modal/seniority_sections.py runs plan() on a GPU.

Data frame: id, part (silver, dev, test), org, role, s0..s3 (the four sections), text, y (0-3), x0..xn (features).
"""
from __future__ import annotations

import time

import numpy as np
import torch
from torch import nn

MODEL, REVISION = "jhu-clsp/mmBERT-small", "abc32620dd4f6ab06f5fbe905dc25f310618e09f"
CLASSES = ("junior", "mid", "senior", "unspecified")
PARTS = ("s0", "s1", "s2", "s3")
LENGTHS = (32, 192, 256, 96)


def plan() -> dict[str, dict]:
    base = {"pool": "attention", "features": False, "ordinal": False, "contrast": 0.0, "seed": 1}
    out = {"concat": {**base, "pool": "concat"}, "mean": {**base, "pool": "mean"}, "attention": base,
           "attention+features": {**base, "features": True}, "attention+ordinal": {**base, "ordinal": True},
           "attention+contrast": {**base, "contrast": 0.3}}
    return {f"{k}-s{s}": {**v, "seed": s} for s in (1, 2) for k, v in out.items()}


class SectionModel(nn.Module):
    def __init__(self, cfg: dict, n_features: int):
        super().__init__()
        from transformers import AutoModel

        self.cfg = cfg
        self.encoder = AutoModel.from_pretrained(MODEL, revision=REVISION)
        d = self.encoder.config.hidden_size
        self.kind = nn.Parameter(torch.zeros(len(PARTS), d))  # which section a vector comes from
        self.gate = nn.Sequential(nn.Linear(d, 128), nn.Tanh(), nn.Linear(128, 1))
        self.drop = nn.Dropout(0.1)
        extra = n_features if cfg["features"] else 0
        self.head = nn.Linear(d + extra, 3 if cfg["ordinal"] else 4)

    def pooled(self, enc) -> torch.Tensor:
        h = self.encoder(input_ids=enc["input_ids"], attention_mask=enc["attention_mask"]).last_hidden_state
        m = enc["attention_mask"].unsqueeze(-1).to(h.dtype)
        return (h * m).sum(1) / m.sum(1).clamp(min=1)

    def represent(self, batch: list, present: torch.Tensor) -> torch.Tensor:
        if self.cfg["pool"] == "concat":
            return self.pooled(batch[0])
        v = torch.stack([self.pooled(b) for b in batch], 1) + self.kind
        if self.cfg["pool"] == "mean":
            w = present.float()
        else:
            w = self.gate(v).squeeze(-1).float().masked_fill(~present, -1e4).softmax(-1)
        w = (w / w.sum(1, keepdim=True)).to(v.dtype)
        return (v * w.unsqueeze(-1)).sum(1)

    def forward(self, batch: list, present: torch.Tensor, x: torch.Tensor):
        z = self.represent(batch, present)
        return self.head(torch.cat([self.drop(z), x.to(z.dtype)], 1) if self.cfg["features"] else self.drop(z)), z


def probabilities(logits: torch.Tensor, ordinal: bool) -> torch.Tensor:
    """Rows over CLASSES. Ordinal logits are: has evidence, above junior, above mid; the order is enforced."""
    if not ordinal:
        return logits.float().softmax(-1)
    g, a, b = logits.float().sigmoid().unbind(-1)
    b = torch.minimum(a, b)
    return torch.stack([g * (1 - a), g * (a - b), g * b, 1 - g], 1)


def loss_of(logits, z, y, role, cfg):
    if cfg["ordinal"]:
        known = (y < 3).float()
        bce = nn.functional.binary_cross_entropy_with_logits
        t = torch.stack([known, (y >= 1).float() * known, (y == 2).float()], 1)
        w = torch.stack([torch.ones_like(known), known, known], 1)
        loss = bce(logits.float(), t, weight=w, reduction="sum") / w.sum()
    else:
        loss = nn.functional.cross_entropy(logits.float(), y, label_smoothing=0.05)
    if cfg["contrast"]:
        # Pull ads of one level together. An ad of the same occupation at another level counts three
        # times among the negatives, because the plain encoder sorts ads by occupation.
        e = nn.functional.normalize(z.float(), dim=1)
        s = e @ e.T / 0.1
        other = ~torch.eye(len(y), dtype=torch.bool, device=y.device)
        same = (y[:, None] == y) & (y[:, None] < 3) & other
        hard = (role[:, None] == role) & (y[:, None] != y)
        s = s + torch.where(hard, 1.0986, 0.0)
        logp = s - torch.logsumexp(s.masked_fill(~other, -1e4), 1, keepdim=True)
        has = same.any(1)
        if has.any():
            loss = loss + cfg["contrast"] * -((logp * same).sum(1)[has] / same.sum(1)[has]).mean()
    return loss


def tokenised(tok, rows, pool: str, device):
    if pool == "concat":
        return [tok(rows["text"].tolist(), truncation=True, max_length=sum(LENGTHS), padding=True, return_tensors="pt").to(device)]
    return [tok([t or "-" for t in rows[c]], truncation=True, max_length=n, padding=True, return_tensors="pt").to(device) for c, n in zip(PARTS, LENGTHS, strict=True)]


def inputs(tok, rows, pool, device):
    xs = [c for c in rows.columns if c.startswith("x")]
    present = torch.tensor(np.stack([rows[c].str.len().to_numpy() > 0 for c in PARTS], 1), device=device)
    return tokenised(tok, rows, pool, device), present, torch.tensor(rows[xs].to_numpy("float32"), device=device)


def predict(model, tok, rows, device, size: int = 32) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    ps, zs = [], []
    with torch.inference_mode(), torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
        for i in range(0, len(rows), size):
            logits, z = model(*inputs(tok, rows.iloc[i:i + size], model.cfg["pool"], device))
            ps.append(probabilities(logits, model.cfg["ordinal"]).cpu())
            zs.append(z.float().cpu())
    return torch.cat(ps).numpy(), torch.cat(zs).numpy()


def train(cfg: dict, data, device: str = "cuda", epochs: int = 4, size: int = 24, lr: float = 5e-5):
    from transformers import AutoTokenizer, get_linear_schedule_with_warmup

    torch.manual_seed(cfg["seed"])
    rng = np.random.default_rng(cfg["seed"])
    tok = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    rows = data[data.part == "silver"].reset_index(drop=True)
    model = SectionModel(cfg, sum(c.startswith("x") for c in data.columns)).to(device)
    head = [p for n, p in model.named_parameters() if not n.startswith("encoder")]
    opt = torch.optim.AdamW([{"params": model.encoder.parameters(), "lr": lr}, {"params": head, "lr": 1e-3}], weight_decay=0.01)
    steps = epochs * (len(rows) // size)
    plan_lr = get_linear_schedule_with_warmup(opt, steps // 10, steps)
    roles = {r: i for i, r in enumerate(sorted(rows.role.astype(str).unique()))}
    start = time.perf_counter()
    for _ in range(epochs):
        model.train()
        order = rng.permutation(len(rows))
        for i in range(0, len(order) - size + 1, size):
            b = rows.iloc[order[i:i + size]]
            y = torch.tensor(b.y.to_numpy(), device=device)
            role = torch.tensor([roles[str(r)] for r in b.role], device=device)
            with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
                logits, z = model(*inputs(tok, b, cfg["pool"], device))
            loss = loss_of(logits, z, y, role, cfg)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            plan_lr.step()
            opt.zero_grad(set_to_none=True)
    return model, tok, round(time.perf_counter() - start, 1)
