"""Validate the committed Phase 1 security evidence manifest."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = (
    REPOSITORY_ROOT / "docs" / "security" / "phase1-security-gate.json"
)
REQUIRED_CONTROLS = {
    "SEC-01": "tls",
    "SEC-02": "hsts_after_verification",
    "SEC-03": "closed_control_plane",
    "SEC-04": "cors_allowlist",
    "SEC-05": "authenticated_api",
    "SEC-06": "supabase_jwt_verification",
    "SEC-07": "row_level_security",
    "SEC-08": "service_role_server_only",
    "SEC-09": "secrets_server_side",
    "SEC-10": "encrypted_integration_tokens",
    "SEC-11": "token_rotation",
    "SEC-12": "rate_limits",
    "SEC-13": "request_body_limits",
    "SEC-14": "signed_webhooks",
    "SEC-15": "replay_protection",
    "SEC-16": "telegram_identity_binding",
    "SEC-17": "audit_log",
    "SEC-18": "security_headers",
    "SEC-19": "dependency_scanning",
    "SEC-20": "backup_encryption",
}
REQUIRED_EXTERNAL_CHECKS = {
    "EXT-01": "independent_tls_scan_and_certificate_chain",
    "EXT-02": "public_port_and_control_plane_scan",
    "EXT-03": "anonymous_database_and_api_probe",
    "EXT-04": "login_and_api_rate_limit_probe",
    "EXT-05": "production_frontend_bundle_secret_scan",
    "EXT-06": "encrypted_backup_off_host_restore_drill",
    "EXT-07": "signed_webhook_replay_canary",
    "EXT-08": "durable_audit_and_identity_canary",
}
_TEST_NAME = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


class SecurityGateManifestError(ValueError):
    """The committed security evidence is incomplete or inconsistent."""


def _require_list(value: Any, *, name: str) -> list[Any]:
    if not isinstance(value, list) or not value:
        raise SecurityGateManifestError(f"{name} must be a non-empty list")
    return value


def _repository_path(value: Any, *, name: str) -> Path:
    if not isinstance(value, str) or not value or "\\" in value:
        raise SecurityGateManifestError(f"{name} must be a repository path")
    candidate = (REPOSITORY_ROOT / value).resolve()
    try:
        candidate.relative_to(REPOSITORY_ROOT)
    except ValueError:
        raise SecurityGateManifestError(
            f"{name} escapes the repository"
        ) from None
    if not candidate.is_file():
        raise SecurityGateManifestError(f"{name} does not exist")
    return candidate


def _validate_test_selector(selector: Any) -> None:
    if not isinstance(selector, str) or selector.count("::") != 1:
        raise SecurityGateManifestError("test selector is invalid")
    file_name, test_name = selector.split("::", 1)
    if not file_name.startswith("tests/") or not test_name.startswith("test_"):
        raise SecurityGateManifestError("test selector is invalid")
    if _TEST_NAME.fullmatch(test_name) is None:
        raise SecurityGateManifestError("test selector is invalid")
    test_path = _repository_path(file_name, name="test selector path")
    source = test_path.read_text(encoding="utf-8")
    if (
        re.search(
            rf"^(?:async )?def {re.escape(test_name)}\b",
            source,
            re.MULTILINE,
        )
        is None
    ):
        raise SecurityGateManifestError("test selector target does not exist")


def validate_manifest(manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise SecurityGateManifestError(
            "security gate manifest cannot be read"
        ) from None
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise SecurityGateManifestError("security gate schema is invalid")
    if manifest.get("phase") != "phase1-security-p0":
        raise SecurityGateManifestError("security gate phase is invalid")
    if manifest.get("repository_status") != "pass":
        raise SecurityGateManifestError("repository security gate is not green")

    controls = _require_list(manifest.get("controls"), name="controls")
    observed: dict[str, str] = {}
    for control in controls:
        if not isinstance(control, dict):
            raise SecurityGateManifestError("control must be an object")
        control_id = control.get("id")
        requirement = control.get("requirement")
        if not isinstance(control_id, str) or not isinstance(requirement, str):
            raise SecurityGateManifestError("control identity is invalid")
        if control_id in observed:
            raise SecurityGateManifestError("control IDs must be unique")
        observed[control_id] = requirement
        if control.get("repository_status") != "pass":
            raise SecurityGateManifestError(f"{control_id} is not green")
        for selector in _require_list(
            control.get("test_selectors"),
            name=f"{control_id} test_selectors",
        ):
            _validate_test_selector(selector)
        for runbook in _require_list(
            control.get("runbooks"),
            name=f"{control_id} runbooks",
        ):
            _repository_path(runbook, name=f"{control_id} runbook")

    if observed != REQUIRED_CONTROLS:
        raise SecurityGateManifestError(
            "required Phase 1 controls do not match the manifest"
        )

    external_checks = _require_list(
        manifest.get("external_checks"),
        name="external_checks",
    )
    observed_external: dict[str, str] = {}
    external_statuses: set[Any] = set()
    for check in external_checks:
        if not isinstance(check, dict):
            raise SecurityGateManifestError("external check must be an object")
        check_id = check.get("id")
        check_name = check.get("name")
        if not isinstance(check_id, str) or not isinstance(check_name, str):
            raise SecurityGateManifestError("external check identity is invalid")
        if check_id in observed_external:
            raise SecurityGateManifestError(
                "external check IDs must be unique"
            )
        observed_external[check_id] = check_name
        external_statuses.add(check.get("status"))
    if observed_external != REQUIRED_EXTERNAL_CHECKS:
        raise SecurityGateManifestError(
            "required external checks do not match the manifest"
        )
    if not external_statuses <= {"pending", "pass", "fail"}:
        raise SecurityGateManifestError("external check status is invalid")
    if "fail" in external_statuses:
        production_status = "fail"
    elif external_statuses == {"pass"}:
        production_status = "pass"
    else:
        production_status = "pending_external_validation"
    if manifest.get("production_status") != production_status:
        raise SecurityGateManifestError(
            "production status contradicts external checks"
        )
    return {
        "phase": "phase1-security-p0",
        "repository_gate": "pass",
        "production_gate": production_status,
        "controls": len(controls),
        "external_checks": len(external_checks),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Phase 1 security evidence",
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)
    try:
        result = validate_manifest(args.manifest.resolve())
    except SecurityGateManifestError as exc:
        print(f"Phase 1 security gate failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, separators=(",", ":"), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
