"""Train and evaluate the combined seniority judgement of Sprint 3.12 (research; no pipeline step runs it).

    python platform/silver/job_assistant/seniority_semantic.py evaluate --dev <dev.jsonl> --test <test.jsonl> --out <results.json>
    python platform/silver/job_assistant/seniority_semantic.py fit --dev <dev.jsonl> --test <test.jsonl> --out platform/helpers/seniority_weights.json

One JSON object per reviewed ad: id, org, level (junior, mid, senior or null), rule, reason, direct, and answer
(read_answer's dict or null). No ad text is needed. Settings and thresholds come from cross-validation on dev
with whole employers held out; the test ads are scored once, by a model that saw none of their employers.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from helpers.seniority_evidence import CLASSES, PROMPT_VERSION, judge, vector
from helpers.seniority_nlp import cluster_bootstrap, metrics, wilson

TARGET, MIN_ACCEPTED, SEEDS, C = 0.92, 15, 3, 0.3


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def table(rows: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    inputs = [vector(r["rule"], r["reason"], r["direct"], r["answer"]) for r in rows]
    names = list(inputs[0])
    return np.array([[v[n] for n in names] for v in inputs]), np.array([r["level"] or "unspecified" for r in rows]), np.array([r["org"] for r in rows]), names


def train(x: np.ndarray, y: np.ndarray):
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(C=C, max_iter=3000).fit(x, y)


def scores(model, x: np.ndarray) -> np.ndarray:
    return model.predict_proba(x)[:, [list(model.classes_).index(c) for c in CLASSES]]


def out_of_fold(x: np.ndarray, y: np.ndarray, org: np.ndarray) -> np.ndarray:
    from sklearn.model_selection import StratifiedGroupKFold

    p = np.zeros((len(y), len(CLASSES)))
    for seed in range(SEEDS):
        for a, b in StratifiedGroupKFold(5, shuffle=True, random_state=seed).split(x, y, org):
            p[b] += scores(train(x[a], y[a]), x[b]) / SEEDS
    return p


def thresholds(p: np.ndarray, y: np.ndarray) -> dict[str, float]:
    """Per level, the lowest score at which the more certain ads are right TARGET of the time; 2 switches it off."""
    best, out = p[:, :3].argmax(1), {}
    for j, level in enumerate(CLASSES[:3]):
        rows = np.flatnonzero(best == j)
        rows = rows[np.argsort(-p[rows, j], kind="stable")]
        hit = np.cumsum(y[rows] == level)
        ok = [k for k in range(MIN_ACCEPTED - 1, len(rows)) if hit[k] / (k + 1) >= TARGET]
        out[level] = round(float(p[rows[ok[-1]], j]), 4) if ok else 2.0
    return out


def as_json(model, names: list[str], limits: dict[str, float], n: int) -> dict:
    order = [list(model.classes_).index(c) for c in CLASSES]
    return {"version": f"3.12.{n}", "prompt_version": PROMPT_VERSION, "trained_on": n, "labels": "model-reviewed", "thresholds": limits,
            "intercepts": [round(float(model.intercept_[i]), 4) for i in order],
            "weights": [{k: round(float(w), 4) for k, w in zip(names, model.coef_[i], strict=True) if abs(w) >= 5e-5} for i in order]}


def summary(truth: list, pred: list, org: list) -> dict:
    out = metrics(truth, pred)
    for c in out["per_class"].values():
        c["precision_ci"] = wilson(round((c["precision"] or 0) * c["predicted"]), c["predicted"])
    ok = np.array([bool(b) and a == b for a, b in zip(truth, pred, strict=True)])
    said = np.array([b is not None for b in pred])
    out["accepted_precision_ci"] = cluster_bootstrap(org, lambda i: ok[i].sum() / max(1, said[i].sum()), 1000)
    out["junior_senior_mixups"] = sum({a, b} == {"junior", "senior"} for a, b in zip(truth, pred, strict=True))
    return out


def evaluate(dev: list[dict], test: list[dict]) -> dict:
    seen = {r["org"] for r in test}
    dev = [r for r in dev if r["org"] not in seen]  # neither the weights nor the thresholds see a test employer
    x, y, org, names = table(dev)
    limits = thresholds(out_of_fold(x, y, org), y)
    model = as_json(train(x, y), names, limits, len(y))
    pred = [judge(vector(r["rule"], r["reason"], r["direct"], r["answer"]), model) for r in test]
    truth, orgs = [r["level"] for r in test], [r["org"] for r in test]
    return {"trained_on": len(y), "thresholds": limits, "accepted": summary(truth, [p["level"] for p in pred], orgs),
            "forced": summary(truth, [p["best"] if p["best"] != "unspecified" else None for p in pred], orgs)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["evaluate", "fit"])
    ap.add_argument("--dev", type=Path, required=True)
    ap.add_argument("--test", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    dev, test = read(args.dev), read(args.test)
    if args.action == "evaluate":
        found = evaluate(dev, test)
    else:  # every reviewed ad; the thresholds again from held-out employers
        x, y, org, names = table(dev + test)
        found = as_json(train(x, y), names, thresholds(out_of_fold(x, y, org), y), len(y))
    args.out.write_text(json.dumps(found, indent=1, default=float) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in found.items() if k in ("thresholds", "trained_on")}))


if __name__ == "__main__":
    main()
