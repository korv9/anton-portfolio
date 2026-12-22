"""Sprint 3.9.2 negative-fixture and failure-injection tests for Medallion data contracts,
safe-write guards, privacy-safe quarantine, schema drift detection, and contract coverage reporting.
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from helpers.observability import intelligence, quality_monitor
from helpers.validation import quarantine, raw_contract


class TestRawPayloadValidation:
    """Negative-fixture tests for structural raw payload validation."""

    def test_rejects_html_error_page_even_on_200(self) -> None:
        html = b"<!DOCTYPE html><html><body>502 Bad Gateway</body></html>"
        with pytest.raises(ValueError, match=r"^html_error_page:"):
            raw_contract.validate_payload_structure("job_assistant", "ads.json", html)

    def test_rejects_empty_payload(self) -> None:
        with pytest.raises(ValueError, match=r"^empty_payload:"):
            raw_contract.validate_payload_structure("job_assistant", "ads.json", b"   \n")

    def test_rejects_truncated_json(self) -> None:
        with pytest.raises(ValueError, match=r"^invalid_json:"):
            raw_contract.validate_payload_structure("job_assistant", "register.json", b'{"companies": [{"org":')

    def test_rejects_invalid_jsonl(self) -> None:
        bad_jsonl = b'{"link_id":"1","headline":"Dev"}\n{"link_id":"2"\n'
        with pytest.raises(ValueError, match=r"^invalid_jsonl:"):
            raw_contract.validate_payload_structure("job_links", "data_it/2026-12-22.jsonl.gz", bad_jsonl)

    @pytest.mark.parametrize(
        ("source", "relative", "payload"),
        [
            ("job_assistant", "register.json", b'[{"org": "5560000001"}]'),
            ("job_assistant", "ads.json", b'{"id": "123"}'),
            ("ted", "results/2026-01.json", b'[{"publication_number": "1"}]'),
            ("job_links", "data_it/2026-12-22.jsonl.gz", b'["not_an_object"]\n'),
        ],
    )
    def test_rejects_list_vs_dict_type_swaps(self, source: str, relative: str, payload: bytes) -> None:
        with pytest.raises(ValueError, match=r"^type_swap:"):
            raw_contract.validate_payload_structure(source, relative, payload)

    @pytest.mark.parametrize(
        ("source", "relative", "payload"),
        [
            ("job_assistant", "register.json", b'{"wrong_key": []}'),
            ("job_assistant", "annual_reports.json", b'{"companies": []}'),
            ("job_links", "data_it/2026-12-22.jsonl.gz", b'{"headline": "Missing link_id"}\n'),
            ("ted", "results/2026-01.json", b'{"title": "Missing publication_number"}'),
        ],
    )
    def test_rejects_missing_required_nested_keys(self, source: str, relative: str, payload: bytes) -> None:
        with pytest.raises(ValueError, match=r"^schema_mismatch:"):
            raw_contract.validate_payload_structure(source, relative, payload)

    def test_accepts_valid_payloads(self) -> None:
        raw_contract.validate_payload_structure("job_assistant", "register.json", b'{"companies": {}}')
        raw_contract.validate_payload_structure("job_assistant", "ads.json", b'[{"id": "1"}]')
        raw_contract.validate_payload_structure(
            "job_links", "data_it/2026-12-22.jsonl.gz", b'{"link_id": "a", "headline": "Data Engineer"}\n'
        )


class TestSafeWriteAndStrictLoad:
    """Failure-injection tests for shrink guard, corrupt cache preservation, and quarantine logging."""

    def test_shrink_guard_preserves_previous_file_and_quarantines(self, tmp_path: Path) -> None:
        raw_root = tmp_path / "raw"
        target = raw_root / "job_assistant" / "register.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        existing = {"companies": {f"556000{i:04d}": {"name": f"Company {i}"} for i in range(100)}}
        original_bytes = json.dumps(existing).encode("utf-8")
        target.write_bytes(original_bytes)

        shrunk = {"companies": {"5560000001": {"name": "Only One"}}}
        with pytest.raises(ValueError, match=r"^shrink_guard:"):
            raw_contract.write_validated_json(
                target,
                shrunk,
                source_id="register",
                relative_path="job_assistant/register.json",
                required_keys=("companies",),
                min_shrink_ratio=0.5,
                min_previous_bytes=512,
                raw_root=raw_root,
            )

        assert target.read_bytes() == original_bytes
        summary = quarantine.summarize(raw_root)
        assert summary["availability"] == "available"
        assert summary["total_quarantined"] == 1
        assert summary["by_category"].get("shrink_guard") == 1
        assert summary["by_source"].get("register") == 1

    def test_load_persistent_json_strict_absent_returns_empty_without_quarantine(self, tmp_path: Path) -> None:
        raw_root = tmp_path / "raw"
        missing = raw_root / "job_assistant" / "industry.json"
        loaded = raw_contract.load_persistent_json_strict(
            missing, source_id="industry", relative_path="job_assistant/industry.json", raw_root=raw_root
        )
        assert loaded == {}
        assert quarantine.summarize(raw_root)["availability"] == "not_initialized"

    def test_load_persistent_json_strict_corrupt_raises_and_quarantines(self, tmp_path: Path) -> None:
        raw_root = tmp_path / "raw"
        corrupt = raw_root / "job_assistant" / "industry.json"
        corrupt.parent.mkdir(parents=True, exist_ok=True)
        corrupt.write_text('{"5560000001": "truncated', encoding="utf-8")

        with pytest.raises(ValueError, match=r"^corrupt_existing_state:"):
            raw_contract.load_persistent_json_strict(
                corrupt, source_id="industry", relative_path="job_assistant/industry.json", raw_root=raw_root
            )

        summary = quarantine.summarize(raw_root)
        assert summary["total_quarantined"] == 1
        assert summary["by_category"].get("corrupt_existing_state") == 1
        assert summary["by_severity"].get("critical") == 1

    def test_quarantine_never_leaks_urls_emails_or_payload_text(self, tmp_path: Path) -> None:
        raw_root = tmp_path / "raw"
        secret_payload = b'{"email":"secret.person@example.com","url":"https://private.example.com/token=abc"}'
        quarantine.record(
            source_id="https://evil.example/src",
            reason_code="html_error_page",
            severity="error",
            relative_path="https://evil.example/a@b.com",
            payload_bytes=len(secret_payload),
            payload_sample=secret_payload,
            raw_root=raw_root,
        )
        raw_log = quarantine.quarantine_path(raw_root).read_text(encoding="utf-8")
        assert "://" not in raw_log
        assert "@" not in raw_log
        assert "secret.person" not in raw_log
        assert "token=abc" not in raw_log

        summary_json = json.dumps(quarantine.summarize(raw_root))
        assert "://" not in summary_json
        assert "@" not in summary_json
        assert "secret.person" not in summary_json


class TestSchemaDriftAndContractCoverage:
    """Tests for schema drift baseline preservation and explicit test-execution accounting."""

    def test_schema_drift_advances_on_additive_but_freezes_baseline_on_breaking(self, tmp_path: Path) -> None:
        raw_root = tmp_path / "raw"
        db = duckdb.connect()
        db.execute("create schema gold")
        db.execute("create table gold.dim_sample (id varchar, score integer)")

        # 1. First run initializes baseline
        r1 = intelligence._schema_drift(db, "ds-1", raw_root, persist=True)
        assert r1["status"] == "baseline_initialized"
        assert r1["breaking_count"] == 0
        baseline_file = raw_root / "_state" / "schema_baseline.json"
        assert baseline_file.exists()

        # 2. Additive column -> additive_drift AND baseline advances to ds-2
        db.execute("alter table gold.dim_sample add column extra_tag varchar")
        r2 = intelligence._schema_drift(db, "ds-2", raw_root, persist=True)
        assert r2["status"] == "additive_drift"
        assert r2["additive_count"] == 1
        assert r2["breaking_count"] == 0
        assert json.loads(baseline_file.read_text(encoding="utf-8"))["dataset"] == "ds-2"

        # 3. Breaking change (drop column + type change) -> breaking_drift AND baseline stays frozen at ds-2
        db.execute("drop table gold.dim_sample")
        db.execute("create table gold.dim_sample (id varchar, score double)")
        r3 = intelligence._schema_drift(db, "ds-3", raw_root, persist=True)
        assert r3["status"] == "breaking_drift"
        assert r3["breaking_count"] == 2  # extra_tag removed + score integer->double
        assert json.loads(baseline_file.read_text(encoding="utf-8"))["dataset"] == "ds-2"

        # 4. Quality monitor flags breaking schema change as critical
        metrics = quality_monitor.extract_current_metrics(
            reconciliation={},
            employer_coverage={},
            ats_health={},
            geographic_quality={},
            quality_diagnostics={},
            classification_quality={},
            schema_drift=r3,
            quarantine_summary={"last_24h": 0},
        )
        assert metrics["schema_breaking_changes"] == 2.0

    def test_contract_coverage_distinguishes_pass_fail_skipped_not_evaluated(self) -> None:
        db = duckdb.connect()
        db.execute("create schema gold")
        db.execute("create table gold.dim_demo (id varchar, name varchar)")

        manifest = {
            "metadata": {"invocation_id": "inv-1"},
            "nodes": {
                "model.portfolio.dim_demo": {
                    "resource_type": "model",
                    "schema": "gold",
                    "name": "dim_demo",
                    "alias": "dim_demo",
                    "tags": ["job_assistant"],
                    "original_file_path": "gold/job_assistant/dim_demo.sql",
                    "config": {"contract": {"enforced": True}},
                    "columns": {
                        "id": {"data_type": "varchar"},
                        "name": {"data_type": "varchar"},
                    },
                },
                "test.portfolio.unique_dim_demo_id": {
                    "resource_type": "test",
                    "attached_node": "model.portfolio.dim_demo",
                    "depends_on": {"nodes": ["model.portfolio.dim_demo"]},
                    "test_metadata": {"name": "unique"},
                },
                "test.portfolio.not_null_dim_demo_id": {
                    "resource_type": "test",
                    "attached_node": "model.portfolio.dim_demo",
                    "depends_on": {"nodes": ["model.portfolio.dim_demo"]},
                    "test_metadata": {"name": "not_null"},
                },
                "test.portfolio.rel_dim_demo": {
                    "resource_type": "test",
                    "attached_node": "model.portfolio.dim_demo",
                    "depends_on": {"nodes": ["model.portfolio.dim_demo"]},
                    "test_metadata": {"name": "relationships"},
                },
                "test.portfolio.assert_reconcile": {
                    "resource_type": "test",
                    "attached_node": None,
                    "depends_on": {"nodes": ["model.portfolio.dim_demo"]},
                },
            },
        }
        run_results = {
            "metadata": {"invocation_id": "inv-1"},
            "results": [
                {"unique_id": "test.portfolio.unique_dim_demo_id", "status": "pass"},
                {"unique_id": "test.portfolio.not_null_dim_demo_id", "status": "fail"},
                {"unique_id": "test.portfolio.rel_dim_demo", "status": "skipped"},
                # test.portfolio.assert_reconcile intentionally absent -> not_evaluated
            ],
        }

        cov = intelligence._contract_coverage(db, manifest, run_results)
        assert cov["availability"] == "available"
        tests = cov["tests"]
        assert tests["defined_total"] == 4
        assert tests["executed"] == 2
        assert tests["pass"] == 1
        assert tests["fail"] == 1
        assert tests["skipped"] == 1
        assert tests["not_evaluated"] == 1

        gold_layer = next(r for r in cov["by_layer"] if r["layer"] == "gold")
        assert gold_layer["models"] == 1
        assert gold_layer["enforced_contracts"] == 1
        assert gold_layer["explicit_types_complete"] == 1
