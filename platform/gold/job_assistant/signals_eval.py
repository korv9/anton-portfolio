"""Multi-horizon model evaluation, rule-based baseline, and strict temporal gate for signals.py.

Compares a transparent rule-based baseline and historical frequency baseline against
LogisticRegression and HistGradientBoostingClassifier on strictly non-overlapping temporal splits
for horizons of 7, 14, 30 and 60 days.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

HORIZONS = (7, 14, 30, 60)
GATE = {"auc": 0.70, "calibration": 0.05}


def rule_baseline_proba(X: np.ndarray, feature_names: list[str], horizon: int) -> np.ndarray:
    """Transparent rule-based hiring score in (0, 1) scaled by horizon."""
    idx = {name: i for i, name in enumerate(feature_names)}
    ads_30 = X[:, idx["ads_30"]] if "ads_30" in idx else np.zeros(len(X))
    ads_90 = X[:, idx["ads_90"]] if "ads_90" in idx else np.zeros(len(X))
    ted_180 = X[:, idx["ted_180"]] if "ted_180" in idx else np.zeros(len(X))
    elsewhere_90 = X[:, idx["elsewhere_90"]] if "elsewhere_90" in idx else np.zeros(len(X))
    # Weighted log-activity linear score mapped through logistic sigmoid with horizon offset
    horizon_bias = {7: -2.6, 14: -2.1, 30: -1.6, 60: -1.2}.get(horizon, -1.5)
    z = horizon_bias + 0.85 * ads_30 + 0.45 * ads_90 + 0.65 * ted_180 + 0.40 * elsewhere_90
    return 1.0 / (1.0 + np.exp(-np.clip(z, -10.0, 10.0)))


def evaluate_horizon(
    X: np.ndarray,
    y: np.ndarray,
    at: np.ndarray,
    os_: list[date],
    feature_names: list[str],
    horizon: int,
) -> tuple[dict, str]:
    """Evaluate LR vs HistGB vs rule_baseline on a strict temporal split without data leakage.

    Training keeps only origins whose outcome window (o + horizon) ends on or before test_from.
    Returns (gate_dict, selected_model_name).
    """
    if not len(os_) or not len(y):
        return {"passed": False, "fallback": "rule_baseline", "reason": "no origin"}, "rule_baseline"
    test_from = os_[-max(1, len(os_) // 3)]
    last_train = max((o for o in os_ if o + timedelta(horizon) <= test_from), default=None)
    if last_train is None:
        return {
            "passed": False,
            "fallback": "rule_baseline",
            "reason": f"{len(os_)} origins: too few for a {horizon}d test after training outcomes",
        }, "rule_baseline"
    train, test = at <= last_train, at >= test_from
    if len(set(y[train])) < 2 or len(set(y[test])) < 2:
        return {
            "passed": False,
            "fallback": "rule_baseline",
            "reason": "one outcome only in training or test",
        }, "rule_baseline"

    ads90_col = feature_names.index("ads_90") if "ads_90" in feature_names else 0
    naive_auc = round(float(roc_auc_score(y[test], X[test][:, ads90_col])), 3)
    rule_p = rule_baseline_proba(X[test], feature_names, horizon)
    rule_auc = round(float(roc_auc_score(y[test], rule_p)), 3)
    rule_brier = round(float(brier_score_loss(y[test], rule_p)), 4)
    base_brier = round(float(brier_score_loss(y[test], np.full(int(test.sum()), y[train].mean()))), 4)

    candidates = [
        ("logistic_regression", LogisticRegression(max_iter=1000)),
    ]
    if int(train.sum()) >= 60:
        candidates.append((
            "hist_gradient_boosting",
            HistGradientBoostingClassifier(max_depth=3, max_iter=60, learning_rate=0.08, random_state=42),
        ))

    evaluated = {}
    best_name = "logistic_regression"
    best_brier = float("inf")
    best_metrics: dict = {}
    for name, clf in candidates:
        clf.fit(X[train], y[train])
        p = clf.predict_proba(X[test])[:, 1]
        metrics = {
            "auc": round(float(roc_auc_score(y[test], p)), 3),
            "brier": round(float(brier_score_loss(y[test], p)), 4),
            "calibration": round(float(p.mean() - y[test].mean()), 3),
        }
        evaluated[name] = metrics
        if metrics["brier"] < best_brier:
            best_brier = metrics["brier"]
            best_name = name
            best_metrics = metrics

    passed = bool(
        best_metrics["auc"] >= GATE["auc"]
        and best_metrics["auc"] >= naive_auc
        and best_metrics["brier"] < base_brier
        and abs(best_metrics["calibration"]) <= GATE["calibration"]
    )
    found = {
        "horizon_days": horizon,
        "selected_model": best_name if passed else "rule_baseline",
        "auc": best_metrics["auc"],
        "naive_auc": naive_auc,
        "rule_auc": rule_auc,
        "rule_brier": rule_brier,
        "brier": best_metrics["brier"],
        "base_brier": base_brier,
        "calibration": best_metrics["calibration"],
        "candidates": evaluated,
        "train_rows": int(train.sum()),
        "test_rows": int(test.sum()),
        "test_rate": round(float(y[test].mean()), 3),
        "train_origins": [str(os_[0]), str(last_train)],
        "test_origins": [str(test_from), str(os_[-1])],
        "passed": passed,
    }
    if not passed:
        found["fallback"] = "rule_baseline"
    return found, (best_name if passed else "rule_baseline")


def fit_selected(model_name: str, X: np.ndarray, y: np.ndarray):
    if model_name == "hist_gradient_boosting":
        return HistGradientBoostingClassifier(max_depth=3, max_iter=60, learning_rate=0.08, random_state=42).fit(X, y)
    return LogisticRegression(max_iter=1000).fit(X, y)
