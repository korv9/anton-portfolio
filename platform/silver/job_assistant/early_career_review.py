"""Standalone local blind human review interface for Sprint 3.14 Early Career Accessibility (150 high-value ads).

Generates a single self-contained HTML file (no backend, no network calls, localStorage persistence,
JSON export) showing original redacted advertisement text WITHOUT model predictions so the reviewer
can independently label accessibility for Profile B (early-career, 6-12m internship/practical exp).
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT_TEST_SET = Path("tmp/sprint314_eval/test_set.json")
DEFAULT_OUT_HTML = Path("tmp/sprint314_eval/human_review.html")

_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>jobBricks Sprint 3.14 — Blind Early-Career Accessibility Review</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; background: #141210; color: #ece7df; line-height: 1.5; }
  header { border-bottom: 1px solid #302a24; padding-bottom: 1rem; margin-bottom: 1.5rem; display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.5rem; }
  h1 { font-size: 1.25rem; margin: 0; }
  .meta { color: #a79e93; font-size: 0.9rem; }
  .ad-head { margin-bottom: 0.75rem; }
  .ad-title { font-size: 1.15rem; font-weight: 600; }
  .ad-text { white-space: pre-wrap; background: #1c1916; border: 1px solid #302a24; padding: 1rem; max-height: 46vh; overflow-y: auto; font-size: 0.92rem; margin: 0.75rem 0 1rem; }
  .controls { display: grid; gap: 0.75rem; border-top: 1px solid #302a24; padding-top: 1rem; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 0.5rem; }
  button { background: #26221e; color: #ece7df; border: 1px solid #3f3831; padding: 0.5rem 0.85rem; cursor: pointer; font-size: 0.9rem; }
  button.active { background: #d97736; color: #141210; border-color: #d97736; font-weight: 600; }
  textarea, input[type=text] { width: 100%; background: #1c1916; color: #ece7df; border: 1px solid #302a24; padding: 0.5rem; font-family: inherit; box-sizing: border-box; }
  .nav { display: flex; justify-content: space-between; align-items: center; margin-top: 1rem; padding-top: 1rem; border-top: 1px solid #302a24; }
  .rubric { font-size: 0.85rem; color: #b7afa4; margin: 0 0 1rem; }
</style>
</head>
<body>
<header>
  <h1>Blind Early-Career Review (Profile B: education + 6–12m internship/practical exp)</h1>
  <div class="meta" id="progress">0 / 0 labelled</div>
</header>
<p class="rubric">
  Blind protocol: no model predictions are shown. Judge whether a candidate with relevant completed education and 6–12 months of internship/practical experience (Profile B) can realistically satisfy the stated requirements.
</p>
<div class="ad-head">
  <div class="ad-title" id="adTitle"></div>
  <div class="meta" id="adMeta"></div>
</div>
<div class="ad-text" id="adText"></div>
<div class="controls">
  <div class="btn-row" id="labelButtons">
    <button data-val="accessible">Accessible</button>
    <button data-val="possibly_accessible">Possibly accessible</button>
    <button data-val="inaccessible">Inaccessible</button>
    <button data-val="insufficient_evidence">Insufficient evidence</button>
  </div>
  <div>
    <label class="meta">Supporting quote (select text above and click "Capture selection", or paste):</label>
    <div style="display:flex;gap:0.5rem;margin-top:0.25rem;">
      <input type="text" id="quoteInput" placeholder="Verbatim supporting quote from ad..." />
      <button id="captureBtn" type="button">Capture selection</button>
    </div>
  </div>
  <div>
    <label class="meta">Optional note (e.g., contradiction, Profile A/C nuance):</label>
    <textarea id="noteInput" rows="2" placeholder="Optional comment..."></textarea>
  </div>
</div>
<div class="nav">
  <div>
    <button id="prevBtn" type="button">← Previous</button>
    <button id="nextBtn" type="button">Next →</button>
    <button id="nextUnlabelledBtn" type="button">Next unlabelled</button>
  </div>
  <div>
    <button id="exportBtn" type="button">Export JSON</button>
  </div>
</div>
<script>
const ITEMS = __ITEMS_JSON__;
const STORAGE_KEY = 'jobbricks_sprint314_blind_review_v1';
let labels = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
let idx = 0;

function save() { localStorage.setItem(STORAGE_KEY, JSON.stringify(labels)); }

function render() {
  const item = ITEMS[idx];
  const cur = labels[item.canonical_job_id] || {};
  document.getElementById('adTitle').textContent = `${idx + 1}. ${item.title}`;
  document.getElementById('adMeta').textContent = `${item.employer_name || 'Unknown employer'} · ${item.role_family} · ${item.source} · ID: ${item.canonical_job_id}`;
  document.getElementById('adText').textContent = item.text_redacted || '(No full text)';
  document.getElementById('quoteInput').value = cur.quote || '';
  document.getElementById('noteInput').value = cur.note || '';
  document.querySelectorAll('#labelButtons button').forEach(b => {
    b.classList.toggle('active', b.dataset.val === cur.label);
  });
  const done = Object.values(labels).filter(v => v && v.label).length;
  document.getElementById('progress').textContent = `${done} / ${ITEMS.length} labelled`;
}

function updateCur(patch) {
  const id = ITEMS[idx].canonical_job_id;
  labels[id] = { ...(labels[id] || {}), ...patch, updated_at: new Date().toISOString() };
  save();
  render();
}

document.querySelectorAll('#labelButtons button').forEach(b => {
  b.addEventListener('click', () => updateCur({ label: b.dataset.val }));
});
document.getElementById('captureBtn').addEventListener('click', () => {
  const sel = window.getSelection().toString().trim();
  if (sel) updateCur({ quote: sel.slice(0, 240) });
});
document.getElementById('quoteInput').addEventListener('change', e => updateCur({ quote: e.target.value }));
document.getElementById('noteInput').addEventListener('change', e => updateCur({ note: e.target.value }));
document.getElementById('prevBtn').addEventListener('click', () => { idx = Math.max(0, idx - 1); render(); });
document.getElementById('nextBtn').addEventListener('click', () => { idx = Math.min(ITEMS.length - 1, idx + 1); render(); });
document.getElementById('nextUnlabelledBtn').addEventListener('click', () => {
  const next = ITEMS.findIndex((it, i) => i > idx && !(labels[it.canonical_job_id] && labels[it.canonical_job_id].label));
  if (next >= 0) { idx = next; render(); }
});
document.getElementById('exportBtn').addEventListener('click', () => {
  const out = ITEMS.filter(it => labels[it.canonical_job_id] && labels[it.canonical_job_id].label).map(it => ({
    canonical_job_id: it.canonical_job_id,
    ...labels[it.canonical_job_id],
  }));
  const blob = new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'sprint314_human_labels.json';
  a.click();
});
render();
</script>
</body>
</html>
"""


def build_review_html(test_set_path: Path = DEFAULT_TEST_SET, out_html: Path = DEFAULT_OUT_HTML, limit: int = 150) -> Path:
    items = json.loads(test_set_path.read_text(encoding="utf-8"))
    # Prioritize uncertain, contradictory, and top-ranked ads — strip ALL predictions before embedding!
    ranked = sorted(items, key=lambda x: (0 if x.get("hard_barriers") and x.get("evidence_text") else 1, -abs(float(x.get("ltr_score") or 0.0))))
    blind = [
        {
            "canonical_job_id": it["canonical_job_id"],
            "title": it["title"],
            "employer_name": it["employer_name"],
            "role_family": it["role_family"],
            "source": it["source"],
            "text_redacted": it["text_redacted"],
        }
        for it in ranked[:limit]
    ]
    out_html.parent.mkdir(parents=True, exist_ok=True)
    html = _HTML_TEMPLATE.replace("__ITEMS_JSON__", json.dumps(blind, ensure_ascii=False).replace("</", "<\\/"))
    out_html.write_text(html, encoding="utf-8")
    return out_html


if __name__ == "__main__":
    p = build_review_html()
    print(f"Built blind human review interface: {p}")
