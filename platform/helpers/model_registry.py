"""Canonical ML/NLP Model Registry & Governance Guard for jobBricks (Sprint 3.14.5).

Single source of truth for pinned pretrained & classical model metadata, verified licences,
`trust_remote_code=False` enforcement, and deployment status (`PRODUCTION`, `OFFLINE_OPTIONAL`,
`SHADOW`, `LICENCE_REJECTED`, `NO_GO`).
"""
from __future__ import annotations

from dataclasses import dataclass

REGISTRY_VERSION = "3.14.5-registry-v1"


@dataclass(frozen=True)
class ModelEntry:
    model_id: str
    task: str
    provider: str
    licence: str
    params: str
    status: str  # PRODUCTION | OFFLINE_OPTIONAL | SHADOW | NO_GO | LICENCE_REJECTED
    languages: tuple[str, ...]
    has_onnx: bool = False
    trust_remote_code: bool = False
    revision: str = "pinned-via-hf-hub"
    notes: str = ""


MODEL_REGISTRY: tuple[ModelEntry, ...] = (
    ModelEntry(
        model_id="jobbricks/occupation-nlp-v1",
        task="occupation_classification",
        provider="local_deterministic",
        licence="MIT",
        params="0 (rules)",
        status="PRODUCTION",
        languages=("sv", "en"),
        notes="Responsibility-aware 8-family / 21-role hierarchy + canonical evidence aggregation.",
    ),
    ModelEntry(
        model_id="jobbricks/bm25f-retrieval-v1",
        task="lexical_retrieval",
        provider="local_deterministic",
        licence="MIT",
        params="0 (BM25F)",
        status="PRODUCTION",
        languages=("sv", "en"),
        notes="Field-weighted BM25F (title 2.5x) with C#/C++/.NET tokenization and negative constraints.",
    ),
    ModelEntry(
        model_id="jobbricks/job-content-skills-v1",
        task="skill_extraction",
        provider="local_deterministic",
        licence="MIT",
        params="0 (regex)",
        status="PRODUCTION",
        languages=("sv", "en"),
        notes="RE2-safe 203-skill dictionary; superior precision on short tokens (C, C#, C++, R, Go, .NET, dbt).",
    ),
    ModelEntry(
        model_id="intfloat/multilingual-e5-small",
        task="multilingual_embedding",
        provider="huggingface",
        licence="MIT",
        params="118M",
        status="OFFLINE_OPTIONAL",
        languages=("sv", "en", "multilingual"),
        has_onnx=True,
        revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
        notes="Pareto-optimal single shared 384-dim encoder (2.4x smaller than E5-base); ONNX & Int8 (~1.0 MB) ready.",
    ),
    ModelEntry(
        model_id="intfloat/multilingual-e5-base",
        task="multilingual_embedding",
        provider="huggingface",
        licence="MIT",
        params="278M",
        status="OFFLINE_OPTIONAL",
        languages=("sv", "en", "multilingual"),
        has_onnx=True,
        notes="768-dim reference multilingual encoder; powers UMAP map and Int8 (2.01 MB) offline retrieval.",
    ),
    ModelEntry(
        model_id="BAAI/bge-m3",
        task="multilingual_embedding",
        provider="huggingface",
        licence="MIT",
        params="568M",
        status="OFFLINE_OPTIONAL",
        languages=("sv", "en", "multilingual"),
        has_onnx=True,
        notes="1024-dim SOTA multilingual encoder; benchmarked against E5-base and E5-small.",
    ),
    ModelEntry(
        model_id="TechWolf/JobBERT-v3",
        task="occupation_embedding",
        provider="huggingface",
        licence="MIT",
        params="118M",
        status="SHADOW",
        languages=("en", "de", "es", "zh"),
        notes="Recruitment-specific title/job encoder; evaluated empirically on Swedish ads.",
    ),
    ModelEntry(
        model_id="KBLab/sentence-bert-swedish-cased",
        task="swedish_embedding",
        provider="huggingface",
        licence="Apache-2.0",
        params="124M",
        status="SHADOW",
        languages=("sv",),
        notes="National Library of Sweden sentence encoder; Swedish-only.",
    ),
    ModelEntry(
        model_id="jjzha/escoxlmr_skill_extraction",
        task="skill_ner",
        provider="huggingface",
        licence="Apache-2.0",
        params="278M",
        status="SHADOW",
        languages=("en", "multilingual"),
        notes="ESCO XLM-R token classifier; benchmarked against deterministic tech dictionary.",
    ),
    ModelEntry(
        model_id="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
        task="multilingual_reranker",
        provider="huggingface",
        licence="Apache-2.0",
        params="118M",
        status="SHADOW",
        languages=("sv", "en", "multilingual"),
        has_onnx=True,
        notes="Lightweight multilingual cross-encoder (10x smaller than BGE-reranker-v2-m3).",
    ),
    ModelEntry(
        model_id="BAAI/bge-reranker-v2-m3",
        task="multilingual_reranker",
        provider="huggingface",
        licence="Apache-2.0",
        params="568M",
        status="NO_GO",
        languages=("sv", "en", "multilingual"),
        notes="Rejected for online serving due to latency/GPU cost vs borderline NDCG@10 gain.",
    ),
    ModelEntry(
        model_id="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",
        task="zero_shot_nli",
        provider="huggingface",
        licence="MIT",
        params="278M",
        status="NO_GO",
        languages=("sv", "en", "multilingual"),
        has_onnx=True,
        notes="Rejected after Sprint 3.14.7 200-ad real corpus evaluation (0.3206 ROC-AUC zero-shot NLI).",
    ),
    ModelEntry(
        model_id="Qwen/Qwen2.5-1.5B-Instruct",
        task="slm_extraction",
        provider="huggingface",
        licence="Apache-2.0",
        params="1.5B",
        status="SHADOW",
        languages=("sv", "en", "multilingual"),
        notes="Apache-2.0 small language model evaluated for structured requirement JSON extraction.",
    ),
    ModelEntry(
        model_id="Qwen/Qwen2.5-7B-Instruct",
        task="teacher_requirement_extraction",
        provider="huggingface",
        licence="Apache-2.0",
        params="7.6B",
        status="SHADOW",
        languages=("sv", "en", "multilingual"),
        notes="Offline teacher for Sprint 3.14.7 structured JSON requirement extraction & monotonic student distillation.",
    ),
    ModelEntry(
        model_id="jobbricks/early-career-v2",
        task="early_career_accessibility",
        provider="local_deterministic",
        licence="MIT",
        params="0 (multidimensional rules)",
        status="OFFLINE_OPTIONAL",
        languages=("sv", "en"),
        notes="Shortcut-free v2.0 multidimensional semantic rules (0.8406 vs Qwen-7B teacher, 0.7649 human ROC-AUC, 70% P@10, 0.2069 Brier, 52/52 counterfactuals; length-confounded student rejected).",
    ),
    ModelEntry(
        model_id="qilun-ai/job-level-classifier",
        task="seniority_classifier",
        provider="huggingface",
        licence="other (restrictive)",
        params="unknown",
        status="LICENCE_REJECTED",
        languages=("en",),
        notes="Rejected at Stage 1 licence screening; never downloaded or executed.",
    ),
    ModelEntry(
        model_id="Qwen/Qwen2.5-3B-Instruct",
        task="slm_extraction",
        provider="huggingface",
        licence="other (Qwen Research)",
        params="3B",
        status="LICENCE_REJECTED",
        languages=("sv", "en", "multilingual"),
        notes="Rejected at Stage 1 licence screening; replaced by Apache-2.0 Qwen2.5-1.5B-Instruct.",
    ),
)

PERMISSIVE_LICENCES = frozenset({"MIT", "Apache-2.0", "CC0-1.0", "BSD-3-Clause"})


def approved_models() -> list[ModelEntry]:
    return [m for m in MODEL_REGISTRY if m.status not in ("LICENCE_REJECTED", "NO_GO")]


def get_model(model_id: str) -> ModelEntry:
    """Look up a registered model by exact model_id; raises KeyError if unknown."""
    for m in MODEL_REGISTRY:
        if m.model_id == model_id:
            return m
    raise KeyError(f"Unregistered model_id: {model_id}")


def assert_model_allowed(model_id: str) -> ModelEntry:
    """Verify model is registered, has permissive licence, and trust_remote_code=False."""
    entry = get_model(model_id)
    if entry.status in ("LICENCE_REJECTED", "NO_GO"):
        raise ValueError(f"Model {model_id} is not permitted for execution (status={entry.status})")
    if entry.trust_remote_code:
        raise ValueError(f"Model {model_id} has trust_remote_code=True without approval")
    if entry.licence not in PERMISSIVE_LICENCES:
        raise ValueError(f"Model {model_id} has non-permissive licence: {entry.licence}")
    return entry


def validate_registry() -> list[str]:
    """Return a list of governance violations (empty list means clean pass)."""
    errors: list[str] = []
    seen: set[str] = set()
    for m in MODEL_REGISTRY:
        if m.model_id in seen:
            errors.append(f"Duplicate model_id: {m.model_id}")
        seen.add(m.model_id)
        if m.trust_remote_code:
            errors.append(f"trust_remote_code enabled without approval: {m.model_id}")
        if m.status in ("PRODUCTION", "OFFLINE_OPTIONAL", "SHADOW") and m.licence not in PERMISSIVE_LICENCES:
            errors.append(f"Non-permissive licence on active/shadow model: {m.model_id} ({m.licence})")
    return errors
