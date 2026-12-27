"""Standalone local blind calibration review interface (Sprint 3.14.1, 50-example batch).

Generates a self-contained offline HTML file (`tmp/sprint314_eval/calibration_review_50.html`) with:
  - Exact calibration question for Profile B (education + 6-12m internship/practical experience).
  - 5-point scale: Yes (1), Probably (2), Probably not (3), No (4), Insufficient information (5).
  - Keyboard shortcuts (1-5, ArrowLeft/ArrowRight, u = undo), localStorage auto-save,
    JSON export AND import of previous annotations, optional quote capture & rejection reason.
  - Strictly blind: strips model scores, rankings, labels, and stratum tags before rendering.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT_CAL_JSON = Path("tmp/sprint314_eval/calibration_50.json")
DEFAULT_OUT_HTML = Path("tmp/sprint314_eval/calibration_review_50.html")

_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>jobBricks Sprint 3.14.1 — 50-Ad Blind Calibration Review</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; max-width: 960px; margin: 1.5rem auto; padding: 0 1rem; background: #141210; color: #ece7df; line-height: 1.5; }
  header { border-bottom: 1px solid #302a24; padding-bottom: 0.75rem; margin-bottom: 1rem; display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.5rem; }
  h1 { font-size: 1.15rem; margin: 0; }
  .meta { color: #a79e93; font-size: 0.88rem; }
  .question { background: #1c1916; border-left: 3px solid #d97736; padding: 0.65rem 0.85rem; margin-bottom: 1rem; font-size: 0.94rem; }
  .ad-title { font-size: 1.12rem; font-weight: 600; }
  .ad-text { white-space: pre-wrap; background: #1c1916; border: 1px solid #302a24; padding: 0.9rem; max-height: 44vh; overflow-y: auto; font-size: 0.9rem; margin: 0.65rem 0 1rem; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 0.45rem; margin-bottom: 0.75rem; }
  button { background: #26221e; color: #ece7df; border: 1px solid #3f3831; padding: 0.45rem 0.75rem; cursor: pointer; font-size: 0.88rem; }
  button.active { background: #d97736; color: #141210; border-color: #d97736; font-weight: 600; }
  input[type=text], textarea { width: 100%; background: #1c1916; color: #ece7df; border: 1px solid #302a24; padding: 0.45rem; font-family: inherit; box-sizing: border-box; margin-top: 0.25rem; }
  .nav { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem; margin-top: 1rem; padding-top: 0.85rem; border-top: 1px solid #302a24; }
  .bar { height: 4px; background: #26221e; margin-bottom: 1rem; }
  .bar-fill { height: 100%; background: #d97736; transition: width 0.2s; }
</style>
</head>
<body>
<header>
  <h1>Blind Early-Career Calibration (50 diverse ads)</h1>
  <div class="meta" id="progress">0 / 0</div>
</header>
<div class="bar"><div class="bar-fill" id="barFill" style="width:0%"></div></div>
<div class="question">
  <strong>Review question:</strong> Based on the stated experience requirements, could a recent graduate with relevant education and 6–12 months of internship experience reasonably qualify for this position?
  <div class="meta">Shortcuts: 1–5 label · ←/→ navigate · u undo · No model predictions shown.</div>
</div>
<div class="ad-title" id="adTitle"></div>
<div class="meta" id="adMeta"></div>
<div class="ad-text" id="adText"></div>
<div class="btn-row" id="labelButtons">
  <button data-val="yes">1 · Yes</button>
  <button data-val="probably">2 · Probably</button>
  <button data-val="probably_not">3 · Probably not</button>
  <button data-val="no">4 · No</button>
  <button data-val="insufficient_information">5 · Insufficient information</button>
</div>
<div>
  <label class="meta">Optional supporting quote (select text above and click Capture):</label>
  <div style="display:flex;gap:0.4rem;">
    <input type="text" id="quoteInput" placeholder="Verbatim quote from ad..." />
    <button id="captureBtn" type="button">Capture</button>
  </div>
</div>
<div style="margin-top:0.5rem;">
  <label class="meta">Optional rejection reason / note:</label>
  <textarea id="noteInput" rows="2" placeholder="e.g. mandatory 3+ yrs, architecture ownership, generic culture phrase..."></textarea>
</div>
<div class="nav">
  <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
    <button id="prevBtn" type="button">← Prev</button>
    <button id="nextBtn" type="button">Next →</button>
    <button id="nextUnBtn" type="button">Next unlabelled</button>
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
const KEY = 'jobbricks_sprint314_1_cal50_v1';
let labels = JSON.parse(localStorage.getItem(KEY) || '{}');
let historyStack = [];
let idx = 0;

function save() { localStorage.setItem(KEY, JSON.stringify(labels)); }

function render() {
  const it = ITEMS[idx];
  const cur = labels[it.canonical_job_id] || {};
  document.getElementById('adTitle').textContent = `${idx + 1}. ${it.title}`;
  document.getElementById('adMeta').textContent = `${it.employer_name || 'Unknown'} · ${it.role_family} · ${it.source} · ${it.canonical_job_id}`;
  document.getElementById('adText').textContent = it.text_redacted || '(No full text)';
  document.getElementById('quoteInput').value = cur.quote || '';
  document.getElementById('noteInput').value = cur.note || '';
  document.querySelectorAll('#labelButtons button').forEach(b => b.classList.toggle('active', b.dataset.val === cur.label));
  const done = Object.values(labels).filter(v => v && v.label).length;
  document.getElementById('progress').textContent = `${done} / ${ITEMS.length} labelled`;
  document.getElementById('barFill').style.width = `${(100 * done / Math.max(1, ITEMS.length)).toFixed(1)}%`;
}

function updateCur(patch) {
  const id = ITEMS[idx].canonical_job_id;
  historyStack.push({ id, prev: labels[id] ? { ...labels[id] } : null, idx });
  labels[id] = { ...(labels[id] || {}), ...patch, updated_at: new Date().toISOString() };
  save();
  render();
}

function undo() {
  const last = historyStack.pop();
  if (!last) return;
  if (last.prev === null) delete labels[last.id];
  else labels[last.id] = last.prev;
  idx = last.idx;
  save();
  render();
}

document.querySelectorAll('#labelButtons button').forEach(b => b.addEventListener('click', () => updateCur({ label: b.dataset.val })));
document.getElementById('captureBtn').addEventListener('click', () => {
  const s = window.getSelection().toString().trim();
  if (s) updateCur({ quote: s.slice(0, 240) });
});
document.getElementById('quoteInput').addEventListener('change', e => updateCur({ quote: e.target.value }));
document.getElementById('noteInput').addEventListener('change', e => updateCur({ note: e.target.value }));
document.getElementById('prevBtn').addEventListener('click', () => { idx = Math.max(0, idx - 1); render(); });
document.getElementById('nextBtn').addEventListener('click', () => { idx = Math.min(ITEMS.length - 1, idx + 1); render(); });
document.getElementById('nextUnBtn').addEventListener('click', () => {
  const n = ITEMS.findIndex((it, i) => i > idx && !(labels[it.canonical_job_id] && labels[it.canonical_job_id].label));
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
  const out = ITEMS.filter(it => labels[it.canonical_job_id] && labels[it.canonical_job_id].label).map(it => ({
    canonical_job_id: it.canonical_job_id,
    ...labels[it.canonical_job_id],
  }));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' }));
  a.download = 'sprint314_1_calibration_50_labels.json';
  a.click();
});
document.addEventListener('keydown', e => {
  if (['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;
  const map = { '1': 'yes', '2': 'probably', '3': 'probably_not', '4': 'no', '5': 'insufficient_information' };
  if (map[e.key]) { updateCur({ label: map[e.key] }); }
  else if (e.key === 'ArrowRight') { idx = Math.min(ITEMS.length - 1, idx + 1); render(); }
  else if (e.key === 'ArrowLeft') { idx = Math.max(0, idx - 1); render(); }
  else if (e.key === 'u' || e.key === 'U') { undo(); }
});
render();
</script>
</body>
</html>
"""


def build_calibration_html(in_json: Path = DEFAULT_CAL_JSON, out_html: Path = DEFAULT_OUT_HTML) -> Path:
    items = json.loads(in_json.read_text(encoding="utf-8"))
    # Strip stratum/scores completely so reviewer is 100% blind!
    blind = [
        {
            "canonical_job_id": it["canonical_job_id"],
            "title": it["title"],
            "employer_name": it.get("employer_name") or "",
            "role_family": it.get("role_family") or "",
            "source": it.get("source") or "",
            "text_redacted": it.get("text_redacted") or "",
        }
        for it in items
    ]
    out_html.parent.mkdir(parents=True, exist_ok=True)
    html = _HTML.replace("__ITEMS_JSON__", json.dumps(blind, ensure_ascii=False).replace("</", "<\\/"))
    out_html.write_bytes(html.encode("utf-8"))
    return out_html


if __name__ == "__main__":
    p = build_calibration_html()
    print(f"Built 50-ad blind calibration interface: {p}")
