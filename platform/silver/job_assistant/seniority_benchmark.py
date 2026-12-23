"""Seniority benchmark (Sprint 3.11): which classifier reads the level of an ad the rules cannot?

    python platform/silver/job_assistant/seniority_benchmark.py evaluate --data <frozen dir> --out results.json
    python platform/silver/job_assistant/seniority_benchmark.py shadow --data <frozen dir> --out shadow.json

Research only: no pipeline step runs it and it writes nothing outside --data and --out. The frozen
directory is local, because it holds ad texts:

    pool.parquet        every Data/IT ad with full text, and the level job_roles reads from it (weak labels)
    population.parquet  the site's open vacancies of one release
    sample.parquet      the ads that were reviewed, with their cohort
    labels.parquet      the reviewed reference labels
    gemma.json          Workers AI answers for reviewed ads

Weak labels train, reviewed labels judge. Reviewed employers are never trained on. Thresholds are
chosen on the dev half and used once on the test half.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform as host
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd

from helpers.seniority_nlp import (
    LEVELS, PREPROCESSING_VERSION, assign_split, cluster_bootstrap, focus_text, language, mask, metrics,
    near_duplicates, rule_level, wilson,
)

SEED = 311
HARD_NEGATIVES = Path(__file__).parents[2] / "tests/job_assistant/seniority_hard_negatives.json"
PER_CLASS = 1500
MIN_ACCEPTED = 8
TARGET = 0.90
# model: (revision, prefix, pooling comes from the model's own sentence-transformers config)
ENCODERS = {
    "intfloat/multilingual-e5-small": ("614241f622f53c4eeff9890bdc4f31cfecc418b3", "query: "),
    "intfloat/multilingual-e5-base": ("d128750597153bb5987e10b1c3493a34e5a4502a", "query: "),
    "KBLab/sentence-bert-swedish-cased": ("6b5e83cd29c03729cfdc33d13b1423399b0efb5c", ""),
}
NLI = {
    "alexandrainst/scandi-nli-small": "5c7d1eec144f2342823d829693d19cf5230b32a9",
    "alexandrainst/scandi-nli-large-v2": "6172daba8d0b47341488abdad4e8e375b1d18956",
    "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7": "b5113eb38ab63efdd7f280f8c144ea8b13f978ce",
}
# (the level it speaks for, Swedish, English)
HYPOTHESES = (
    ("junior", "Tjänsten passar en person i början av sin karriär.", "The job suits someone at the start of their career."),
    ("junior", "Arbetsgivaren välkomnar nyexaminerade.", "The employer welcomes new graduates."),
    ("junior", "Kandidaten behöver ingen tidigare arbetslivserfarenhet.", "The candidate needs no previous work experience."),
    ("mid", "Kandidaten ska ha några års erfarenhet av liknande arbete.", "The candidate must have a few years of experience of similar work."),
    ("mid", "Kandidaten förväntas arbeta självständigt.", "The candidate is expected to work independently."),
    ("senior", "Rollen kräver omfattande tidigare yrkeserfarenhet.", "The role requires extensive previous professional experience."),
    ("senior", "Kandidaten förväntas fatta övergripande tekniska beslut.", "The candidate is expected to make overall technical decisions."),
    ("senior", "Kandidaten förväntas handleda andra utvecklare.", "The candidate is expected to mentor other developers."),
)
PROTOTYPES = {
    "junior": ("Vi söker dig som är nyexaminerad och vill lära dig med stöd av en handledare.", "You are early in your career and want to learn; no experience is required and training is provided."),
    "mid": ("Du har arbetat några år i en liknande roll och driver dina uppgifter självständigt.", "You have a few years of professional experience and deliver your work independently."),
    "senior": ("Du har lång och gedigen erfarenhet, tar ansvar för arkitekturen och vägleder kollegor.", "You have extensive experience, own the architecture and technical direction and mentor others."),
}
VIEWS = {
    # Level words are masked everywhere: the weak labels come from them.
    "full": lambda title, text: mask(f"{title}. {text}")[:4000],
    "focus": lambda title, text: mask(focus_text(title, text)),
}


# --- Inference --------------------------------------------------------------------------------
def encode(name: str, texts: list[str], device: str, batch: int = 32) -> np.ndarray:
    from sentence_transformers import SentenceTransformer

    revision, prefix = ENCODERS[name]
    model = SentenceTransformer(name, revision=revision, device=device)
    return np.asarray(model.encode([prefix + t for t in texts], batch_size=batch, normalize_embeddings=True), dtype="float32")


def entailment(name: str, premises: list[str], languages: list[str], device: str, batch: int = 32) -> np.ndarray:
    """P(entailment) per premise and hypothesis; hypotheses follow the ad's language."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(name, revision=NLI[name])
    model = AutoModelForSequenceClassification.from_pretrained(name, revision=NLI[name]).to(device).eval()
    yes = next(i for i, label in model.config.id2label.items() if label.casefold().startswith("entail"))
    pairs = [(p, h[2] if lang == "en" else h[1]) for p, lang in zip(premises, languages, strict=True) for h in HYPOTHESES]
    order = np.argsort([len(p) for p, _ in pairs])
    out = np.zeros(len(pairs), "float32")
    with torch.inference_mode():
        for i in range(0, len(order), batch):
            idx = order[i:i + batch]
            enc = tok([pairs[j][0] for j in idx], [pairs[j][1] for j in idx], truncation="only_first",
                      max_length=min(512, tok.model_max_length), padding=True, return_tensors="pt").to(device)
            out[idx] = model(**enc).logits.float().softmax(-1)[:, yes].cpu().numpy()
    return out.reshape(len(premises), len(HYPOTHESES))


# --- Data -------------------------------------------------------------------------------------
def hard_negatives() -> pd.DataFrame:
    """Cohort D: short synthetic ads written to mislead, before any model had been run."""
    rows = json.loads(HARD_NEGATIVES.read_text(encoding="utf-8"))
    return pd.DataFrame([{"id": f"D{i}", "org": f"synthetic {i}", "title": title, "text": text, "level": level, "cohort": "D",
                          "kind": "synthetic", "lang": language(text)} for i, (_, title, text, level) in enumerate(rows)])


def load(data: Path) -> dict:
    """The reviewed ads with their split, and the weak pool cleaned of everything they could leak."""
    sample = pd.read_parquet(data / "sample.parquet").merge(pd.read_parquet(data / "labels.parquet"), on="id", validate="1:1")
    # Split before the synthetic ads join, so that adding one never moves an employer.
    sample["split"] = assign_split(sample.org, 0.6, SEED)
    sample = pd.concat([sample, hard_negatives().assign(split="test")], ignore_index=True)
    sample["truth"] = sample.level.where(sample.level != "unspecified", None)
    pool = pd.read_parquet(data / "pool.parquet")
    pool = pool[pool.rule.notna()].reset_index(drop=True)
    leak = pool.org.isin(set(sample.org)).to_numpy() | near_duplicates(pool.text.tolist(), sample.text.tolist())
    clean = pool[~leak].reset_index(drop=True)
    # One ad of each near-identical set: reposts would weigh some templates many times.
    clean = clean[~clean.duplicated(subset=["org", "title"])].reset_index(drop=True)
    clean["part"] = np.where(assign_split(clean.org, 0.2, SEED) == "test", "masked_test", "train")
    train = clean[clean.part == "train"]
    train = pd.concat([g.sample(min(len(g), PER_CLASS), random_state=SEED) for _, g in train.groupby("rule")])
    held = clean[clean.part == "masked_test"]
    held = held[~near_duplicates(held.text.tolist(), train.text.tolist())]
    return {"sample": sample, "train": train.reset_index(drop=True), "masked": held.reset_index(drop=True),
            "excluded": int(leak.sum()), "weak_total": len(pool)}


def cached(data: Path, kind: str, name: str, texts: list[str], make) -> np.ndarray:
    """An array per (model, texts, preprocessing); an interrupted run resumes from what is done."""
    key = hashlib.sha256(json.dumps([kind, name, PREPROCESSING_VERSION, texts]).encode()).hexdigest()[:16]
    path = data / "cache" / f"{kind}-{key}.npy"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        np.save(path, make())
    return np.load(path)


def view(frame: pd.DataFrame, name: str) -> list[str]:
    return [VIEWS[name](a, b) for a, b in zip(frame.title, frame.text, strict=True)]


# --- Decisions --------------------------------------------------------------------------------
def decide(scores: np.ndarray, thresholds: dict[str, float]) -> list[str | None]:
    """The best level if it reaches its own threshold, else None."""
    best = scores.argmax(1)
    return [LEVELS[j] if scores[i, j] >= thresholds[LEVELS[j]] else None for i, j in enumerate(best)]


def choose_thresholds(scores: np.ndarray, truth: list[str | None], target: float = TARGET) -> dict[str, float]:
    """Per level, the lowest score at which dev precision reaches the target on MIN_ACCEPTED ads or more.
    A level that never does is switched off (2.0)."""
    best, out = scores.argmax(1), {}
    for j, level in enumerate(LEVELS):
        rows = np.flatnonzero(best == j)
        rows = rows[np.argsort(-scores[rows, j], kind="stable")]
        hit = np.cumsum([truth[i] == level for i in rows])
        ok = [k for k in range(MIN_ACCEPTED - 1, len(rows)) if hit[k] / (k + 1) >= target]
        out[level] = float(scores[rows[ok[-1]], j]) if ok else 2.0
    return out


def linear(x, y, c: float = 1.0, seed: int = SEED):
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(C=c, max_iter=2000, class_weight="balanced", random_state=seed).fit(x, y)


def proba(model, x) -> np.ndarray:
    return model.predict_proba(x)[:, [list(model.classes_).index(level) for level in LEVELS]]


def nli_scores(entail: np.ndarray) -> np.ndarray:
    level_of = np.array([h[0] for h in HYPOTHESES])
    return np.stack([entail[:, level_of == level].max(1) for level in LEVELS], 1)


def calibration(scores: np.ndarray, truth: list[str | None], bins: int = 5) -> dict:
    """How well the winning score matches how often it is right; None in truth counts as wrong."""
    p = scores.max(1)
    hit = np.array([truth[i] == LEVELS[j] for i, j in enumerate(scores.argmax(1))], float)
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    which = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, bins - 1)
    curve = [[float(p[which == b].mean()), float(hit[which == b].mean()), int((which == b).sum())] for b in range(bins) if (which == b).any()]
    return {"brier": float(((p - hit) ** 2).mean()), "ece": float(sum(n * abs(a - b) for a, b, n in curve) / len(p)), "curve": curve}


def summary(truth: list, pred: list, groups: list, intervals: bool = True) -> dict:
    out = metrics(truth, pred)
    for level in LEVELS:
        c = out["per_class"][level]
        c["precision_ci"] = wilson(round((c["precision"] or 0) * c["predicted"]), c["predicted"])
    if not intervals:  # combinations of two methods: the counts and their Wilson intervals are enough
        return out
    t, p = np.array(truth, object), np.array(pred, object)
    out["macro_f1_ci"] = cluster_bootstrap(groups, lambda i: metrics(t[i], p[i])["macro_f1"], 500)
    out["accepted_precision_ci"] = cluster_bootstrap(groups, lambda i: metrics(t[i], p[i])["accepted_precision"], 500)
    return out


# --- Experiments ------------------------------------------------------------------------------
def score_tables(data: Path, d: dict, device: str) -> tuple[dict, dict, dict]:
    """{method: scores} for the reviewed ads and for the masked held-out ads, and training notes."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import make_union

    s, train, masked = d["sample"], d["train"], d["masked"]
    y, reviewed, held, notes = train.rule.to_numpy(), {}, {}, {}
    for v in VIEWS:
        tr, sa, ma = view(train, v), view(s, v), view(masked, v)
        start = time.perf_counter()
        vec = make_union(TfidfVectorizer(ngram_range=(1, 2), min_df=3, max_features=120_000, sublinear_tf=True),
                         TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=5, max_features=120_000, sublinear_tf=True))
        model = linear(vec.fit_transform(tr), y, 2.0)
        notes[f"tfidf+lr/{v}"] = {"train_seconds": round(time.perf_counter() - start, 1)}
        reviewed[f"tfidf+lr/{v}"], held[f"tfidf+lr/{v}"] = proba(model, vec.transform(sa)), proba(model, vec.transform(ma))
        for name in ENCODERS:
            short = name.split("/")[1]
            xt, xs, xm = (cached(data, "emb", name, t, lambda t=t: encode(name, t, device)) for t in (tr, sa, ma))
            start = time.perf_counter()
            model = linear(xt, y, 4.0)
            notes[f"{short}+lr/{v}"] = {"train_seconds": round(time.perf_counter() - start, 1)}
            reviewed[f"{short}+lr/{v}"], held[f"{short}+lr/{v}"] = proba(model, xs), proba(model, xm)
            if v != "focus" or name != "intfloat/multilingual-e5-small":
                continue
            centre = np.stack([xt[y == level].mean(0) for level in LEVELS])
            centre /= np.linalg.norm(centre, axis=1, keepdims=True)
            proto = np.stack([encode(name, list(PROTOTYPES[level]), device).mean(0) for level in LEVELS])
            for tag, x, table in (("s", xs, reviewed), ("m", xm, held)):
                table[f"{short} centroid"] = _softmax(x @ centre.T * 50)
                table[f"{short} prototypes"] = _softmax(x @ proto.T * 50)
                near = np.argsort(-(x @ xt.T), axis=1)[:, :25]
                weight = np.take_along_axis(x @ xt.T, near, 1) ** 20
                table[f"{short} knn25"] = np.stack([(weight * (y[near] == level)).sum(1) / weight.sum(1) for level in LEVELS], 1)
    sub = masked.sample(min(len(masked), 200), random_state=SEED).index
    d["nli_rows"] = sub.to_numpy()
    for name in NLI:
        short = name.split("/")[1]
        raw = cached(data, "nli", name, view(s, "focus"), lambda: entailment(name, view(s, "focus"), s.lang.tolist(), device))
        reviewed[f"{short} zero-shot"] = nli_scores(raw)
        d.setdefault("entail", {})[short] = raw
        m = masked.loc[sub]
        rawm = cached(data, "nli", name, view(m, "focus"), lambda: entailment(name, view(m, "focus"), m.lang.tolist(), device))
        held[f"{short} zero-shot"] = nli_scores(rawm)
    return reviewed, held, notes


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


def evaluate(data: Path, device: str) -> dict:
    d = load(data)
    s, masked = d["sample"], d["masked"]
    reviewed, held, notes = score_tables(data, d, device)
    truth, org = [x if isinstance(x, str) else None for x in s.truth], s.org.to_numpy()  # pandas turns None into NaN
    target = (s.cohort == "C").to_numpy()
    dev, test = target & (s.split == "dev").to_numpy(), target & (s.split == "test").to_numpy()
    rules = [rule_level(a, b)[0] for a, b in zip(s.title, s.text, strict=True)]
    gemma = json.loads((data / "gemma.json").read_text(encoding="utf-8")) if (data / "gemma.json").exists() else {}
    fold = {"graduate": "junior", "junior": "junior", "mid": "mid", "senior": "senior"}
    asked = s.id.isin(gemma).to_numpy()
    ai = [fold.get((gemma.get(i) or {}).get("level")) for i in s.id]

    def pick(rows, values):
        return [values[i] for i in np.flatnonzero(rows)]

    fixed = {"improved rules": rules}
    if asked[test].all() and asked[dev].all():
        fixed["gemma"] = ai
    out: dict = {"methods": {}, "masked": {}, "training": notes}
    preds: dict[str, list] = dict(fixed)
    answers = sum(x is not None for x in pick(test, ai)) if "gemma" in fixed else int(test.sum()) // 2
    for name, sc in reviewed.items():
        th = choose_thresholds(sc[dev], pick(dev, truth))
        preds[name] = decide(sc, th)
        sure = np.argsort(-sc[test].max(1), kind="stable")[:answers]
        right = [pick(test, truth)[i] == LEVELS[sc[test][i].argmax()] for i in sure]
        out["methods"][name] = {"thresholds": th, "precision_at_gemmas_coverage": float(np.mean(right)), "calibration": calibration(sc[test], pick(test, truth)),
                                "forced": metrics(pick(test, truth), decide(sc[test], dict.fromkeys(LEVELS, 0.0)))}
    # Hybrids: a second stage may only speak where the first abstains, or two must agree.
    for a in list(fixed):
        for b in list(reviewed):
            if "+lr/focus" in b or "zero-shot" in b:
                preds[f"{a} -> {b}"] = [x or z for x, z in zip(preds[a], preds[b], strict=True)]
                free = decide(reviewed[b], dict.fromkeys(LEVELS, 0.0))
                preds[f"{a} & {b} agree"] = [x if x and x == z else None for x, z in zip(preds[a], free, strict=True)]
    if "gemma" in fixed:
        preds["improved rules & gemma agree"] = [x if x and x == z else None for x, z in zip(rules, ai, strict=True)]
        preds["improved rules -> gemma"] = [x or z for x, z in zip(rules, ai, strict=True)]
    for name, p in preds.items():
        row = out["methods"].setdefault(name, {})
        row["dev"] = metrics(pick(dev, truth), pick(dev, p))
        row["test"] = summary(pick(test, truth), pick(test, p), org[test], "->" not in name and "&" not in name)
        for cohort in ("A", "D", "E", "G"):
            rows = (s.cohort == cohort).to_numpy()
            row[cohort] = metrics(pick(rows, truth), pick(rows, p))
        row["by"] = {f"{col}={v}": metrics(pick(m, truth), pick(m, p)) for col in ("lang", "kind")
                     for v in sorted(s[col].unique()) if (m := test & (s[col] == v).to_numpy()).sum() >= 10}
    for name, sc in held.items():
        rows = masked.loc[d["nli_rows"]] if "zero-shot" in name else masked
        out["masked"][name] = {**metrics(rows.rule.tolist(), decide(sc, dict.fromkeys(LEVELS, 0.0))),
                               "by_language": {k: metrics(rows.rule[rows.lang == k].tolist(), decide(sc[(rows.lang == k).to_numpy()], dict.fromkeys(LEVELS, 0.0)))["macro_f1"] for k in ("sv", "en")}}
    out["population"] = {"weak_pool": d["weak_total"], "excluded_for_leakage": d["excluded"], "train": d["train"].rule.value_counts().to_dict(),
                         "masked_test": masked.rule.value_counts().to_dict(), "dev": int(dev.sum()), "test": int(test.sum()),
                         "test_employers": int(pd.Series(org[test]).nunique()),
                         "shared_employers_dev_test": len(set(org[dev]) & set(org[test])),
                         "shared_employers_train_reviewed": len(set(d["train"].org) & set(org)),
                         "truth_test": pd.Series(pick(test, truth)).fillna("unspecified").value_counts().to_dict()}
    s.assign(**{f"p::{k}": v for k, v in preds.items()}).drop(columns=["text"]).to_parquet(data / "predictions.parquet")
    np.savez_compressed(data / "scores.npz", **reviewed)
    return out


def shadow(data: Path) -> dict:
    """Levels before and after the audited rules, on every open vacancy. Nothing is published."""
    p = pd.read_parquet(data / "population.parquet")
    before = [None if t == "none" else t for t in p.tone]
    full = p.text_kind == "full"
    after = [old or (rule if ok and isinstance(rule, str) else rule_level(title, text if ok else "")[0])
             for old, rule, title, text, ok in zip(before, p.rule, p.title, p.text, full, strict=True)]
    return {"jobs": len(p), "before": {level: before.count(level) for level in LEVELS}, "after": {level: after.count(level) for level in LEVELS}}


def environment(data: Path) -> dict:
    from importlib.metadata import version

    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in sorted(data.glob("*.parquet")) if p.name != "predictions.parquet"}
    return {"commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "seed": SEED, "preprocessing": PREPROCESSING_VERSION, "python": host.python_version(), "data": files,
            "models": {**{k: v[0] for k, v in ENCODERS.items()}, **NLI},
            "packages": {p: version(p) for p in ("torch", "transformers", "sentence-transformers", "scikit-learn", "numpy", "pandas")}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["evaluate", "shadow"])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--device", default="cpu")
    args = ap.parse_args()
    result = {"environment": environment(args.data), **(shadow(args.data) if args.action == "shadow" else evaluate(args.data, args.device))}
    text = json.dumps(result, ensure_ascii=False, indent=1, default=float)
    (args.out or args.data / "results.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
