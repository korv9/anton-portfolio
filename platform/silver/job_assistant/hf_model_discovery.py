"""Sprint 3.14.5 Stage 1 — Live Hugging Face Hub Metadata & Licence Discovery (Zero Weight Downloads).

Queries `https://huggingface.co/api/models` and `https://huggingface.co/api/datasets` for:
- Recruitment-specific models (JobBERT-v2/v3, SkillSpan NER, ESCOXLM-R, job-level-classifier)
- General multilingual embeddings & lightweight rerankers (E5-small/base/large, BGE-M3, MiniLM, mMiniLM reranker)
- Swedish/Nordic models (KBLab Sentence-BERT Swedish, KBLab BERT)
- Zero-shot NLI & Small Language Models (MoritzLaurer mDeBERTa, Qwen2.5-3B/1.5B-Instruct)
- Public recruitment & skill datasets (SkillSpan, ESCO, TechWolf, JobTech)

Outputs `tmp/sprint314_eval/hf_discovery_registry.json` with verified model IDs, SHAs/revisions,
licences, downloads, tags, and explicit licence-screening decisions (`APPROVED`, `LICENCE_REJECTED`, `NOT_FOUND`).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

EXPLICIT_MODELS = [
    # Recruitment-specific
    ("TechWolf/JobBERT-v2", "occupation_embedding"),
    ("TechWolf/JobBERT-v3", "occupation_embedding"),
    ("jjzha/jobbert_skill_extraction", "skill_ner"),
    ("jjzha/jobbert_knowledge_extraction", "skill_ner"),
    ("jjzha/jobbert-base-cased", "occupation_encoder"),
    ("jjzha/escoxlmr_skill_extraction", "skill_ner"),
    ("tabiya/ESCOXLM-R", "esco_encoder"),
    ("qilun-ai/job-level-classifier", "seniority_classifier"),
    # General multilingual embeddings
    ("intfloat/multilingual-e5-small", "multilingual_embedding"),
    ("intfloat/multilingual-e5-base", "multilingual_embedding"),
    ("intfloat/multilingual-e5-large", "multilingual_embedding"),
    ("BAAI/bge-m3", "multilingual_embedding"),
    ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "multilingual_embedding"),
    ("Alibaba-NLP/gte-multilingual-base", "multilingual_embedding"),
    # Lightweight rerankers
    ("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "multilingual_reranker"),
    ("BAAI/bge-reranker-v2-m3", "multilingual_reranker"),
    # Swedish / Nordic
    ("KBLab/sentence-bert-swedish-cased", "swedish_embedding"),
    ("KBLab/bert-base-swedish-cased", "swedish_encoder"),
    ("KBLab/megatron-bert-large-swedish-cased-165k", "swedish_encoder"),
    # Zero-shot NLI & SLMs
    ("MoritzLaurer/mDeBERTa-v3-base-mnli-xnli", "zero_shot_nli"),
    ("Qwen/Qwen2.5-3B-Instruct", "slm_extraction"),
    ("Qwen/Qwen2.5-1.5B-Instruct", "slm_extraction"),
    ("HuggingFaceTB/SmolLM2-1.7B-Instruct", "slm_extraction"),
]

SEARCH_QUERIES = [
    "jobbert",
    "esco skill",
    "skill extraction job",
    "occupation classification",
    "job seniority",
    "resume job matching",
    "swedish sentence",
]

EXPLICIT_DATASETS = [
    "jjzha/skillspan",
    "TechWolf/anonymous-working-histories",
    "jensjorisdecorte/anonymous-working-histories",
    "TechWolf/ESCO-skill-extraction",
    "jacob-hugging-face/job-descriptions",
]

PERMISSIVE_LICENCES = {"mit", "apache-2.0", "bsd-3-clause", "bsd-2-clause", "cc-by-4.0", "cc-by-sa-4.0", "cc0-1.0", "mpl-2.0"}


def _get_json(url: str) -> dict | list | None:
    req = urllib.request.Request(url, headers={"User-Agent": "jobBricks-research/3.14.5"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None


def _extract_licence(info: dict) -> str:
    card = info.get("cardData") or {}
    lic = card.get("license")
    if isinstance(lic, list):
        lic = ",".join(str(x) for x in lic)
    if lic:
        return str(lic).lower()
    for t in info.get("tags") or []:
        if isinstance(t, str) and t.startswith("license:"):
            return t.split(":", 1)[1].lower()
    return "unknown"


def _screen_licence(model_id: str, lic: str) -> str:
    if "qilun-ai" in model_id.lower() or "other" in lic or "non-commercial" in lic or "cc-by-nc" in lic:
        return "LICENCE_REJECTED"
    if any(p in lic for p in PERMISSIVE_LICENCES):
        return "APPROVED"
    return "NEEDS_MANUAL_REVIEW"


def main() -> None:
    models_out: list[dict[str, object]] = []
    seen: set[str] = set()

    for mid, category in EXPLICIT_MODELS:
        seen.add(mid)
        info = _get_json(f"https://huggingface.co/api/models/{urllib.parse.quote(mid, safe='/')}")
        if not isinstance(info, dict):
            models_out.append({"model_id": mid, "category": category, "status": "NOT_FOUND"})
            continue
        lic = _extract_licence(info)
        card = info.get("cardData") or {}
        langs = card.get("language") or []
        if isinstance(langs, str):
            langs = [langs]
        models_out.append({
            "model_id": mid,
            "category": category,
            "status": _screen_licence(mid, lic),
            "sha": str(info.get("sha") or "")[:12],
            "licence": lic,
            "downloads": int(info.get("downloads") or 0),
            "likes": int(info.get("likes") or 0),
            "pipeline_tag": info.get("pipeline_tag"),
            "library_name": info.get("library_name"),
            "languages": langs[:10],
            "gated": bool(info.get("gated")),
            "has_safetensors": any(
                isinstance(s, dict) and str(s.get("rfilename", "")).endswith(".safetensors")
                for s in (info.get("siblings") or [])
            ),
            "has_onnx": any(
                isinstance(s, dict) and str(s.get("rfilename", "")).endswith(".onnx")
                for s in (info.get("siblings") or [])
            ),
        })

    # Live Hub search for additional recruitment/ESCO/Swedish candidates
    discovered_extra: list[dict[str, object]] = []
    for q in SEARCH_QUERIES:
        url = f"https://huggingface.co/api/models?search={urllib.parse.quote(q)}&sort=downloads&direction=-1&limit=8"
        res = _get_json(url)
        if not isinstance(res, list):
            continue
        for item in res:
            mid = str(item.get("id") or "")
            if not mid or mid in seen:
                continue
            seen.add(mid)
            lic = _extract_licence(item)
            discovered_extra.append({
                "model_id": mid,
                "search_query": q,
                "status": _screen_licence(mid, lic),
                "licence": lic,
                "downloads": int(item.get("downloads") or 0),
                "pipeline_tag": item.get("pipeline_tag"),
            })

    # Public datasets discovery
    datasets_out: list[dict[str, object]] = []
    for did in EXPLICIT_DATASETS:
        info = _get_json(f"https://huggingface.co/api/datasets/{urllib.parse.quote(did, safe='/')}")
        if not isinstance(info, dict):
            datasets_out.append({"dataset_id": did, "status": "NOT_FOUND"})
            continue
        lic = _extract_licence(info)
        datasets_out.append({
            "dataset_id": did,
            "status": "AVAILABLE",
            "licence": lic,
            "downloads": int(info.get("downloads") or 0),
            "likes": int(info.get("likes") or 0),
            "tags": [t for t in (info.get("tags") or []) if isinstance(t, str) and not t.startswith("arxiv:")][:8],
        })

    registry = {
        "total_explicit_checked": len(models_out),
        "total_search_discovered": len(discovered_extra),
        "total_unique_models": len(models_out) + len(discovered_extra),
        "explicit_models": models_out,
        "discovered_extra": discovered_extra,
        "datasets": datasets_out,
    }
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "hf_discovery_registry.json").write_text(
        json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({
        "total_unique_models": registry["total_unique_models"],
        "explicit_summary": [
            {k: m.get(k) for k in ("model_id", "category", "status", "licence", "downloads", "has_onnx")}
            for m in models_out
        ],
        "datasets": datasets_out,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
