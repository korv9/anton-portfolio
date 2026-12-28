"""Governance and security unit tests for `platform/helpers/model_registry.py`."""
from __future__ import annotations

from helpers.model_registry import MODEL_REGISTRY, approved_models, validate_registry


def test_model_registry_passes_governance_checks() -> None:
    assert validate_registry() == []
    assert len(approved_models()) >= 10


def test_restricted_models_are_rejected_and_trust_remote_code_is_false() -> None:
    by_id = {m.model_id: m for m in MODEL_REGISTRY}
    assert by_id["qilun-ai/job-level-classifier"].status == "LICENCE_REJECTED"
    assert by_id["Qwen/Qwen2.5-3B-Instruct"].status == "LICENCE_REJECTED"
    assert all(not m.trust_remote_code for m in MODEL_REGISTRY)
