"""Confidence-gated classical ML fallback and employer-disjoint benchmark for job role classification.

Trains a lightweight TF-IDF (1-2gram) + LogisticRegression classifier on deterministic title-labeled
advertisements and predicts ONLY for advertisements where deterministic rules return no role family
and the predicted class probability meets `CONFIDENCE_THRESHOLD` (0.60).

Design constraints:
- Zero new dependencies (uses already-installed scikit-learn when available, deterministic fallback
  when unavailable or when training data is insufficient).
- Evaluation splits strictly by employer (`GroupShuffleSplit` on `organisation_number`) so zero
  employers appear in both train and test folds (prevents template leakage).
- Explicitly distinguishes proxy-label agreement (JobTech SSYK occupation labels) from human-verified
  ground truth.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

CONFIDENCE_THRESHOLD = 0.60
MIN_TRAINING_ROWS = 100
MAX_TRAINING_ROWS = 12000
MIN_CLASSES = 3
RANDOM_STATE = 42
MAX_BODY_CHARS = 1000

# Deterministic JobTech occupation-label -> role_family proxy mapping used for offline benchmarking.
OCCUPATION_PROXY_MAP: dict[str, str] = {
    "Mjukvaru- och systemutvecklare m.fl.": "software",
    "Systemutvecklare/Programmerare": "software",
    "Webbutvecklare": "frontend",
    "Systemanalytiker och IT-arkitekter m.fl.": "architecture",
    "IT-arkitekt": "architecture",
    "Systemtestare och testledare": "qa_test",
    "IT-säkerhetsspecialister": "security",
    "Drifttekniker, IT": "devops_cloud",
    "Nätverks- och systemtekniker m.fl.": "devops_cloud",
    "Systemadministratörer": "devops_cloud",
    "Databasutvecklare och -administratörer m.fl.": "data_engineering",
    "Dataanalytiker": "data_analysis",
    "Business Intelligence-analytiker": "bi",
    "Supporttekniker, IT": "it_support",
    "IT-projektledare": "it_management",
    "Systemförvaltare": "it_management",
}


def _combine_text(title: str, body: str) -> str:
    t = (title or "").strip()
    b = (body or "").strip()[:MAX_BODY_CHARS]
    # Weight title tokens by repeating once so short headlines retain signal over long boilerplate.
    return f"{t} {t} {b}".strip()


@dataclass
class RolePrediction:
    role_family: str | None
    confidence: float | None


class RoleMLClassifier:
    """Lightweight TF-IDF + LogisticRegression fallback for unclassified job advertisements."""

    def __init__(self, threshold: float = CONFIDENCE_THRESHOLD) -> None:
        self.threshold = threshold
        self._pipeline = None
        self.classes_: list[str] = []
        self.trained_rows: int = 0

    @property
    def is_ready(self) -> bool:
        return self._pipeline is not None and len(self.classes_) >= MIN_CLASSES

    def fit(self, titles: Iterable[str], bodies: Iterable[str], labels: Iterable[str]) -> bool:
        """Fit on deterministic title-labeled advertisements. Returns False on deterministic fallback."""
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline
        except ImportError:
            return False

        texts: list[str] = []
        y: list[str] = []
        for title, body, label in zip(titles, bodies, labels):
            if not label:
                continue
            combined = _combine_text(title, body)
            if len(combined) < 5:
                continue
            texts.append(combined)
            y.append(str(label))

        if len(texts) < MIN_TRAINING_ROWS:
            return False

        # Drop ultra-rare classes (< 5 examples) so stratification / regularization stay stable.
        counts: dict[str, int] = {}
        for lbl in y:
            counts[lbl] = counts.get(lbl, 0) + 1
        valid_classes = {lbl for lbl, c in counts.items() if c >= 5}
        if len(valid_classes) < MIN_CLASSES:
            return False

        filtered = [(t, lbl) for t, lbl in zip(texts, y) if lbl in valid_classes]
        if len(filtered) < MIN_TRAINING_ROWS:
            return False
        if len(filtered) > MAX_TRAINING_ROWS:
            # Deterministic stride sample across the corpus keeps training under ~3s on CPU.
            step = len(filtered) / MAX_TRAINING_ROWS
            filtered = [filtered[int(i * step)] for i in range(MAX_TRAINING_ROWS)]

        X_train = [t for t, _ in filtered]
        y_train = [lbl for _, lbl in filtered]

        pipe = Pipeline([
            (
                "tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    max_features=8000,
                    min_df=2,
                    sublinear_tf=True,
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    C=2.0,
                    max_iter=300,
                    class_weight="balanced",
                    random_state=RANDOM_STATE,
                ),
            ),
        ])
        pipe.fit(X_train, y_train)
        self._pipeline = pipe
        self.classes_ = list(pipe.named_steps["clf"].classes_)
        self.trained_rows = len(X_train)
        return True

    def predict_batch(self, titles: Iterable[str], bodies: Iterable[str]) -> list[RolePrediction]:
        """Predict role_family + confidence; returns (None, prob) when below confidence threshold."""
        pairs = list(zip(titles, bodies))
        if not pairs:
            return []
        if not self.is_ready:
            return [RolePrediction(None, None) for _ in pairs]

        texts = [_combine_text(t, b) for t, b in pairs]
        probs = self._pipeline.predict_proba(texts)
        out: list[RolePrediction] = []
        for row_probs, text in zip(probs, texts):
            if len(text) < 12:
                out.append(RolePrediction(None, None))
                continue
            best_idx = int(row_probs.argmax())
            best_prob = float(row_probs[best_idx])
            if best_prob >= self.threshold:
                out.append(RolePrediction(self.classes_[best_idx], round(best_prob, 4)))
            else:
                out.append(RolePrediction(None, round(best_prob, 4)))
        return out


def evaluate_employer_disjoint(
    rows: list[dict],
    *,
    threshold: float = CONFIDENCE_THRESHOLD,
    test_size: float = 0.25,
) -> dict:
    """Reproducible employer-disjoint benchmark (GroupShuffleSplit by organisation_number).

    Each dict in `rows` must have: `title`, `body`, `organisation_number`, `proxy_label`.
    Compares:
      1. improved_rules (Sprint 3.7 deterministic title rules)
      2. ml_tfidf_logreg (TF-IDF 1-2gr + LogisticRegression trained on employer-disjoint train split)
      3. hybrid_rule_ml (improved_rules -> ML fallback at p >= threshold)
    """
    from helpers.job_roles import role as deterministic_role
    from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
    from sklearn.model_selection import GroupShuffleSplit

    clean = [
        r for r in rows
        if r.get("proxy_label") and r.get("organisation_number") and (r.get("title") or r.get("body"))
    ]
    if len(clean) < MIN_TRAINING_ROWS:
        return {"status": "insufficient_data", "n_rows": len(clean)}

    groups = [str(r["organisation_number"]) for r in clean]
    if len(set(groups)) < 2:
        return {"status": "insufficient_data", "n_rows": len(clean)}
    splitter = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=RANDOM_STATE)
    train_idx, test_idx = next(splitter.split(clean, groups=groups))
    train_rows = [clean[i] for i in train_idx]
    test_rows = [clean[i] for i in test_idx]

    train_orgs = {str(r["organisation_number"]) for r in train_rows}
    test_orgs = {str(r["organisation_number"]) for r in test_rows}
    assert train_orgs.isdisjoint(test_orgs), "Employer leakage detected between train and test folds"

    clf = RoleMLClassifier(threshold=threshold)
    fitted = clf.fit(
        [r.get("title", "") for r in train_rows],
        [r.get("body", "") for r in train_rows],
        [r["proxy_label"] for r in train_rows],
    )
    if not fitted or not clf.is_ready:
        return {"status": "insufficient_data", "n_rows": len(clean)}

    y_true = [r["proxy_label"] for r in test_rows]
    ml_all_preds = clf._pipeline.predict([_combine_text(r.get("title", ""), r.get("body", "")) for r in test_rows])
    ml_gated = clf.predict_batch([r.get("title", "") for r in test_rows], [r.get("body", "") for r in test_rows])

    rule_preds: list[str] = []
    hybrid_preds: list[str] = []
    fallback_true: list[str] = []
    fallback_pred: list[str] = []

    for r, ml_p in zip(test_rows, ml_gated):
        name, from_title = deterministic_role(r.get("title", ""), r.get("body", ""))
        r_pred = name if (from_title and name != "other") else "__unclassified__"
        rule_preds.append(r_pred)
        if r_pred != "__unclassified__":
            hybrid_preds.append(r_pred)
        elif ml_p.role_family is not None:
            hybrid_preds.append(ml_p.role_family)
            fallback_true.append(r["proxy_label"])
            fallback_pred.append(ml_p.role_family)
        else:
            hybrid_preds.append("__unclassified__")

    def _metrics(preds: list[str]) -> dict:
        covered = [i for i, p in enumerate(preds) if p != "__unclassified__"]
        cov = len(covered) / len(preds) if preds else 0.0
        labels = sorted(set(y_true))
        return {
            "coverage_pct": round(cov * 100, 1),
            "accuracy_pct": round(accuracy_score(y_true, preds) * 100, 1),
            "precision_macro_pct": round(precision_score(y_true, preds, labels=labels, average="macro", zero_division=0) * 100, 1),
            "recall_macro_pct": round(recall_score(y_true, preds, labels=labels, average="macro", zero_division=0) * 100, 1),
            "f1_macro_pct": round(f1_score(y_true, preds, labels=labels, average="macro", zero_division=0) * 100, 1),
        }

    fallback_acc = (
        round(accuracy_score(fallback_true, fallback_pred) * 100, 1)
        if fallback_true else None
    )
    return {
        "status": "ok",
        "split": "employer_disjoint_group_shuffle",
        "label_type": "jobtech_ssyk_proxy",
        "threshold": threshold,
        "train_rows": len(train_rows),
        "test_rows": len(test_rows),
        "train_orgs": len(train_orgs),
        "test_orgs": len(test_orgs),
        "employer_overlap": len(train_orgs & test_orgs),
        "models": {
            "improved_rules": _metrics(rule_preds),
            "ml_tfidf_logreg": _metrics(list(ml_all_preds)),
            "hybrid_rule_ml": {
                **_metrics(hybrid_preds),
                "fallback_count": len(fallback_pred),
                "fallback_accuracy_pct": fallback_acc,
            },
        },
    }
