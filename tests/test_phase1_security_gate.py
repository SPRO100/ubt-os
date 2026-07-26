"""Phase 1 security evidence manifest tests."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ubt_os.cli.phase1_security_gate import (
    DEFAULT_MANIFEST,
    REQUIRED_CONTROLS,
    SecurityGateManifestError,
    validate_manifest,
)


def test_phase1_repository_security_gate_covers_every_required_control():
    assert validate_manifest() == {
        "phase": "phase1-security-p0",
        "repository_gate": "pass",
        "production_gate": "pending_external_validation",
        "controls": 20,
        "external_checks": 8,
    }


def test_phase1_production_gate_cannot_pass_with_pending_external_checks(
    tmp_path: Path,
):
    manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    manifest["production_status"] = "pass"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(
        SecurityGateManifestError,
        match="production status contradicts external checks",
    ):
        validate_manifest(path)


def test_phase1_gate_rejects_missing_or_unbacked_control(tmp_path: Path):
    manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    manifest["controls"] = manifest["controls"][:-1]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(
        SecurityGateManifestError,
        match="required Phase 1 controls",
    ):
        validate_manifest(path)

    assert len(REQUIRED_CONTROLS) == 20


def test_phase1_gate_propagates_an_external_failure(tmp_path: Path):
    manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    manifest["external_checks"][0]["status"] = "fail"
    manifest["production_status"] = "fail"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    assert validate_manifest(path)["production_gate"] == "fail"
