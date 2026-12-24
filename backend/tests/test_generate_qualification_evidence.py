"""Tests for scripts/generate_qualification_evidence.py (W8-M4)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import typing

from pydantic import ValidationError
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "generate_qualification_evidence.py"


def _load_generator_module():
    spec = importlib.util.spec_from_file_location("generate_qualification_evidence", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_qualification_models_forbid_extra_nan_any_and_forged_signoff() -> None:
    mod = _load_generator_module()
    model_classes = (
        mod.ArtifactHashRecord,
        mod.PlatformInvariantsRecord,
        mod.Cad2dSlaSizeMetric,
        mod.Cad2dSlaSummary,
        mod.LargeSite3dSlaSummary,
        mod.ReconciliationEvidenceSummary,
        mod.BrowserEngineSla,
        mod.PlaywrightGateEvidence,
        mod.PostgresQualificationEvidence,
        mod.DesktopGateEvidence,
        mod.LiveGateSummaryInput,
        mod.AudienceSummaryBlock,
        mod.QualificationRecord,
    )
    for cls in model_classes:
        assert cls.model_config.get("extra") == "forbid"
        assert cls.model_config.get("allow_inf_nan") is False
        for field_name, finfo in cls.model_fields.items():
            assert finfo.annotation is not typing.Any, f"{cls.__name__}.{field_name} uses typing.Any"

    with pytest.raises(ValidationError):
        mod.Cad2dSlaSizeMetric(
            target_size=400,
            osnap_p50_ms=float("nan"),
            osnap_p95_ms=1.0,
            verify_ms=2.0,
            diff_op_count=0,
        )

    with pytest.raises(ValidationError):
        mod.Cad2dSlaSizeMetric(
            target_size=400,
            osnap_p50_ms=0.5,
            osnap_p95_ms=1.0,
            verify_ms=2.0,
            diff_op_count=0,
            unexpected_key=123,  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        mod.AudienceSummaryBlock(
            audience="owner",
            readiness_state="PROFESSIONALLY_APPROVED",  # type: ignore[arg-type]
            compliance_claim_allowed=False,
            summary="x",
            limitations=["a"],
            signoff_required_notice="notice",
        )


def test_generate_qualification_record_hashes_limitations_and_non_fabrication(tmp_path: Path) -> None:
    mod = _load_generator_module()
    out_default = tmp_path / "record_no_live.json"
    rec = mod.write_qualification_record(out_default, skip_benchmarks=True)

    assert out_default.is_file()
    assert rec.readiness_state == "COMPUTATIONALLY_VERIFIED"
    assert rec.compliance_claim_allowed is False
    assert rec.platform_invariants.registry_contract_count == 775
    assert rec.platform_invariants.native_catalog_count == 9
    assert rec.platform_invariants.catalog_registry_index_count == 155
    assert rec.platform_invariants.supported_ocp_profile_count == 151
    assert rec.platform_invariants.gated_id_count == 0
    assert rec.platform_invariants.alembic_heads == ["021"]
    assert rec.platform_invariants.baseline_fixture_unmodified is True
    assert rec.platform_invariants.all_passed is True
    assert rec.reconciliation_12_checks.passed is True
    assert rec.reconciliation_12_checks.failed_count == 0

    # Without --live-summary-json, live runtime gates are never fabricated
    assert rec.postgres_qualification.status == "UNVERIFIED_NOT_SUPPLIED"
    assert rec.playwright_live.status == "UNVERIFIED_NOT_SUPPLIED"
    assert rec.desktop_gate.status == "UNVERIFIED_NOT_SUPPLIED"

    # Real disk SHA-256 verification
    for hrec in rec.artifact_hashes:
        fp = REPO_ROOT / hrec.path
        assert hashlib.sha256(fp.read_bytes()).hexdigest() == hrec.sha256

    # Verify record_digest_sha256 matches canonical JSON without digest
    raw_dict = json.loads(out_default.read_text(encoding="utf-8"))
    recorded_digest = raw_dict.pop("record_digest_sha256")
    computed_digest = hashlib.sha256(
        json.dumps(raw_dict, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    assert recorded_digest == computed_digest

    # Mirroring check: every untested_reader & intentional_simplification appears in BOTH owner & engineer limitations
    owner_text = "\n".join(rec.owner_summary.limitations)
    eng_text = "\n".join(rec.engineer_dossier.limitations)
    assert len(rec.untested_readers) >= 2
    assert len(rec.intentional_simplifications) >= 2
    for ur in rec.untested_readers:
        assert ur.reader_id in owner_text and ur.format_name in owner_text
        assert ur.reader_id in eng_text and ur.status in eng_text
    for sim in rec.intentional_simplifications:
        assert sim.code in owner_text
        assert sim.code in eng_text

    # Supplying verified live summary JSON binds its exact SHA-256
    live_path = tmp_path / "live.json"
    live_payload = {
        "postgres_qualification": {
            "status": "PASSED",
            "pg_version": "17.11",
            "alembic_range": "001->021",
            "passed_tests": 8,
            "total_tests": 8,
            "cleanup_verified": True,
        },
        "playwright_live": {
            "status": "PASSED",
            "require_live_backend": True,
            "passed_specs": 41,
            "total_specs": 41,
            "suite_breakdown": {"assistant-golden-thread-live": "2/2"},
            "threejs_sla": {
                "engine": "threejs",
                "median_fps": 178.6,
                "p95_low_fps": 175.4,
                "pick_median_ms": 5.56,
                "pick_p95_ms": 11.19,
                "heap_mb": 419.9,
            },
            "cesiumjs_sla": {
                "engine": "cesiumjs",
                "median_fps": 178.6,
                "p95_low_fps": 30.0,
                "pick_median_ms": 22.22,
                "pick_p95_ms": 71.90,
                "heap_mb": 742.6,
            },
        },
        "desktop_gate": {
            "status": "PASSED",
            "checks": {"test-desktop.cjs": "PASS"},
            "duration_seconds": 57.0,
        },
    }
    live_bytes = json.dumps(live_payload).encode("utf-8")
    live_path.write_bytes(live_bytes)

    out_with_live = tmp_path / "record_with_live.json"
    rec_live = mod.write_qualification_record(out_with_live, live_summary_path=live_path, skip_benchmarks=True)
    assert rec_live.live_summary_sha256 == hashlib.sha256(live_bytes).hexdigest()
    assert rec_live.postgres_qualification.status == "PASSED"
    assert rec_live.playwright_live.passed_specs == 41
    assert rec_live.desktop_gate.status == "PASSED"
