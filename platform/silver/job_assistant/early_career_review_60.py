"""Sprint 3.14.2 — 60-Ad Balanced Dual-Question Blind Human Review Generator.

Builds:
- `tmp/sprint314_eval/calibration_60.json` (gitignored, full audit metadata for reconciliation)
- `tmp/sprint314_eval/calibration_review_60.html` (standalone offline HTML review UI)

Design guarantees:
- Strictly blind: strips ALL model occupation predictions, seniority levels, and early-career
  scores before rendering to the reviewer.
- Balanced 60-ad diversity sample (zero repeated employers):
    12 Data / Analytics Engineering, 10 AI / ML & Data Science, 8 Analytics / BI,
    10 Software Engineering, 5 Cloud / DevOps / Security, 5 IT Support / Infrastructure,
    5 Boundary / Ambiguous cases, 5 Random open ads.
- Three clearly separated questions per ad:
    Q1: Primary occupation (+ optional secondary / Ambiguous / Insufficient info)
    Q2: Early-career accessibility (Profile B: education + 6-12m internship/practical experience)
    Q3 (Optional, separate from ground truth): Personal interest ("Would you personally apply?")
"""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import duckdb

from helpers.occupation_nlp import classify_occupation

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
OUT_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

QUOTAS: list[tuple[str, int, set[str]]] = [
    ("data_analytics_eng", 12, {"data_engineering", "analytics_engineering"}),
    ("ai_ml_ds", 10, {"ml_engineering", "applied_ai", "data_science"}),
    ("analytics_bi", 8, {"bi", "data_analysis"}),
    ("software_eng", 10, {"software", "python_backend", "fullstack", "frontend", "embedded", "architecture"}),
    ("cloud_devops_sec", 5, {"devops_cloud", "security"}),
    ("it_support_infra", 5, {"it_support", "it_infrastructure"}),
    ("boundary_ambiguous", 5, {"enterprise_applications", "ux_design", "it_management", "qa_test", "unknown"}),
]

_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>jobBricks Sprint 3.14.2 — 60-Ad Dual-Question Blind Review</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; max-width: 980px; margin: 1.4rem auto; padding: 0 1rem; background: #141210; color: #ece7df; line-height: 1.5; }
  header { border-bottom: 1px solid #302a24; padding-bottom: 0.7rem; margin-bottom: 0.9rem; display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.5rem; }
  h1 { font-size: 1.15rem; margin: 0; }
  .meta { color: #a79e93; font-size: 0.86rem; }
  .q-box { background: #1c1916; border: 1px solid #302a24; border-left: 3px solid #d97736; padding: 0.65rem 0.85rem; margin-bottom: 0.75rem; }
  .q-box.opt { border-left-color: #6b7280; }
  .ad-title { font-size: 1.12rem; font-weight: 600; margin-top: 0.5rem; }
  .ad-text { white-space: pre-wrap; background: #1c1916; border: 1px solid #302a24; padding: 0.9rem; max-height: 36vh; overflow-y: auto; font-size: 0.88rem; margin: 0.6rem 0 0.9rem; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.45rem; }
  button, select { background: #26221e; color: #ece7df; border: 1px solid #3f3831; padding: 0.4rem 0.7rem; cursor: pointer; font-size: 0.85rem; }
  button.active { background: #d97736; color: #141210; border-color: #d97736; font-weight: 600; }
  input[type=text], textarea { width: 100%; background: #1c1916; color: #ece7df; border: 1px solid #302a24; padding: 0.45rem; font-family: inherit; box-sizing: border-box; margin-top: 0.25rem; }
  .nav { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem; margin-top: 0.9rem; padding-top: 0.8rem; border-top: 1px solid #302a24; }
  .bar { height: 4px; background: #26221e; margin-bottom: 0.8rem; }
  .bar-fill { height: 100%; background: #d97736; transition: width 0.2s; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0.6rem; margin-top: 0.4rem; }
</style>
</head>
<body>
<header>
  <h1>Sprint 3.14.2 — Blind Occupational &amp; Early-Career Review (60 ads)</h1>
  <div class="meta" id="progress">0 / 60 complete</div>
</header>
<div class="bar"><div class="bar-fill" id="barFill" style="width:0%"></div></div>
<div class="meta">Shortcuts: 1–5 for Q2 early-career · ←/→ navigate · u undo · Zero model predictions shown.</div>
<div class="ad-title" id="adTitle"></div>
<div class="meta" id="adMeta"></div>
<div class="ad-text" id="adText"></div>

<div class="q-box">
  <strong>Q1 · Primary occupation</strong> (What is this role primarily?)
  <div class="grid2">
    <div>
      <label class="meta">Primary occupation (required):</label>
      <select id="occPrimary" style="width:100%;margin-top:0.2rem;">
        <option value="">-- Select primary occupation --</option>
        <option value="data_engineering">Data Engineering</option>
        <option value="analytics_engineering">Analytics Engineering</option>
        <option value="bi">BI Developer / Reporting</option>
        <option value="data_analysis">Data Analyst</option>
        <option value="data_science">Data Scientist</option>
        <option value="ml_engineering">ML / AI Engineer</option>
        <option value="applied_ai">Applied AI / LLM</option>
        <option value="software">Software / Backend Developer</option>
        <option value="fullstack">Fullstack Developer</option>
        <option value="frontend">Frontend / Web Developer</option>
        <option value="embedded">Embedded / Robotics</option>
        <option value="architecture">Software / Enterprise Architect</option>
        <option value="devops_cloud">Cloud / DevOps / SRE</option>
        <option value="security">Cybersecurity / InfoSec</option>
        <option value="qa_test">QA / Test Engineer</option>
        <option value="it_support">IT Support / Helpdesk / Application Support</option>
        <option value="it_infrastructure">IT Infrastructure / Sysadmin / DBA / Network</option>
        <option value="enterprise_applications">Enterprise Apps (ERP / CRM / M365 / Power Platform)</option>
        <option value="it_management">IT Management / PM / PO / Systemförvaltare</option>
        <option value="ux_design">UX / UI / Product Designer</option>
        <option value="non_it">Non-IT / Industrial / Unrelated</option>
        <option value="ambiguous">Ambiguous / Hybrid</option>
        <option value="insufficient_information">Insufficient information</option>
      </select>
    </div>
    <div>
      <label class="meta">Secondary occupation (optional):</label>
      <select id="occSecondary" style="width:100%;margin-top:0.2rem;">
        <option value="">-- None --</option>
        <option value="data_engineering">Data Engineering</option>
        <option value="analytics_engineering">Analytics Engineering</option>
        <option value="bi">BI Developer</option>
        <option value="data_analysis">Data Analyst</option>
        <option value="data_science">Data Scientist</option>
        <option value="ml_engineering">ML / AI Engineer</option>
        <option value="software">Software / Backend</option>
        <option value="devops_cloud">Cloud / DevOps</option>
        <option value="it_support">IT Support</option>
        <option value="it_infrastructure">IT Infrastructure</option>
        <option value="enterprise_applications">Enterprise Apps</option>
        <option value="it_management">IT Management</option>
      </select>
    </div>
  </div>
</div>

<div class="q-box">
  <strong>Q2 · Early-career accessibility (Profile B):</strong> Based on stated requirements, could a recent graduate with relevant education and 6–12 months of internship/practical experience reasonably qualify?
  <div class="btn-row" id="ecButtons">
    <button data-val="yes">1 · Yes</button>
    <button data-val="probably">2 · Probably</button>
    <button data-val="probably_not">3 · Probably not</button>
    <button data-val="no">4 · No</button>
    <button data-val="insufficient_information">5 · Insufficient info</button>
  </div>
</div>

<div class="q-box opt">
  <strong>Q3 · Personal interest (optional — kept strictly separate from model ground truth):</strong> Would you personally consider applying?
  <div class="btn-row" id="interestButtons">
    <button data-val="yes">Yes</button>
    <button data-val="maybe">Maybe</button>
    <button data-val="no">No</button>
  </div>
</div>

<div class="grid2">
  <div>
    <label class="meta">Optional supporting quote:</label>
    <input type="text" id="quoteInput" placeholder="Verbatim quote..." />
  </div>
  <div>
    <label class="meta">Optional note / reason:</label>
    <input type="text" id="noteInput" placeholder="e.g. support disguised as BI, 3+ yrs required..." />
  </div>
</div>

<div class="nav">
  <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
    <button id="prevBtn" type="button">← Prev</button>
    <button id="nextBtn" type="button">Next →</button>
    <button id="nextUnBtn" type="button">Next incomplete</button>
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
const KEY = 'jobbricks_sprint314_2_cal60_v1';
let labels = JSON.parse(localStorage.getItem(KEY) || '{}');
let historyStack = [];
let idx = 0;

function save() { localStorage.setItem(KEY, JSON.stringify(labels)); }
function isComplete(rec) { return Boolean(rec && rec.primary_occupation && rec.early_career_label); }

function render() {
  const it = ITEMS[idx];
  const cur = labels[it.canonical_job_id] || {};
  document.getElementById('adTitle').textContent = `${idx + 1}. ${it.title}`;
  document.getElementById('adMeta').textContent = `${it.employer_name || 'Unknown'} · ${it.source} · ${it.canonical_job_id}`;
  document.getElementById('adText').textContent = it.text_redacted || '(No full text)';
  document.getElementById('occPrimary').value = cur.primary_occupation || '';
  document.getElementById('occSecondary').value = cur.secondary_occupation || '';
  document.getElementById('quoteInput').value = cur.quote || '';
  document.getElementById('noteInput').value = cur.note || '';
  document.querySelectorAll('#ecButtons button').forEach(b => b.classList.toggle('active', b.dataset.val === cur.early_career_label));
  document.querySelectorAll('#interestButtons button').forEach(b => b.classList.toggle('active', b.dataset.val === cur.personal_interest));
  const done = Object.values(labels).filter(isComplete).length;
  document.getElementById('progress').textContent = `${done} / ${ITEMS.length} complete`;
  document.getElementById('barFill').style.width = `${(100 * done / Math.max(1, ITEMS.length)).toFixed(1)}%`;
}

function updateCur(patch) {
  const id = ITEMS[idx].canonical_job_id;
  historyStack.push({ id, prev: labels[id] ? { ...labels[id] } : null, idx });
  labels[id] = { ...(labels[id] || {}), ...patch, updated_at: new Date().toISOString() };
  save(); render();
}

function undo() {
  const last = historyStack.pop();
  if (!last) return;
  if (last.prev === null) delete labels[last.id];
  else labels[last.id] = last.prev;
  idx = last.idx;
  save(); render();
}

document.getElementById('occPrimary').addEventListener('change', e => updateCur({ primary_occupation: e.target.value }));
document.getElementById('occSecondary').addEventListener('change', e => updateCur({ secondary_occupation: e.target.value }));
document.querySelectorAll('#ecButtons button').forEach(b => b.addEventListener('click', () => updateCur({ early_career_label: b.dataset.val })));
document.querySelectorAll('#interestButtons button').forEach(b => b.addEventListener('click', () => updateCur({ personal_interest: b.dataset.val })));
document.getElementById('quoteInput').addEventListener('change', e => updateCur({ quote: e.target.value }));
document.getElementById('noteInput').addEventListener('change', e => updateCur({ note: e.target.value }));
document.getElementById('prevBtn').addEventListener('click', () => { idx = Math.max(0, idx - 1); render(); });
document.getElementById('nextBtn').addEventListener('click', () => { idx = Math.min(ITEMS.length - 1, idx + 1); render(); });
document.getElementById('nextUnBtn').addEventListener('click', () => {
  const n = ITEMS.findIndex((it, i) => i > idx && !isComplete(labels[it.canonical_job_id]));
  if (n >= 0) { idx = n; render(); }
});
document.getElementById('undoBtn').addEventListener('click', undo);
document.getElementById('importBtn').addEventListener('click', () => document.getElementById('importFile').click());
document.getElementById('importFile').addEventListener('change', e => {
  const f = e.target.files && e.target.files[0];
  if (!f) return;
  f.text().then(txt => {
    const arr = JSON.parse(txt);
    if (Array.isArray(arr)) {
      arr.forEach(r => { if (r && r.canonical_job_id) labels[r.canonical_job_id] = r; });
      save(); render();
    }
  });
});
document.getElementById('exportBtn').addEventListener('click', () => {
  const out = ITEMS.filter(it => labels[it.canonical_job_id]).map(it => ({
    canonical_job_id: it.canonical_job_id,
    ...labels[it.canonical_job_id],
  }));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' }));
  a.download = 'sprint314_2_calibration_60_labels.json';
  a.click();
});
document.addEventListener('keydown', e => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
  const map = { '1': 'yes', '2': 'probably', '3': 'probably_not', '4': 'no', '5': 'insufficient_information' };
  if (map[e.key]) { updateCur({ early_career_label: map[e.key] }); }
  else if (e.key === 'ArrowRight') { idx = Math.min(ITEMS.length - 1, idx + 1); render(); }
  else if (e.key === 'ArrowLeft') { idx = Math.max(0, idx - 1); render(); }
  else if (e.key === 'u' || e.key === 'U') { undo(); }
});
render();
</script>
</body>
</html>
"""


def build_calibration_60(seed: int = 3142) -> dict[str, object]:
    rng = random.Random(seed)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    rows = con.execute(
        """
        SELECT
            coalesce(a.canonical_job_id, a.job_ad_sk) AS cid,
            a.source,
            a.organisation_number,
            a.employer_as_written,
            a.title,
            coalesce(a.description, a.brief, '') AS body,
            a.occupation
        FROM silver.int_job_ad a
        WHERE a.is_data_it AND a.is_open AND NOT a.is_duplicate
          AND length(coalesce(a.description, a.brief, '')) >= 250
        ORDER BY cid
        """
    ).fetchall()
    con.close()

    # Exclude ads already reviewed in Sprint 3.14.1 calibration_50
    prev_ids: set[str] = set()
    cal50_path = OUT_DIR / "calibration_50.json"
    if cal50_path.exists():
        prev_ids = {str(x.get("canonical_job_id")) for x in json.loads(cal50_path.read_text(encoding="utf-8"))}

    candidates = []
    for cid, src, org_nr, emp, title, body, occ in rows:
        if str(cid) in prev_ids:
            continue
        res = classify_occupation(title or "", body or "", occupation=occ)
        emp_key = (org_nr or "").strip() or (emp or "").strip().casefold() or str(cid)
        text_sig = hashlib.sha256((body or "")[:300].encode("utf-8")).hexdigest()[:12]
        candidates.append(
            {
                "canonical_job_id": str(cid),
                "source": src,
                "employer_key": emp_key,
                "employer_name": emp or "Unknown",
                "title": title or "",
                "text_redacted": (body or "")[:4500],
                "text_sig": text_sig,
                "model_primary_role": res.primary_role,
                "model_role_family": res.role_family,
                "model_method": res.classification_method,
            }
        )

    rng.shuffle(candidates)
    selected: list[dict[str, object]] = []
    used_emps: set[str] = set()
    used_sigs: set[str] = set()
    used_ids: set[str] = set()

    for stratum, quota, role_set in QUOTAS:
        count = 0
        for c in candidates:
            if count >= quota:
                break
            if c["canonical_job_id"] in used_ids or c["employer_key"] in used_emps or c["text_sig"] in used_sigs:
                continue
            if c["model_primary_role"] in role_set:
                selected.append({**c, "stratum": stratum})
                used_ids.add(str(c["canonical_job_id"]))
                used_emps.add(str(c["employer_key"]))
                used_sigs.add(str(c["text_sig"]))
                count += 1

    # Remaining 5 random open ads (up to 60 total)
    for c in candidates:
        if len(selected) >= 60:
            break
        if c["canonical_job_id"] in used_ids or c["employer_key"] in used_emps or c["text_sig"] in used_sigs:
            continue
        selected.append({**c, "stratum": "random_open"})
        used_ids.add(str(c["canonical_job_id"]))
        used_emps.add(str(c["employer_key"]))
        used_sigs.add(str(c["text_sig"]))

    rng.shuffle(selected)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "calibration_60.json").write_text(
        json.dumps(selected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Strictly blind payload for HTML (ZERO model role/seniority/stratum fields!)
    blind_items = [
        {
            "canonical_job_id": x["canonical_job_id"],
            "title": x["title"],
            "employer_name": x["employer_name"],
            "source": x["source"],
            "text_redacted": x["text_redacted"],
        }
        for x in selected
    ]
    html = _HTML.replace("__ITEMS_JSON__", json.dumps(blind_items, ensure_ascii=False).replace("</", "<\\/"))
    (OUT_DIR / "calibration_review_60.html").write_text(html, encoding="utf-8")

    summary = {
        "n_selected": len(selected),
        "unique_employers": len(used_emps),
        "overlap_with_cal50": 0,
        "stratum_counts": dict(Counter(str(x["stratum"]) for x in selected)),
        "source_counts": dict(Counter(str(x["source"]) for x in selected)),
        "html_path": str(OUT_DIR / "calibration_review_60.html"),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    build_calibration_60()
