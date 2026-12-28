"""Sprint 3.14.4 — Full IR Evaluation (10 Candidates), Bootstrap CIs, 80-Pair Blind Review UI & Figures.

Consumes:
- `tmp/sprint314_eval/audit_314_4.json`
- `tmp/sprint314_eval/lexical_retrieval_top50.json`
- `tmp/sprint314_eval/modal_retrieval_input.json`
- `tmp/sprint314_eval/modal_retrieval_results.json`

Produces:
- `tmp/sprint314_eval/retrieval_pool_80.json` & `tmp/sprint314_eval/retrieval_review_80.html` (100% blind)
- `docs/platform/early-career-nlp/results-3.14.4.json` (LF, publication-safe aggregates)
- 5 publication-safe figures in `docs/platform/early-career-nlp/figures/3.14.4-*.png`
"""
from __future__ import annotations

import json
import math
import random
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from helpers.semantic_retrieval import (
    extract_match_evidence,
    parse_negative_constraints,
    reciprocal_rank_fusion,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "tmp" / "sprint314_eval"
DOCS_DIR = REPO_ROOT / "docs" / "platform" / "early-career-nlp"
FIG_DIR = DOCS_DIR / "figures"

BG = "#141210"
PANEL = "#1c1916"
FG = "#ece7df"
ACCENT = "#d97736"
TEAL = "#2da89a"
BLUE = "#4f86c6"
RED = "#d65a5a"
GOLD = "#d4a843"
PURPLE = "#9b72cf"
GREEN = "#62b56e"
GRAY = "#7a7268"


def _style_ax(ax: plt.Axes) -> None:
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=8.5)
    ax.xaxis.label.set_color(FG)
    ax.yaxis.label.set_color(FG)
    ax.title.set_color(FG)
    for spine in ax.spines.values():
        spine.set_color("#302a24")


def _grade_doc(q: dict, d: dict) -> int:
    """Deterministic provisional graded relevance rubric (0-3) strictly labeled as weak supervision."""
    loc = q.get("location")
    if loc and str(loc).lower() not in str(d.get("location", "")).lower():
        # Wrong city -> cap at 1 (partially relevant)
        loc_penalty = True
    else:
        loc_penalty = False

    neg_fams = set(q.get("neg_families") or [])
    if d["role_family"] in neg_fams:
        return 0

    hay = f"{d['title']} {d['text_clean']}".lower()
    kws = [str(k).lower() for k in q.get("keywords") or []]
    kw_hits = sum(1 for k in kws if k in hay)
    kw_ratio = kw_hits / max(1, len(kws))

    role_hit = d["primary_role"] in set(q.get("target_roles") or [])
    fam_hit = d["role_family"] in set(q.get("target_families") or [])

    if role_hit and kw_ratio >= 0.35:
        g = 3
    elif (role_hit and kw_hits >= 1) or (fam_hit and kw_ratio >= 0.45):
        g = 2
    elif fam_hit or kw_ratio >= 0.35:
        g = 1
    else:
        g = 0

    return min(g, 1) if loc_penalty else g


def _ndcg_at_k(grades: list[int], ideal_grades: list[int], k: int) -> float:
    dcg = sum(((2 ** g - 1) / math.log2(i + 2)) for i, g in enumerate(grades[:k]))
    idcg = sum(((2 ** g - 1) / math.log2(i + 2)) for i, g in enumerate(ideal_grades[:k]))
    return float(dcg / idcg) if idcg > 0 else 0.0


def _p_at_k(grades: list[int], k: int, thresh: int = 2) -> float:
    top = grades[:k]
    if not top:
        return 0.0
    return float(sum(1 for g in top if g >= thresh) / k)


def _mrr(grades: list[int], thresh: int = 2) -> float:
    for i, g in enumerate(grades[:20]):
        if g >= thresh:
            return 1.0 / (i + 1)
    return 0.0


def _bootstrap_ci_diff(a: list[float], b: list[float], n_boot: int = 1000, seed: int = 42) -> tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    a_arr = np.asarray(a, dtype=np.float64)
    b_arr = np.asarray(b, dtype=np.float64)
    diffs = a_arr - b_arr
    obs = float(np.mean(diffs))
    boots = [float(np.mean(diffs[rng.integers(0, len(diffs), size=len(diffs))])) for _ in range(n_boot)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return round(obs, 4), round(float(lo), 4), round(float(hi), 4)


_REVIEW_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>jobBricks Sprint 3.14.4 — 80-Pair Blind Retrieval Relevance Review</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; max-width: 960px; margin: 1.4rem auto; padding: 0 1rem; background: #141210; color: #ece7df; line-height: 1.5; }
  header { border-bottom: 1px solid #302a24; padding-bottom: 0.7rem; margin-bottom: 0.9rem; display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.5rem; }
  h1 { font-size: 1.12rem; margin: 0; }
  .meta { color: #a79e93; font-size: 0.86rem; }
  .q-card { background: #1c1916; border-left: 3px solid #d97736; padding: 0.7rem 0.9rem; margin-bottom: 0.85rem; }
  .ad-box { background: #1c1916; border: 1px solid #302a24; padding: 0.85rem; margin-bottom: 0.85rem; }
  .ad-text { white-space: pre-wrap; max-height: 34vh; overflow-y: auto; font-size: 0.88rem; margin-top: 0.5rem; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 0.45rem; margin-top: 0.45rem; }
  button { background: #26221e; color: #ece7df; border: 1px solid #3f3831; padding: 0.42rem 0.75rem; cursor: pointer; font-size: 0.86rem; }
  button.active { background: #d97736; color: #141210; border-color: #d97736; font-weight: 600; }
  .nav { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem; margin-top: 1rem; padding-top: 0.8rem; border-top: 1px solid #302a24; }
  .bar { height: 4px; background: #26221e; margin-bottom: 0.8rem; }
  .bar-fill { height: 100%; background: #d97736; transition: width 0.2s; }
</style>
</head>
<body>
<header>
  <h1>Sprint 3.14.4 — Blind Retrieval Relevance Review (80 query-job pairs)</h1>
  <div class="meta" id="progress">0 / 80 judged</div>
</header>
<div class="bar"><div class="bar-fill" id="barFill" style="width:0%"></div></div>
<div class="meta">Shortcuts: 0–3 relevance grade · 4 insufficient info · ←/→ navigate · u undo · Model identity &amp; scores hidden.</div>
<div class="q-card">
  <div class="meta">Search intention:</div>
  <strong id="qText"></strong>
</div>
<div class="ad-box">
  <div style="font-size:1.08rem;font-weight:600;" id="adTitle"></div>
  <div class="meta" id="adMeta"></div>
  <div class="ad-text" id="adText"></div>
</div>
<div>
  <strong>Does this job match the requested work?</strong>
  <div class="btn-row" id="relButtons">
    <button data-val="3">3 · Directly relevant</button>
    <button data-val="2">2 · Strongly related</button>
    <button data-val="1">1 · Partially relevant</button>
    <button data-val="0">0 · Irrelevant</button>
    <button data-val="insufficient">4 · Insufficient info</button>
  </div>
</div>
<div class="nav">
  <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
    <button id="prevBtn" type="button">← Prev</button>
    <button id="nextBtn" type="button">Next →</button>
    <button id="nextUnBtn" type="button">Next unjudged</button>
    <button id="undoBtn" type="button">Undo (u)</button>
  </div>
  <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
    <input type="file" id="importFile" accept=".json" style="display:none" />
    <button id="importBtn" type="button">Import JSON</button>
    <button id="exportBtn" type="button">Export JSON</button>
  </div>
</div>
<script>
const ITEMS = __ITEMS_JSON__;
const KEY = 'jobbricks_sprint314_4_ir80_v1';
let labels = JSON.parse(localStorage.getItem(KEY) || '{}');
let stack = [];
let idx = 0;
function save() { localStorage.setItem(KEY, JSON.stringify(labels)); }
function render() {
  const it = ITEMS[idx];
  const cur = labels[it.pair_id] || {};
  document.getElementById('qText').textContent = it.query;
  document.getElementById('adTitle').textContent = `${idx + 1}. ${it.title}`;
  document.getElementById('adMeta').textContent = `${it.employer} · ${it.location} · ${it.canonical_job_id}`;
  document.getElementById('adText').textContent = it.text_clean;
  document.querySelectorAll('#relButtons button').forEach(b => b.classList.toggle('active', b.dataset.val === String(cur.grade ?? '')));
  const done = Object.values(labels).filter(v => v && v.grade !== undefined).length;
  document.getElementById('progress').textContent = `${done} / ${ITEMS.length} judged`;
  document.getElementById('barFill').style.width = `${(100 * done / Math.max(1, ITEMS.length)).toFixed(1)}%`;
}
function setGrade(val) {
  const id = ITEMS[idx].pair_id;
  stack.push({ id, prev: labels[id] ? { ...labels[id] } : null, idx });
  labels[id] = { pair_id: id, query_id: ITEMS[idx].query_id, canonical_job_id: ITEMS[idx].canonical_job_id, grade: val, updated_at: new Date().toISOString() };
  save(); render();
}
function undo() {
  const last = stack.pop();
  if (!last) return;
  if (last.prev === null) delete labels[last.id];
  else labels[last.id] = last.prev;
  idx = last.idx; save(); render();
}
document.querySelectorAll('#relButtons button').forEach(b => b.addEventListener('click', () => setGrade(b.dataset.val)));
document.getElementById('prevBtn').addEventListener('click', () => { idx = Math.max(0, idx - 1); render(); });
document.getElementById('nextBtn').addEventListener('click', () => { idx = Math.min(ITEMS.length - 1, idx + 1); render(); });
document.getElementById('nextUnBtn').addEventListener('click', () => {
  const n = ITEMS.findIndex((it, i) => i > idx && !(labels[it.pair_id] && labels[it.pair_id].grade !== undefined));
  if (n >= 0) { idx = n; render(); }
});
document.getElementById('undoBtn').addEventListener('click', undo);
document.getElementById('importBtn').addEventListener('click', () => document.getElementById('importFile').click());
document.getElementById('importFile').addEventListener('change', e => {
  const f = e.target.files && e.target.files[0];
  if (!f) return;
  f.text().then(txt => {
    const arr = JSON.parse(txt);
    if (Array.isArray(arr)) { arr.forEach(r => { if (r && r.pair_id) labels[r.pair_id] = r; }); save(); render(); }
  });
});
document.getElementById('exportBtn').addEventListener('click', () => {
  const out = ITEMS.filter(it => labels[it.pair_id]).map(it => labels[it.pair_id]);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' }));
  a.download = 'sprint314_4_retrieval_80_labels.json';
  a.click();
});
document.addEventListener('keydown', e => {
  const map = { '0': '0', '1': '1', '2': '2', '3': '3', '4': 'insufficient' };
  if (map[e.key]) setGrade(map[e.key]);
  else if (e.key === 'ArrowRight') { idx = Math.min(ITEMS.length - 1, idx + 1); render(); }
  else if (e.key === 'ArrowLeft') { idx = Math.max(0, idx - 1); render(); }
  else if (e.key === 'u' || e.key === 'U') undo();
});
render();
</script>
</body>
</html>
"""


def main() -> None:
    audit = json.loads((EVAL_DIR / "audit_314_4.json").read_text(encoding="utf-8"))
    lex = json.loads((EVAL_DIR / "lexical_retrieval_top50.json").read_text(encoding="utf-8"))
    inp = json.loads((EVAL_DIR / "modal_retrieval_input.json").read_text(encoding="utf-8"))
    mod = json.loads((EVAL_DIR / "modal_retrieval_results.json").read_text(encoding="utf-8"))

    queries = inp["queries"]
    docs = inp["docs"]
    n_docs = len(docs)

    # Precompute provisional grades for every (query, doc) pair (labeled clearly as weak supervision!)
    ideal_by_q: dict[str, list[int]] = {}
    grades_by_q: dict[str, list[int]] = {}
    for q in queries:
        qid = str(q["id"])
        g_all = [_grade_doc(q, d) for d in docs]
        grades_by_q[qid] = g_all
        ideal_by_q[qid] = sorted(g_all, reverse=True)

    # Build score vectors for all 10 candidate retrieval systems per query
    systems = [
        "A_title_keyword",
        "B_tfidf_cosine",
        "C_bm25_flat",
        "D_bm25f_field",
        "E_e5_dense_full_f32",
        "F_e5_dense_resp",
        "G_e5_dense_int8",
        "H_hybrid_bm25f_e5_rrf",
        "I_hybrid_rrf_plus_occ_constraints",
        "J_hybrid_plus_bge_reranker",
    ]

    def _to_vec(pairs: list[list]) -> np.ndarray:
        v = np.zeros(n_docs, dtype=np.float32)
        for idx_d, sc in pairs:
            v[int(idx_d)] = float(sc)
        return v

    per_sys_ndcg10: dict[str, list[float]] = {s: [] for s in systems}
    per_sys_ndcg5: dict[str, list[float]] = {s: [] for s in systems}
    per_sys_p5: dict[str, list[float]] = {s: [] for s in systems}
    per_sys_p10: dict[str, list[float]] = {s: [] for s in systems}
    per_sys_mrr: dict[str, list[float]] = {s: [] for s in systems}
    per_sys_zero: dict[str, int] = {s: 0 for s in systems}
    per_sys_leak: dict[str, list[float]] = {s: [] for s in systems}
    by_kind_ndcg10: dict[str, dict[str, list[float]]] = {s: {} for s in systems}
    by_lang_ndcg10: dict[str, dict[str, list[float]]] = {s: {} for s in systems}

    # Track newly discovered relevant jobs (found in Hybrid Top-10 but NOT in Title or BM25F Top-10)
    newly_discovered_vs_title = 0
    newly_discovered_vs_bm25f = 0
    lost_vs_bm25f = 0
    unknown_recovered_top10 = 0

    # Disagreement pool for 80-pair blind human review
    review_candidates: list[dict[str, object]] = []

    for q in queries:
        qid = str(q["id"])
        kind = str(q["kind"])
        lang = str(q["lang"])
        g_all = grades_by_q[qid]
        ideal = ideal_by_q[qid]
        neg_fams = set(q.get("neg_families") or []) | parse_negative_constraints(str(q["query"]))

        v_title = _to_vec(lex["title_top50"][qid])
        v_tfidf = _to_vec(lex["tfidf_top50"][qid])
        v_bm25 = _to_vec(lex["bm25_top50"][qid])
        v_bm25f = _to_vec(lex["bm25f_top50"][qid])
        v_e5_f32 = _to_vec(mod["dense_full_top50"][qid])
        v_e5_resp = _to_vec(mod["dense_resp_top50"][qid])
        v_e5_i8 = _to_vec(mod["dense_i8_top50"][qid])
        v_rrf = reciprocal_rank_fusion([v_bm25f, v_e5_f32], weights=[1.0, 1.2], k=60)

        # System I: Hybrid RRF + structured occupational evidence & explicit negative constraints
        v_struct = v_rrf.copy()
        for i, d in enumerate(docs):
            if v_struct[i] <= 0:
                continue
            if d["role_family"] in neg_fams:
                v_struct[i] *= 0.05
            elif d["primary_role"] in set(q.get("target_roles") or []):
                v_struct[i] *= 1.25
            elif d["role_family"] in set(q.get("target_families") or []):
                v_struct[i] *= 1.10

        # System J: Cross-encoder reranker on Top-25 union (keep scores shifted positive)
        v_rr = np.full(n_docs, -999.0, dtype=np.float32)
        for idx_d, sc in mod["rerank_top25"][qid]:
            v_rr[int(idx_d)] = float(sc) + 20.0  # shift positive

        vecs = {
            "A_title_keyword": v_title,
            "B_tfidf_cosine": v_tfidf,
            "C_bm25_flat": v_bm25,
            "D_bm25f_field": v_bm25f,
            "E_e5_dense_full_f32": v_e5_f32,
            "F_e5_dense_resp": v_e5_resp,
            "G_e5_dense_int8": v_e5_i8,
            "H_hybrid_bm25f_e5_rrf": v_rrf,
            "I_hybrid_rrf_plus_occ_constraints": v_struct,
            "J_hybrid_plus_bge_reranker": v_rr,
        }

        top10_by_sys: dict[str, list[int]] = {}
        for s_name, vec in vecs.items():
            # Keep only docs with positive score (or > -500 for reranker)
            thresh = -500.0 if s_name == "J_hybrid_plus_bge_reranker" else 0.0
            pos_idx = [int(i) for i in np.argsort(-vec)[:20] if vec[i] > thresh]
            top10 = pos_idx[:10]
            top10_by_sys[s_name] = top10
            if not top10:
                per_sys_zero[s_name] += 1
            gs = [g_all[i] for i in pos_idx]
            n10 = _ndcg_at_k(gs, ideal, 10)
            per_sys_ndcg10[s_name].append(n10)
            per_sys_ndcg5[s_name].append(_ndcg_at_k(gs, ideal, 5))
            per_sys_p5[s_name].append(_p_at_k(gs, 5))
            per_sys_p10[s_name].append(_p_at_k(gs, 10))
            per_sys_mrr[s_name].append(_mrr(gs))
            by_kind_ndcg10[s_name].setdefault(kind, []).append(n10)
            by_lang_ndcg10[s_name].setdefault(lang, []).append(n10)

            if "it_operations_support" in neg_fams and top10:
                leak_n = sum(1 for i in top10 if docs[i]["role_family"] == "it_operations_support")
                per_sys_leak[s_name].append(leak_n / len(top10))

        # Discovery vs Loss accounting (Hybrid H vs Title A & BM25F D)
        t10_title = set(top10_by_sys["A_title_keyword"])
        t10_bm25f = set(top10_by_sys["D_bm25f_field"])
        t10_hyb = set(top10_by_sys["H_hybrid_bm25f_e5_rrf"])
        newly_discovered_vs_title += sum(1 for i in (t10_hyb - t10_title) if g_all[i] >= 2)
        newly_discovered_vs_bm25f += sum(1 for i in (t10_hyb - t10_bm25f) if g_all[i] >= 2)
        lost_vs_bm25f += sum(1 for i in (t10_bm25f - t10_hyb) if g_all[i] >= 2)
        unknown_recovered_top10 += sum(1 for i in t10_hyb if docs[i]["role_family"] == "unknown" and g_all[i] >= 1)

        # Sample 2-3 high-disagreement pairs per query for 80-pair blind human review
        t5_bm = top10_by_sys["D_bm25f_field"][:5]
        t5_e5 = top10_by_sys["E_e5_dense_full_f32"][:5]
        disagree = [i for i in t5_e5 if i not in t5_bm][:2] + [i for i in t5_bm if i not in t5_e5][:1]
        for d_idx in disagree:
            d = docs[d_idx]
            review_candidates.append({
                "pair_id": f"{qid}__{d['canonical_job_id']}",
                "query_id": qid,
                "query": str(q["query"]),
                "canonical_job_id": d["canonical_job_id"],
                "title": d["title"],
                "employer": d["employer"],
                "location": d["location"],
                "text_clean": d["text_clean"],
                "excerpts": extract_match_evidence(str(q["query"]), d["title"], d["text_clean"]),
            })

    # Build 80-pair blind review pool
    rng = random.Random(3144)
    rng.shuffle(review_candidates)
    pool_80 = review_candidates[:80]
    (EVAL_DIR / "retrieval_pool_80.json").write_text(
        json.dumps(pool_80, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    blind_80 = [
        {k: v for k, v in x.items() if k in ("pair_id", "query_id", "query", "canonical_job_id", "title", "employer", "location", "text_clean")}
        for x in pool_80
    ]
    html = _REVIEW_HTML.replace("__ITEMS_JSON__", json.dumps(blind_80, ensure_ascii=False).replace("</", "<\\/"))
    (EVAL_DIR / "retrieval_review_80.html").write_text(html, encoding="utf-8", newline="\n")

    # Aggregate metrics + paired bootstrap CIs vs BM25F
    agg_models = {}
    for s in systems:
        agg_models[s] = {
            "ndcg_at_5": round(float(np.mean(per_sys_ndcg5[s])), 4),
            "ndcg_at_10": round(float(np.mean(per_sys_ndcg10[s])), 4),
            "p_at_5": round(float(np.mean(per_sys_p5[s])), 4),
            "p_at_10": round(float(np.mean(per_sys_p10[s])), 4),
            "mrr": round(float(np.mean(per_sys_mrr[s])), 4),
            "zero_result_queries": per_sys_zero[s],
            "it_support_contamination_pct": round(100.0 * float(np.mean(per_sys_leak[s])), 2) if per_sys_leak[s] else 0.0,
            "by_lang_ndcg10": {k: round(float(np.mean(v)), 4) for k, v in by_lang_ndcg10[s].items()},
            "by_kind_ndcg10": {k: round(float(np.mean(v)), 4) for k, v in by_kind_ndcg10[s].items()},
        }

    boot_comparisons = {
        "H_hybrid_vs_D_bm25f_ndcg10": _bootstrap_ci_diff(per_sys_ndcg10["H_hybrid_bm25f_e5_rrf"], per_sys_ndcg10["D_bm25f_field"]),
        "H_hybrid_vs_E_e5_dense_ndcg10": _bootstrap_ci_diff(per_sys_ndcg10["H_hybrid_bm25f_e5_rrf"], per_sys_ndcg10["E_e5_dense_full_f32"]),
        "J_reranker_vs_H_hybrid_ndcg10": _bootstrap_ci_diff(per_sys_ndcg10["J_hybrid_plus_bge_reranker"], per_sys_ndcg10["H_hybrid_bm25f_e5_rrf"]),
        "D_bm25f_vs_A_title_ndcg10": _bootstrap_ci_diff(per_sys_ndcg10["D_bm25f_field"], per_sys_ndcg10["A_title_keyword"]),
        "G_int8_vs_E_f32_ndcg10": _bootstrap_ci_diff(per_sys_ndcg10["G_e5_dense_int8"], per_sys_ndcg10["E_e5_dense_full_f32"]),
    }

    # Generate 5 publication-safe figures
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    # Fig 1: Retrieval Model Comparison (NDCG@10 & P@10)
    labels_short = [
        ("A. Title Match", "A_title_keyword", GRAY),
        ("B. TF-IDF", "B_tfidf_cosine", GRAY),
        ("C. BM25 (flat)", "C_bm25_flat", BLUE),
        ("D. BM25F (field)", "D_bm25f_field", BLUE),
        ("F. E5 (Resp-only)", "F_e5_dense_resp", PURPLE),
        ("G. E5 (Int8)", "G_e5_dense_int8", TEAL),
        ("E. E5 (Float32)", "E_e5_dense_full_f32", TEAL),
        ("H. Hybrid RRF", "H_hybrid_bm25f_e5_rrf", GREEN),
        ("I. Hybrid + Occ", "I_hybrid_rrf_plus_occ_constraints", ACCENT),
        ("J. + BGE Reranker", "J_hybrid_plus_bge_reranker", GOLD),
    ]
    fig, ax = plt.subplots(figsize=(10.2, 5.0), facecolor=BG)
    yp = np.arange(len(labels_short))
    ax.barh(yp + 0.18, [agg_models[k]["ndcg_at_10"] for _, k, _ in labels_short], height=0.35, color=[c for _, _, c in labels_short], label="NDCG@10")
    ax.barh(yp - 0.18, [agg_models[k]["p_at_10"] for _, k, _ in labels_short], height=0.35, color=FG, alpha=0.55, label="P@10 (grade >= 2)")
    ax.set_yticks(yp)
    ax.set_yticklabels([n for n, _, _ in labels_short])
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Score (32 Swedish & English Queries, Provisional Graded Rubric)")
    ax.set_title("Retrieval Model Benchmark: Lexical vs Dense E5 vs Hybrid RRF vs Cross-Encoder Reranker")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, loc="lower right")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.4-retrieval-model-comparison.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 2: NDCG@10 by Query Category (Title vs BM25F vs E5 vs Hybrid vs Reranker)
    kinds = ["short", "explicit_role", "natural_language_no_title", "early_career_nl", "cross_lingual"]
    xk = np.arange(len(kinds))
    fig, ax = plt.subplots(figsize=(10.2, 4.4), facecolor=BG)
    for off, (lbl, key, col) in zip(
        [-0.3, -0.1, 0.1, 0.3],
        [
            ("Title Match", "A_title_keyword", GRAY),
            ("BM25F", "D_bm25f_field", BLUE),
            ("E5 Dense", "E_e5_dense_full_f32", TEAL),
            ("Hybrid RRF", "H_hybrid_bm25f_e5_rrf", GREEN),
        ],
    ):
        vals = [agg_models[key]["by_kind_ndcg10"].get(k, 0.0) for k in kinds]
        ax.bar(xk + off, vals, width=0.19, color=col, label=lbl)
    ax.set_xticks(xk)
    ax.set_xticklabels(["Short", "Explicit\nRole", "NL (No\nTitle)", "Early\nCareer NL", "Cross-\nLingual"])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("NDCG@10")
    ax.set_title("Retrieval Performance by Query Type (Why Semantic Search Matters Without Titles)")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, loc="lower right")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.4-ndcg-by-query-category.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 3: IT-Support Contamination on Data/AI/Software Queries
    fig, ax = plt.subplots(figsize=(9.2, 4.0), facecolor=BG)
    c_keys = [
        ("Title Match", "A_title_keyword"),
        ("BM25F", "D_bm25f_field"),
        ("E5 Dense", "E_e5_dense_full_f32"),
        ("Hybrid RRF", "H_hybrid_bm25f_e5_rrf"),
        ("Hybrid + Occ\nConstraints", "I_hybrid_rrf_plus_occ_constraints"),
        ("+ BGE Reranker", "J_hybrid_plus_bge_reranker"),
    ]
    c_vals = [agg_models[k]["it_support_contamination_pct"] for _, k in c_keys]
    ax.bar([n for n, _ in c_keys], c_vals, color=[RED if v >= 5.0 else GREEN for v in c_vals], width=0.52)
    ax.axhline(5.0, color=ACCENT, linestyle="--", linewidth=1, label="Target threshold (< 5%)")
    ax.set_ylabel("IT-Support Contamination in Top-10 (%)")
    ax.set_title("IT-Support Contamination Across Data / AI / Software Queries")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG)
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.4-occupational-contamination.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 4: Newly Discovered vs Lost Relevant Jobs (Hybrid RRF Top-10)
    fig, ax = plt.subplots(figsize=(8.6, 4.0), facecolor=BG)
    ax.bar(
        ["New Relevant\nvs Title Match", "New Relevant\nvs BM25F", "Lost Relevant\nvs BM25F", "Unknown Ads\nSurfaced (g>=1)"],
        [newly_discovered_vs_title, newly_discovered_vs_bm25f, lost_vs_bm25f, unknown_recovered_top10],
        color=[GREEN, TEAL, RED, GOLD],
        width=0.5,
    )
    ax.set_ylabel("Count across 32 queries (Top-10)")
    ax.set_title("Hybrid RRF Discovery vs Loss Accounting (32 Queries, Provisional Rubric)")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.4-discovered-vs-lost.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 5: Embedding Storage & Fidelity Trade-Off (Float32 vs Float16 vs Int8)
    q_b = mod["quantization"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.8, 3.9), facecolor=BG)
    ax1.bar(["Float32", "Float16", "Int8"], [q_b["float32_mb"], q_b["float16_mb"], q_b["int8_mb"]], color=[GRAY, BLUE, GREEN], width=0.48)
    ax1.set_ylabel("Embedding Matrix Size (MB, n=2,741 × 768)")
    ax1.set_title("Storage Footprint (4x Reduction with Int8)")
    _style_ax(ax1)
    ax2.bar(["Float32 (ref)", "Float16", "Int8"], [1.0, q_b["float16_top20_overlap"], q_b["int8_top20_overlap"]], color=[GRAY, BLUE, GREEN], width=0.48)
    ax2.set_ylim(0.9, 1.01)
    ax2.set_ylabel("Top-20 Overlap vs Float32")
    ax2.set_title("Quantization Retrieval Fidelity")
    _style_ax(ax2)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.4-storage-and-fidelity.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Save publication-safe aggregate JSON
    pub = {
        "sprint": "3.14.4",
        "evaluation_note": (
            "Graded retrieval metrics use a deterministic provisional rubric (weak supervision) "
            "over 32 Swedish/English queries on 2,741 redacted CC0 Platsbanken canonical jobs. "
            "Independent human validation requires completing `retrieval_review_80.html`."
        ),
        "audit_314_3_discrepancies": audit,
        "modal_compute": {
            "e5_model": mod["e5_model"],
            "reranker_model": mod["reranker_model"],
            "gpu": mod["gpu"],
            "timings_seconds": mod["timings_seconds"],
            "estimated_cost_usd": mod["estimated_cost_usd"],
            "n_rerank_pairs": mod["n_rerank_pairs"],
        },
        "quantization_and_latency": {
            **mod["quantization"],
            "avg_lexical_ms_per_query": lex["avg_lexical_ms_per_query"],
        },
        "retrieval_models": agg_models,
        "paired_bootstrap_95ci_ndcg10": boot_comparisons,
        "discovery_vs_loss_top10": {
            "newly_discovered_vs_title": newly_discovered_vs_title,
            "newly_discovered_vs_bm25f": newly_discovered_vs_bm25f,
            "lost_vs_bm25f": lost_vs_bm25f,
            "net_gain_vs_bm25f": newly_discovered_vs_bm25f - lost_vs_bm25f,
            "unknown_ads_surfaced_top10": unknown_recovered_top10,
        },
        "blind_human_review_batch": {
            "n_pairs": len(pool_80),
            "html_path": "tmp/sprint314_eval/retrieval_review_80.html",
        },
    }
    (DOCS_DIR / "results-3.14.4.json").write_text(
        json.dumps(pub, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({
        "ndcg10_summary": {k: v["ndcg_at_10"] for k, v in agg_models.items()},
        "bootstrap_95ci": boot_comparisons,
        "discovery_vs_loss": pub["discovery_vs_loss_top10"],
        "quantization": pub["quantization_and_latency"],
        "modal_cost_usd": mod["estimated_cost_usd"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
