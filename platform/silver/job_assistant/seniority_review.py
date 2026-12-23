"""A local page for reviewing the level of job ads by hand, blind to every prediction (Sprint 3.12).

    python platform/silver/job_assistant/seniority_review.py build --ads <ads.parquet> --out <review.html>
    python platform/silver/job_assistant/seniority_review.py merge --labels <review.json> --out <human.parquet>

`ads` has the columns id, title and text. The page is one file that needs no server: it saves progress in
the browser and exports JSON. It holds ad texts, so keep it out of the repository. No prediction is written
into the page, not even hidden. The guide is docs/platform/seniority-nlp/annotation-guide.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

GUIDE_VERSION = 2
FIELDS = {
    "level": ("junior", "mid", "senior", "multiple", "insufficient"),
    "access": ("welcomes", "possible", "experience", "extensive", "insufficient"),
    "type": ("employment", "graduate_program", "trainee", "internship", "lia", "thesis", "other"),
}
PAGE = """<!doctype html><html lang="sv"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Annonsgranskning</title><style>
body{font:16px/1.5 system-ui;margin:0;color:#1d1b19;background:#faf8f5}main{max-width:72ch;margin:auto;padding:1rem 1rem 17rem}
#t{white-space:pre-wrap}footer{position:fixed;inset:auto 0 0;background:#fff;border-top:1px solid #ccc;padding:.6rem 1rem}
footer>div{max-width:72ch;margin:auto}fieldset{border:0;padding:0;margin:0 0 .3rem}legend{font-size:.8rem;color:#666}
button,label{font:inherit;padding:.3rem .6rem;margin:0 .2rem .2rem 0;border:1px solid #bbb;background:#fff;border-radius:4px;display:inline-block;cursor:pointer}
label:has(:checked){background:#1d1b19;color:#fff}label input{position:absolute;opacity:0}label:has(:focus-visible),button:focus-visible{outline:3px solid #5b75a8}
</style><main><p id="n" aria-live="polite"></p><h1 id="h"></h1><div id="t"></div></main><footer><div><div id="f"></div>
<label><input type="checkbox" id="a"> Osäker</label><button id="e">Markerad text är beviset</button> <small id="q"></small><br>
<button id="p">Föregående</button><button id="s">Hoppa över</button><button id="x">Nästa</button><button id="d">Ladda ner JSON</button></div></footer>
<script type="application/json" id="ads">__ADS__</script><script>
const ADS=JSON.parse(document.getElementById('ads').textContent),F=__FIELDS__,KEY='seniority-review-__BATCH__',$=i=>document.getElementById(i)
let L=JSON.parse(localStorage.getItem(KEY)||'{}'),i=Math.max(0,ADS.findIndex(a=>!L[a.id]?.level))
const names={level:'Nivå',access:'Öppen för nya i yrket',type:'Typ'}
for(const [k,v] of Object.entries(F)){const f=document.createElement('fieldset');f.innerHTML='<legend>'+names[k]+'</legend>'+v.map(o=>`<label><input type="radio" name="${k}" value="${o}">${o}</label>`).join('');$('f').append(f)}
const cur=()=>L[ADS[i].id]??={},save=()=>localStorage.setItem(KEY,JSON.stringify(L))
function show(){const a=ADS[i],r=L[a.id]||{};$('h').textContent=a.title;$('t').textContent=a.text;$('a').checked=!!r.ambiguous;$('q').textContent=r.evidence||''
document.querySelectorAll('input[type=radio]').forEach(e=>e.checked=r[e.name]===e.value)
$('n').textContent=`${i+1} av ${ADS.length}, ${Object.values(L).filter(x=>x.level).length} klara, ${Object.values(L).filter(x=>x.skipped&&!x.level).length} överhoppade`;scrollTo(0,0)}
const go=n=>{i=(n+ADS.length)%ADS.length;show()}
$('f').onchange=e=>{cur()[e.target.name]=e.target.value;delete cur().skipped;cur().at=new Date().toISOString();save()}
$('a').onchange=e=>{cur().ambiguous=e.target.checked;save()}
$('e').onclick=()=>{const s=getSelection().toString().trim();if(s&&ADS[i].text.includes(s)){cur().evidence=s.slice(0,300);save();$('q').textContent=cur().evidence}}
$('p').onclick=()=>go(i-1);$('x').onclick=()=>go(i+1)
$('s').onclick=()=>{cur().skipped=true;save();const n=ADS.findIndex((a,k)=>k>i&&!L[a.id]?.level);go(n<0?i+1:n)}
$('d').onclick=()=>{const b=new Blob([JSON.stringify({batch:'__BATCH__',guide:__GUIDE__,method:'human',labels:L},null,1)],{type:'application/json'}),u=URL.createObjectURL(b);Object.assign(document.createElement('a'),{href:u,download:'review-__BATCH__.json'}).click();URL.revokeObjectURL(u)}
show()</script></html>"""


def build(ads: pd.DataFrame) -> str:
    """The page. Only id, title and text are written into it, so a label in `ads` cannot leak."""
    rows = ads[["id", "title", "text"]].astype(str).to_dict("records")
    batch = hashlib.sha256("".join(r["id"] for r in rows).encode()).hexdigest()[:8]
    # "<" is escaped inside the JSON: an ad that contains "</script>" stays text.
    data = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
    page = PAGE.replace("__FIELDS__", json.dumps(FIELDS)).replace("__BATCH__", batch).replace("__GUIDE__", str(GUIDE_VERSION))
    return page.replace("__ADS__", data)


def merge(found: dict) -> pd.DataFrame:
    """The finished labels of an exported file, with their provenance; unfinished ads are left out."""
    if found.get("method") != "human":
        raise ValueError("not an export of the review page")
    rows = []
    for ad, r in found["labels"].items():
        if not r.get("level"):
            continue
        for field, allowed in FIELDS.items():
            if r.get(field) is not None and r[field] not in allowed:
                raise ValueError(f"{field} has an unknown value")
        rows.append({"id": ad, **{f: r.get(f) for f in FIELDS}, "ambiguous": bool(r.get("ambiguous")), "evidence": r.get("evidence"),
                     "reviewed_at": r.get("at"), "method": "human", "guide_version": found["guide"], "batch": found["batch"]})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["build", "merge"])
    ap.add_argument("--ads", type=Path)
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.action == "build":
        args.out.write_text(build(pd.read_parquet(args.ads)), encoding="utf-8", newline="\n")
    else:
        merge(json.loads(args.labels.read_text(encoding="utf-8"))).to_parquet(args.out)


if __name__ == "__main__":
    main()
