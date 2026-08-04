#!/usr/bin/env python3
"""Fail-closed local/GitHub validation for an autonomous milestone merge."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


REQUIRED_CI = {"test", "security", "dashboard"}
REQUIRED_AUDITS = {
    "independent-audit/specification",
    "independent-audit/architecture-security",
    "independent-audit/testing-evidence",
}
AUDIT_CLASSES = {
    "independent-audit/specification": "specification",
    "independent-audit/architecture-security": "architecture-security",
    "independent-audit/testing-evidence": "testing-evidence",
}
PROTECTED_BRANCHES = {"main", "codex/repository-first-core"}
PLATFORM_MODES = {"server_enforced", "procedural_fail_closed"}
EXPECTED_REPOSITORY = "SPRO100/ubt-os"
EXPECTED_CI_NAME = "CI"
EXPECTED_CI_PATH = ".github/workflows/ci.yml"
TRUSTED_CONTROL_PATHS = {
    "scripts/verify_autonomous_gate.py",
    EXPECTED_CI_PATH,
    ".gitattributes",
}
CANONICAL_SPEC_HASHES = {
    "UBT-OS-Codex-Spec-v3.0-2026-07-25.md": (
        "b2fbdc43573b81b6ae3f154529d6bb73e2af8bd518cb9e7cedeb3d004f686d38"
    ),
    "UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md": (
        "71e182ec081e1c1e7c0acffb59e8899c795ab044645d00822b729e05fb3fc5b9"
    ),
}
GITHUB_ACTIONS_APP_ID = 15368
GITHUB_ACTIONS_APP_SLUG = "github-actions"
GITHUB_PAGE_SIZE = 100
GITHUB_MAX_PAGES = 100
R01_BOOTSTRAP_PR = 63
R01_BOOTSTRAP_BRANCH = "codex/r00-spec-traceability"
R01_BOOTSTRAP_BASE = "4807f3ef304fdf9d66534fa9d55426042465eef6"
R01_AUTHORIZATION_SHA = "786dd1bff6c01b8cf307759c2b9b8fecadf39310"
R01_AUTHORIZATION_SOURCE = (
    "docs/governance/R0.1-autonomous-platform-control-amendment.md"
)
R01_AUTHORIZED_MODE = "procedural_fail_closed"
R01_TERMINAL_PENDING = {
    "R01-AC-07": "pending_external_exact_head_attestation",
    "R01-AC-08": "pending_external_exact_head_attestation",
    "R01-AC-10": "pending_external_exact_head_attestation",
}
R01_ALLOWED_BLOCKED_ITEMS = [
    "Exact-head independent re-audit remains pending.",
    "Exact-head push and pull-request CI remain pending.",
    "PR #63 must not merge and R1 must not start until the procedural fail-closed gate passes.",
]
R6_TERMINAL_PENDING = {
    "R6-AC-08": "pending_owner_dashboard_source_approval",
    "R6-AC-09": "pending_owner_dashboard_source_approval",
    "R6-AC-10": "pending_owner_dashboard_source_approval",
    "R6-AC-15": "pending_owner_dashboard_source_approval",
}
R6_ALLOWED_BLOCKED_ITEMS = [
    "Dashboard V4 owner-selected visual source approval remains pending.",
]
MILESTONE_REGISTRY_PATH = (
    "docs/governance/autonomous-milestone-evidence-registry.json"
)
EXECUTION_STATE_PATH = "docs/governance/autonomous-execution-state.json"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MILESTONE_RE = re.compile(r"^R(?:0\.1|[1-9])$")
AUDIT_TARGET_RE = re.compile(
    r"^https://github\.com/SPRO100/ubt-os/pull/(?P<pr>\d+)"
    r"#issuecomment-(?P<comment>\d+)$"
)
AUDIT_ENVELOPE_RE = re.compile(
    r"<!--\s*UBT-OS-AUDIT-ATTESTATION\s*(?P<json>\{.*?\})\s*-->",
    re.DOTALL,
)
AUDITOR_SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{7,127}$")


def _run(*args: str) -> str:
    result = subprocess.run(args, check=False, capture_output=True, text=True)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def _run_bytes(*args: str) -> bytes:
    result = subprocess.run(args, check=False, capture_output=True)
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return result.stdout


def _git_blob_bytes(revision: str, path: str, label: str) -> bytes:
    tree_entry = _run("git", "ls-tree", revision, "--", path)
    _require(
        bool(
            re.fullmatch(
                rf"100(?:644|755) blob [0-9a-f]{{40}}\t{re.escape(path)}",
                tree_entry,
            )
        ),
        f"{label}: path is not a regular Git blob",
    )
    return _run_bytes("git", "cat-file", "blob", f"{revision}:{path}")


def validate_canonical_specs(requested: str) -> None:
    for path, expected in CANONICAL_SPEC_HASHES.items():
        actual = hashlib.sha256(
            _git_blob_bytes(requested, path, f"canonical spec {path}")
        ).hexdigest()
        _require(actual == expected, f"canonical spec hash mismatch: {path}")


def _gh_json(endpoint: str) -> Any:
    return _strict_json_loads(
        _run("gh", "api", "--hostname", "github.com", endpoint),
        f"GitHub API {endpoint}",
    )


def _paged_endpoint(endpoint: str, page: int) -> str:
    separator = "&" if "?" in endpoint else "?"
    return (
        f"{endpoint}{separator}per_page={GITHUB_PAGE_SIZE}&page={page}"
    )


def _gh_paginated_array(endpoint: str, label: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for page in range(1, GITHUB_MAX_PAGES + 1):
        payload = _gh_json(_paged_endpoint(endpoint, page))
        _require(type(payload) is list, f"{label}: page is not a JSON array")
        _require(
            len(payload) <= GITHUB_PAGE_SIZE,
            f"{label}: page exceeds the requested size",
        )
        _require(
            all(isinstance(item, dict) for item in payload),
            f"{label}: page contains a non-object item",
        )
        page_ids = [item.get("id") for item in payload]
        _require(
            all(type(item_id) is int and item_id > 0 for item_id in page_ids),
            f"{label}: page item ID is missing or invalid",
        )
        _require(
            len(set(page_ids)) == len(page_ids)
            and not (set(page_ids) & seen_ids),
            f"{label}: pagination repeated or duplicated an item",
        )
        seen_ids.update(page_ids)
        result.extend(payload)
        if len(payload) < GITHUB_PAGE_SIZE:
            return result
    raise RuntimeError(f"{label}: pagination exceeds the fail-closed limit")


def _gh_paginated_object_items(
    endpoint: str,
    key: str,
    label: str,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    expected_total: int | None = None
    for page in range(1, GITHUB_MAX_PAGES + 1):
        payload = _gh_json(_paged_endpoint(endpoint, page))
        _require(isinstance(payload, dict), f"{label}: page is not a JSON object")
        total = payload.get("total_count")
        _require(
            type(total) is int and total >= 0,
            f"{label}: total_count is missing or invalid",
        )
        if expected_total is None:
            expected_total = total
        _require(total == expected_total, f"{label}: total_count changed during pagination")
        items = payload.get(key)
        _require(type(items) is list, f"{label}: {key} is not a JSON array")
        _require(
            len(items) <= GITHUB_PAGE_SIZE,
            f"{label}: page exceeds the requested size",
        )
        _require(
            all(isinstance(item, dict) for item in items),
            f"{label}: page contains a non-object item",
        )
        page_ids = [item.get("id") for item in items]
        _require(
            all(type(item_id) is int and item_id > 0 for item_id in page_ids),
            f"{label}: page item ID is missing or invalid",
        )
        _require(
            len(set(page_ids)) == len(page_ids)
            and not (set(page_ids) & seen_ids),
            f"{label}: pagination repeated or duplicated an item",
        )
        seen_ids.update(page_ids)
        result.extend(items)
        if len(items) < GITHUB_PAGE_SIZE:
            _require(
                len(result) == expected_total,
                f"{label}: paginated item count is truncated or ambiguous",
            )
            return result
    raise RuntimeError(f"{label}: pagination exceeds the fail-closed limit")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _require_exact_string_list(
    value: Any,
    expected: set[str],
    label: str,
) -> None:
    _require(type(value) is list, f"{label} must be a JSON array")
    _require(
        all(type(item) is str and bool(item) for item in value),
        f"{label} must contain only non-empty strings",
    )
    _require(
        len(value) == len(expected) and len(set(value)) == len(value),
        f"{label} contains duplicates or has wrong cardinality",
    )
    _require(set(value) == expected, f"{label} differs from protocol")


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_non_finite_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant: {value}")


def _parse_finite_json_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"non-finite JSON number: {value}")
    return parsed


def _strict_json_loads(raw: str, label: str) -> Any:
    try:
        return json.loads(
            raw,
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_non_finite_json_constant,
            parse_float=_parse_finite_json_float,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(f"{label}: invalid or contradictory JSON") from exc


def _is_ancestor(ancestor: str, descendant: str) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def validate_protection_payload(
    branch: str,
    protection: dict[str, Any],
    trusted_context_apps: dict[str, int],
) -> None:
    checks = protection.get("required_status_checks") or {}
    check_items = checks.get("checks", [])
    check_apps = {
        item["context"]: item.get("app_id")
        for item in check_items
        if isinstance(item, dict)
    }
    contexts = set(check_apps) or set(checks.get("contexts", []))
    _require(checks.get("strict") is True, f"{branch}: strict checks are not enabled")
    _require(
        REQUIRED_CI | REQUIRED_AUDITS <= contexts,
        f"{branch}: required exact-head contexts are incomplete",
    )
    _require(
        set(trusted_context_apps) == REQUIRED_CI | REQUIRED_AUDITS
        and all(type(value) is int and value > 0 for value in trusted_context_apps.values()),
        f"{branch}: trusted context app allowlist is incomplete",
    )
    _require(
        all(
            type(check_apps.get(context)) is int
            and check_apps[context] == trusted_context_apps[context]
            for context in REQUIRED_CI | REQUIRED_AUDITS
        ),
        f"{branch}: required contexts are not bound to trusted GitHub Apps",
    )
    _require(
        protection.get("enforce_admins", {}).get("enabled") is True,
        f"{branch}: administrator enforcement is disabled",
    )
    _require(
        protection.get("required_pull_request_reviews") is not None,
        f"{branch}: pull-request-only changes are not enforced",
    )
    review = protection["required_pull_request_reviews"]
    bypass = review.get("bypass_pull_request_allowances") or {}
    _require(
        not any(bypass.get(kind) for kind in ("users", "teams", "apps")),
        f"{branch}: pull-request bypass allowances are not empty",
    )
    _require(
        protection.get("required_conversation_resolution", {}).get("enabled") is True,
        f"{branch}: conversation resolution is not required",
    )
    _require(
        protection.get("allow_force_pushes", {}).get("enabled") is False,
        f"{branch}: force pushes are allowed",
    )
    _require(
        protection.get("allow_deletions", {}).get("enabled") is False,
        f"{branch}: deletion is allowed",
    )


def validate_branch_protection(
    repo: str,
    branch: str,
    trusted_context_apps: dict[str, int],
) -> None:
    protection = _gh_json(f"repos/{repo}/branches/{branch}/protection")
    validate_protection_payload(branch, protection, trusted_context_apps)


def validate_identity(
    pr: dict[str, Any],
    remote: dict[str, Any],
    base_remote: dict[str, Any],
    state: dict[str, Any],
    requested: str,
) -> None:
    _require(pr["state"] == "open", "PR is not open")
    _require(pr["draft"] is False, "PR is still Draft")
    _require(pr["base"]["ref"] == "codex/repository-first-core", "unexpected PR base")
    _require(pr["head"]["sha"] == requested, "PR head differs from requested SHA")
    _require(pr["head"]["ref"] == state["branch"], "PR branch differs from state")
    _require(
        state["pullRequest"].get("base") == pr["base"]["ref"],
        "PR base ref differs from state",
    )
    _require(
        state["pullRequest"].get("head") == pr["head"]["ref"],
        "PR head ref differs from state",
    )
    _require(remote["object"]["sha"] == requested, "remote branch head differs")
    _require(
        pr["base"]["sha"] == base_remote["object"]["sha"],
        "PR base SHA differs from remote integration head",
    )


def validate_base_binding(
    pr: dict[str, Any],
    state: dict[str, Any],
    requested: str,
) -> None:
    base_sha = state["baseSha"]
    pr_base_sha = pr["base"]["sha"]
    _require(bool(SHA_RE.fullmatch(pr_base_sha)), "PR base SHA is invalid")
    _require(
        _run("git", "cat-file", "-t", pr_base_sha) == "commit",
        "PR base SHA is not a local commit",
    )
    _require(
        _is_ancestor(base_sha, pr_base_sha),
        "state baseSha is not in integration history",
    )
    _require(
        _run("git", "merge-base", requested, pr_base_sha) == base_sha,
        "state baseSha is not the feature/integration fork point",
    )


def _origin_repository(origin: str) -> str:
    match = re.search(
        r"github\.com(?::|/)(?P<repo>[^/\s]+/[^/\s]+?)(?:\.git)?$",
        origin,
    )
    if not match:
        raise RuntimeError("origin is not a recognized GitHub repository")
    return match.group("repo")


def validate_repository_binding(
    repo: str,
    pr_number: int,
    origin: str,
    state: dict[str, Any],
) -> None:
    _require(repo == EXPECTED_REPOSITORY, "repository argument is outside trust domain")
    _require(_origin_repository(origin) == EXPECTED_REPOSITORY, "origin repository mismatch")
    state_pr_number = state["pullRequest"].get("number")
    _require(type(pr_number) is int and pr_number > 0, "PR number is invalid")
    _require(
        type(state_pr_number) is int and state_pr_number > 0,
        "state PR number is invalid",
    )
    _require(state_pr_number == pr_number, "PR number differs from state")
    _require(
        state["pullRequest"]["url"]
        == f"https://github.com/{EXPECTED_REPOSITORY}/pull/{pr_number}",
        "PR URL differs from trust domain",
    )


def validate_milestone_identity(state: dict[str, Any]) -> None:
    milestone = state.get("currentMilestone")
    if milestone != "R0.1":
        return
    pr = state.get("pullRequest") or {}
    _require(
        pr.get("number") == R01_BOOTSTRAP_PR
        and pr.get("base") == "codex/repository-first-core"
        and pr.get("head") == R01_BOOTSTRAP_BRANCH
        and state.get("branch") == R01_BOOTSTRAP_BRANCH
        and state.get("baseSha") == R01_BOOTSTRAP_BASE,
        "R0.1 bootstrap identity is invalid or replayed",
    )


def validate_ancestry(state: dict[str, Any], requested: str) -> None:
    for field in ("baseSha", "implementationSha", "lastVerifiedSha"):
        value = state[field]
        _require(bool(value and SHA_RE.fullmatch(value)), f"{field} is invalid")
        _require(_run("git", "cat-file", "-t", value) == "commit", f"{field} is not a commit")
        _require(_is_ancestor(value, requested), f"{field} is not an ancestor of PR head")


def validate_audit_statuses(
    statuses: list[dict[str, Any]],
    terminal_attestation: dict[str, Any],
    *,
    repo: str,
    pr_number: int,
    requested: str,
    base_sha: str,
    require_distinct_publishers: bool,
) -> None:
    _require(
        terminal_attestation.get("auditModel")
        == "three_independent_subagent_sessions",
        "independent audit model is missing or invalid",
    )
    _require(
        terminal_attestation.get("transportIsAuditorIdentity") is False,
        "transport identity is incorrectly represented as auditor identity",
    )
    trusted_transport_publishers = terminal_attestation.get(
        "trustedTransportPublishers"
    ) or {}
    _require(
        set(trusted_transport_publishers) == REQUIRED_AUDITS,
        "trusted audit transport publisher mapping is incomplete",
    )
    publishers = list(trusted_transport_publishers.values())
    _require(
        all(isinstance(value, str) and value for value in publishers),
        "trusted audit transport publisher identity is unresolved",
    )
    if require_distinct_publishers:
        _require(
            len(set(publishers)) == len(REQUIRED_AUDITS),
            "server-enforced audit publishers are not distinct",
        )
    latest: dict[str, dict[str, Any]] = {}
    for item in statuses:
        context = item.get("context")
        if context not in REQUIRED_AUDITS:
            continue
        status_id = item.get("id")
        _require(
            type(status_id) is int
            and status_id > 0
            and item.get("sha", requested) == requested
            and item.get("url")
            == f"https://api.github.com/repos/{repo}/statuses/{requested}",
            f"{context}: commit status identity is invalid",
        )
        current = latest.get(context)
        if current is None or status_id > current["id"]:
            latest[context] = item
    _require(set(latest) == REQUIRED_AUDITS, "independent audits are incomplete")
    targets: set[str] = set()
    sessions: set[str] = set()
    for context, item in latest.items():
        _require(item.get("state") == "success", f"{context}: latest status is not success")
        target = item.get("target_url") or ""
        match = AUDIT_TARGET_RE.fullmatch(target)
        _require(match is not None, f"{context}: audit target is not a canonical PR comment")
        _require(int(match.group("pr")) == pr_number, f"{context}: audit target PR mismatch")
        _require(target not in targets, f"{context}: evidence target is not independent")
        targets.add(target)
        creator = (item.get("creator") or {}).get("login")
        _require(
            creator == trusted_transport_publishers[context],
            f"{context}: untrusted status transport publisher",
        )
        comment_id = match.group("comment")
        comment = _gh_json(f"repos/{repo}/issues/comments/{comment_id}")
        _require(comment.get("html_url") == target, f"{context}: audit target is unreachable or aliased")
        _require(
            (comment.get("user") or {}).get("login")
            == trusted_transport_publishers[context],
            f"{context}: report transport publisher mismatch",
        )
        body = comment.get("body") or ""
        created_at = comment.get("created_at")
        _require(
            isinstance(created_at, str)
            and bool(created_at)
            and comment.get("updated_at") == created_at,
            f"{context}: audit report comment was edited",
        )
        expected_description = (
            "ubt-os-audit-sha256:"
            + hashlib.sha256(body.encode("utf-8")).hexdigest()
        )
        _require(
            item.get("description") == expected_description,
            f"{context}: audit report digest does not match status",
        )
        envelopes = list(AUDIT_ENVELOPE_RE.finditer(body))
        _require(len(envelopes) == 1, f"{context}: audit report envelope missing or ambiguous")
        envelope = _strict_json_loads(
            envelopes[0].group("json"),
            f"{context}: audit report envelope",
        )
        _require(envelope.get("schemaVersion") == "1.0", f"{context}: audit envelope schema mismatch")
        _require(envelope.get("auditClass") == AUDIT_CLASSES[context], f"{context}: audit class mismatch")
        session = envelope.get("auditorSessionId") or ""
        _require(
            bool(AUDITOR_SESSION_RE.fullmatch(session)),
            f"{context}: auditor session ID is missing or invalid",
        )
        _require(session not in sessions, f"{context}: auditor session is not independent")
        sessions.add(session)
        _require(envelope.get("auditedSha") == requested, f"{context}: audited SHA mismatch")
        _require(envelope.get("baseSha") == base_sha, f"{context}: audited base SHA mismatch")
        _require(envelope.get("verdict") == "pass", f"{context}: report verdict is not pass")
        findings = envelope.get("unresolvedFindings") or {}
        for severity in ("critical", "high", "specification"):
            count = findings.get(severity)
            _require(
                type(count) is int and count == 0,
                f"{context}: unresolved {severity} findings remain",
            )
        _require(
            isinstance(envelope.get("summary"), str)
            and bool(envelope["summary"].strip()),
            f"{context}: report summary is missing",
        )
        _require(
            "## Independent audit report" in body,
            f"{context}: human-readable audit report is missing",
        )


def validate_platform_control_state(state: dict[str, Any]) -> str:
    control = state.get("repositoryPlatformControl") or {}
    mode = control.get("mode")
    _require(mode in PLATFORM_MODES, "repository platform-control mode is invalid")
    _require(control.get("ownerAuthorized") is True, "platform-control mode is not owner-authorized")
    _require(
        control.get("repository") == EXPECTED_REPOSITORY,
        "platform-control repository differs from trust domain",
    )
    branch_protection = state.get("branchProtection") or {}
    _require_exact_string_list(
        branch_protection.get("branches"),
        PROTECTED_BRANCHES,
        "branch-protection branches",
    )
    _require(
        control.get("directPushesProhibited") is True
        and control.get("forcePushesProhibited") is True,
        "platform control does not prohibit direct/force pushes",
    )
    _require(
        control.get("mainMergeAuthorized") is False,
        "platform control over-authorizes main merge",
    )
    if mode == "server_enforced":
        trusted_apps = control.get("trustedContextAppIds")
        _require(
            isinstance(trusted_apps, dict)
            and set(trusted_apps) == REQUIRED_CI | REQUIRED_AUDITS
            and all(type(value) is int and value > 0 for value in trusted_apps.values()),
            "server-enforced trusted app allowlist is missing or invalid",
        )
        _require(
            branch_protection.get("required") is True
            and branch_protection.get("verified") is True,
            "server-enforced mode lacks verified branch protection",
        )
    else:
        _require(
            branch_protection.get("required") is False
            and branch_protection.get("verified") is False,
            "procedural mode must not claim server branch protection",
        )
        _require(
            control.get("exactHeadGateRequired") is True,
            "procedural mode does not require the exact-head gate",
        )
    return mode


def validate_platform_control_binding(state: dict[str, Any], requested: str) -> None:
    validate_milestone_identity(state)
    control = state["repositoryPlatformControl"]
    authorization_sha = control.get("authorizationSha") or ""
    authorization_source = control.get("authorizationSource") or ""
    _require(
        authorization_sha == R01_AUTHORIZATION_SHA,
        "platform-control authorization SHA is not owner-pinned",
    )
    _require(
        authorization_source == R01_AUTHORIZATION_SOURCE,
        "platform-control authorization source is invalid",
    )
    _require(
        control.get("mode") == R01_AUTHORIZED_MODE,
        "platform-control mode is not authorized by the pinned decision",
    )
    _require(
        _run("git", "cat-file", "-t", authorization_sha) == "commit",
        "platform-control authorization SHA is not a commit",
    )
    _require(
        _is_ancestor(authorization_sha, requested),
        "platform-control authorization is not in PR history",
    )
    amendment = _run("git", "show", f"{authorization_sha}:{authorization_source}")
    _require(
        "# R0.1 Autonomous Platform-Control Amendment" in amendment
        and "**Status:** OWNER AUTHORIZED" in amendment
        and "R0.1 and later repository-only milestones use\n"
        "`procedural_fail_closed` platform control" in amendment,
        "pinned platform-control authorization record is invalid",
    )
    authorization_state = _strict_json_loads(
        _run("git", "show", f"{authorization_sha}:{EXECUTION_STATE_PATH}"),
        "platform-control authorization state",
    )
    policy_fields = (
        "requiredContexts",
        "auditModel",
        "transportIsAuditorIdentity",
        "trustedTransportPublishers",
    )
    expected_terminal_policy = {
        field: (authorization_state.get("terminalAttestation") or {}).get(field)
        for field in policy_fields
    }
    actual_terminal_policy = {
        field: (state.get("terminalAttestation") or {}).get(field)
        for field in policy_fields
    }
    _require(
        actual_terminal_policy == expected_terminal_policy,
        "feature tree changed the owner-pinned terminal trust policy",
    )
    if state["currentMilestone"] != "R0.1":
        baseline = _strict_json_loads(
            _run("git", "show", f"{state['baseSha']}:{EXECUTION_STATE_PATH}"),
            "integration-baseline execution state",
        )
        _require(
            baseline.get("repositoryPlatformControl") == control,
            "feature branch changed platform control outside integration baseline",
        )


def validate_trusted_control_blobs(state: dict[str, Any], requested: str) -> None:
    """Keep future milestone branches from replacing their own gate or CI."""
    if state["currentMilestone"] == "R0.1":
        validate_milestone_identity(state)
        return
    base_sha = state["baseSha"]
    for path in sorted(TRUSTED_CONTROL_PATHS):
        baseline_blob = _run("git", "rev-parse", f"{base_sha}:{path}")
        requested_blob = _run("git", "rev-parse", f"{requested}:{path}")
        _require(
            baseline_blob == requested_blob,
            f"feature branch changed trusted control blob: {path}",
        )


def validate_execution_root(root: Path) -> None:
    git_root = Path(_run("git", "rev-parse", "--show-toplevel")).resolve()
    _require(git_root == root.resolve(), "Git worktree root differs from gate root")


def validate_ci_matrix(matrix: dict[str, set[str]]) -> None:
    for event in ("push", "pull_request"):
        _require(event in matrix, f"{event} CI suite is missing")
        _require(
            REQUIRED_CI <= matrix[event],
            f"{event} CI contexts are incomplete",
        )


def _exact_pr_link_matches(
    linked_pr: Any,
    *,
    repo: str,
    branch: str,
    requested: str,
    pr_number: int,
    pr_base_ref: str,
    pr_base_sha: str,
) -> bool:
    if not isinstance(linked_pr, dict):
        return False
    head = linked_pr.get("head")
    base = linked_pr.get("base")
    if not isinstance(head, dict) or not isinstance(base, dict):
        return False
    head_repo = head.get("repo")
    base_repo = base.get("repo")
    if not isinstance(head_repo, dict) or not isinstance(base_repo, dict):
        return False
    expected_repo_url = f"https://api.github.com/repos/{repo}"
    return bool(
        type(linked_pr.get("number")) is int
        and linked_pr["number"] == pr_number
        and linked_pr.get("url")
        == f"https://api.github.com/repos/{repo}/pulls/{pr_number}"
        and head.get("ref") == branch
        and head.get("sha") == requested
        and head_repo.get("url") == expected_repo_url
        and base.get("ref") == pr_base_ref
        and base.get("sha") == pr_base_sha
        and base_repo.get("url") == expected_repo_url
    )


def ci_matrix_from_actions_payload(
    runs: list[dict[str, Any]],
    jobs_by_attempt: dict[tuple[int, int], list[dict[str, Any]]],
    requested: str,
    *,
    repo: str,
    branch: str,
    pr_number: int,
    pr_base_ref: str,
    pr_base_sha: str,
    trusted_run_ids: set[int],
) -> dict[str, set[str]]:
    latest: dict[str, dict[str, Any]] = {}
    for run in runs:
        event = run.get("event")
        if event not in {"push", "pull_request"}:
            continue
        if run.get("head_sha") != requested:
            continue
        if run.get("head_branch") != branch:
            continue
        if run.get("name") != EXPECTED_CI_NAME or run.get("path") != EXPECTED_CI_PATH:
            continue
        if run.get("id") not in trusted_run_ids:
            continue
        _require(
            type(run.get("id")) is int
            and run["id"] > 0
            and type(run.get("run_attempt", 1)) is int
            and run.get("run_attempt", 1) > 0,
            f"{event}: Actions run identity is invalid",
        )
        if not (
            (run.get("repository") or {}).get("full_name") == repo
            and (run.get("head_repository") or {}).get("full_name") == repo
            and (run.get("head_commit") or {}).get("id") == requested
        ):
            continue
        pull_requests = run.get("pull_requests")
        if not isinstance(pull_requests, list) or len(pull_requests) != 1:
            continue
        if not _exact_pr_link_matches(
            pull_requests[0],
            repo=repo,
            branch=branch,
            requested=requested,
            pr_number=pr_number,
            pr_base_ref=pr_base_ref,
            pr_base_sha=pr_base_sha,
        ):
            continue
        current = latest.get(event)
        run_key = (
            run.get("updated_at") or run.get("run_started_at") or run.get("created_at") or "",
            run.get("run_attempt", 1),
            run["id"],
        )
        current_key = (
            current.get("updated_at")
            or current.get("run_started_at")
            or current.get("created_at")
            or "",
            current.get("run_attempt", 1),
            current["id"],
        ) if current else None
        if current is None or run_key > current_key:
            latest[event] = run

    matrix: dict[str, set[str]] = {}
    for event, run in latest.items():
        if run.get("status") != "completed" or run.get("conclusion") != "success":
            continue
        attempt_key = (run["id"], run.get("run_attempt", 1))
        jobs = jobs_by_attempt.get(attempt_key, [])
        successful: set[str] = set()
        for job in jobs:
            job_id = job.get("id")
            _require(
                type(job_id) is int
                and job_id > 0
                and type(job.get("run_id")) is int
                and job["run_id"] == run["id"]
                and job.get("head_sha") == requested
                and job.get("workflow_name") == EXPECTED_CI_NAME,
                f"{event}: Actions job identity is invalid",
            )
            expected_job_url = (
                f"https://github.com/{repo}/actions/runs/{run['id']}/job/{job_id}"
            )
            if (
                job.get("status") == "completed"
                and job.get("conclusion") == "success"
                and job.get("html_url") == expected_job_url
            ):
                successful.add(job["name"])
        matrix.setdefault(event, set()).update(successful)
    return matrix


def exact_head_ci_matrix(
    repo: str,
    requested: str,
    *,
    branch: str,
    pr_number: int,
    pr_base_ref: str,
    pr_base_sha: str,
) -> dict[str, set[str]]:
    runs = _gh_paginated_object_items(
        f"repos/{repo}/actions/runs?head_sha={requested}",
        "workflow_runs",
        "Actions runs",
    )
    trusted_run_ids: set[int] = set()
    for run in runs:
        if (
            run.get("event") not in {"push", "pull_request"}
            or run.get("head_sha") != requested
            or run.get("name") != EXPECTED_CI_NAME
            or run.get("path") != EXPECTED_CI_PATH
        ):
            continue
        suite_id = run.get("check_suite_id")
        _require(
            type(run.get("id")) is int
            and run["id"] > 0
            and type(run.get("run_attempt", 1)) is int
            and run.get("run_attempt", 1) > 0
            and type(suite_id) is int
            and suite_id > 0,
            "Actions run/check-suite identity is invalid",
        )
        suite = _gh_json(f"repos/{repo}/check-suites/{suite_id}")
        app = suite.get("app") or {}
        pull_requests = suite.get("pull_requests")
        if (
            type(suite.get("id")) is int
            and suite["id"] == suite_id
            and suite.get("head_sha") == requested
            and suite.get("head_branch") == branch
            and (suite.get("head_commit") or {}).get("id") == requested
            and (suite.get("repository") or {}).get("full_name") == repo
            and isinstance(pull_requests, list)
            and len(pull_requests) == 1
            and _exact_pr_link_matches(
                pull_requests[0],
                repo=repo,
                branch=branch,
                requested=requested,
                pr_number=pr_number,
                pr_base_ref=pr_base_ref,
                pr_base_sha=pr_base_sha,
            )
            and app.get("id") == GITHUB_ACTIONS_APP_ID
            and app.get("slug") == GITHUB_ACTIONS_APP_SLUG
            and (app.get("owner") or {}).get("login") == "github"
        ):
            trusted_run_ids.add(run["id"])
    relevant_attempts = {
        (run["id"], run.get("run_attempt", 1))
        for run in runs
        if run.get("event") in {"push", "pull_request"}
        and run.get("head_sha") == requested
        and run.get("name") == EXPECTED_CI_NAME
        and run.get("path") == EXPECTED_CI_PATH
        and run.get("id") in trusted_run_ids
    }
    jobs_by_attempt = {
        (run_id, attempt): _gh_paginated_object_items(
            f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs",
            "jobs",
            f"Actions run {run_id} attempt {attempt} jobs",
        )
        for run_id, attempt in relevant_attempts
    }
    return ci_matrix_from_actions_payload(
        runs,
        jobs_by_attempt,
        requested,
        repo=repo,
        branch=branch,
        pr_number=pr_number,
        pr_base_ref=pr_base_ref,
        pr_base_sha=pr_base_sha,
        trusted_run_ids=trusted_run_ids,
    )


def validate_manifest(
    manifest: dict[str, Any],
    implementation_sha: str,
    criterion_policies: dict[str, dict[str, Any]],
    milestone: str,
    root: Path | None = None,
    evidence_sha: str | None = None,
) -> None:
    root = root or Path(__file__).resolve().parents[1]
    evidence_sha = evidence_sha or _run("git", "rev-parse", "HEAD")
    expected_criteria = set(criterion_policies)
    _require(manifest.get("phase") == milestone, "manifest phase mismatch")
    _require(manifest.get("commit_sha") == implementation_sha, "manifest SHA mismatch")
    _require(manifest.get("owner_accepted") is False, "owner acceptance is overclaimed")
    boundary = manifest.get("evidence_boundary") or {}
    _require(boundary.get("level") == "E1", "manifest evidence level mismatch")
    _require(boundary.get("production_readiness") == "no_go", "manifest readiness overclaim")
    _require(boundary.get("runtime_evidence_claimed") is False, "runtime evidence overclaim")

    criteria = manifest.get("criteria")
    _require(isinstance(criteria, list) and criteria, "manifest criteria are missing")
    ids = [criterion.get("id") for criterion in criteria]
    _require(len(ids) == len(set(ids)), "manifest criterion IDs are duplicated")
    _require(set(ids) == expected_criteria, "manifest criterion set is incomplete")
    allowed_pending = (
        R01_TERMINAL_PENDING
        if milestone == "R0.1"
        else R6_TERMINAL_PENDING
        if milestone == "R6"
        else {}
    )
    for criterion in criteria:
        _require(isinstance(criterion, dict), "manifest criterion is not an object")
        criterion_id = criterion.get("id")
        _require(
            criterion.get("required_level") == "E1",
            f"{criterion_id}: required evidence level mismatch",
        )
        for field in ("evidence_type", "artifact", "notes"):
            value = criterion.get(field)
            _require(
                isinstance(value, str) and bool(value.strip()),
                f"{criterion_id}: {field} is missing",
            )
        status = criterion.get("status")
        pending_disposition = allowed_pending.get(criterion_id)
        if pending_disposition is not None:
            _require(
                status == "blocked"
                and criterion.get("disposition") == pending_disposition,
                f"{criterion_id}: terminal pending disposition mismatch",
            )
        else:
            _require(
                status == "pass" and criterion.get("disposition") is None,
                f"{criterion_id}: unresolved or invalid criterion status",
            )
        evidence_type = criterion["evidence_type"]
        artifact = criterion["artifact"]
        policy = criterion_policies[criterion_id]
        allowed_types = policy.get("allowedTypes")
        _require(
            type(allowed_types) is list
            and evidence_type in allowed_types,
            f"{criterion_id}: evidence type violates locked criterion policy",
        )
        if evidence_type == "external":
            exact_targets = policy.get("exactExternalTargets")
            _require(
                type(exact_targets) is list and artifact in exact_targets,
                f"{criterion_id}: external evidence target is not authorized",
            )
        else:
            _require(
                evidence_type == "automated",
                f"{criterion_id}: repository evidence type is invalid",
            )
            manifest_dir = root / "docs" / "completion" / "evidence" / milestone
            artifact_path = (manifest_dir / artifact).resolve()
            root_path = root.resolve()
            _require(
                artifact_path.is_relative_to(root_path) and artifact_path.is_file(),
                f"{criterion_id}: repository evidence artifact is missing",
            )
            repository_path = artifact_path.relative_to(root_path).as_posix()
            patterns = policy.get("artifactPatterns")
            _require(
                type(patterns) is list
                and any(
                    fnmatch.fnmatchcase(repository_path, pattern)
                    for pattern in patterns
                ),
                f"{criterion_id}: artifact violates locked criterion policy",
            )
            tree_entry = _run(
                "git",
                "ls-tree",
                evidence_sha,
                "--",
                repository_path,
            )
            _require(
                bool(
                    re.fullmatch(
                        rf"100(?:644|755) blob [0-9a-f]{{40}}\t{re.escape(repository_path)}",
                        tree_entry,
                    )
                ),
                f"{criterion_id}: evidence artifact is not a regular Git blob at audited SHA",
            )
    blocked_items = manifest.get("blocked_items")
    if milestone == "R0.1":
        _require(
            blocked_items == R01_ALLOWED_BLOCKED_ITEMS,
            "R0.1 manifest blockers differ from the terminal overlay",
        )
    elif milestone == "R6":
        _require(
            blocked_items == R6_ALLOWED_BLOCKED_ITEMS,
            "R6 manifest blockers differ from the owner-source gate",
        )
    else:
        _require(blocked_items == [], "manifest contains unresolved blockers")


def _criterion_prefix(milestone: str) -> str:
    return "R01" if milestone == "R0.1" else milestone


def load_milestone_registry(
    root: Path,
    state: dict[str, Any],
    evidence_sha: str,
) -> dict[str, Any]:
    milestone = state["currentMilestone"]
    if milestone == "R0.1":
        validate_milestone_identity(state)
        raw = _git_blob_bytes(
            evidence_sha,
            MILESTONE_REGISTRY_PATH,
            "milestone registry",
        ).decode("utf-8")
    else:
        raw = _git_blob_bytes(
            state["baseSha"],
            MILESTONE_REGISTRY_PATH,
            "integration milestone registry",
        ).decode("utf-8")
    return _strict_json_loads(raw, f"{milestone} milestone registry")


def validate_milestone_descriptor(
    state: dict[str, Any],
    registry: dict[str, Any],
) -> tuple[str, str, dict[str, dict[str, Any]]]:
    milestone = state["currentMilestone"]
    descriptor = state.get("milestoneEvidence") or {}
    _require(
        descriptor.get("registryPath") == MILESTONE_REGISTRY_PATH,
        "milestone registry path mismatch",
    )
    expected_source = "current_r0.1_bootstrap" if milestone == "R0.1" else "integration_base"
    _require(
        descriptor.get("registrySource") == expected_source,
        "milestone registry source mismatch",
    )
    entries = registry.get("milestones") or {}
    entry = entries.get(milestone)
    _require(isinstance(entry, dict), "milestone is absent from authoritative registry")
    _require(entry.get("status") == "LOCKED", "milestone criteria are not locked")
    criteria = entry.get("criteria")
    _require(isinstance(criteria, list) and criteria, "registry criteria are missing")
    registry_ids = [criterion.get("id") for criterion in criteria]
    _require(len(registry_ids) == len(set(registry_ids)), "registry criteria are duplicated")
    prefix = _criterion_prefix(milestone)
    _require(
        all(re.fullmatch(rf"{re.escape(prefix)}-AC-\d{{2,3}}", value or "") for value in registry_ids),
        "registry criterion prefix does not match milestone",
    )
    descriptor_ids = descriptor.get("criterionIds")
    _require(
        isinstance(descriptor_ids, list) and descriptor_ids,
        "milestone criterion lock is missing",
    )
    _require(
        descriptor_ids == registry_ids,
        "milestone criteria differ from authoritative registry",
    )
    expected_report = f"docs/completion/{milestone}-completion-report.md"
    expected_manifest = f"docs/completion/evidence/{milestone}/manifest.json"
    _require(
        descriptor.get("completionReport") == expected_report,
        "completion report path is not milestone-bound",
    )
    _require(
        descriptor.get("manifest") == expected_manifest,
        "manifest path is not milestone-bound",
    )
    criterion_policies: dict[str, dict[str, Any]] = {}
    for criterion in criteria:
        criterion_id = criterion["id"]
        policy = criterion.get("evidencePolicy")
        _require(isinstance(policy, dict), f"{criterion_id}: evidence policy is missing")
        allowed_types = policy.get("allowedTypes")
        _require(
            type(allowed_types) is list
            and len(allowed_types) == len(set(allowed_types))
            and set(allowed_types) <= {"automated", "external"}
            and bool(allowed_types),
            f"{criterion_id}: evidence type policy is invalid",
        )
        if "automated" in allowed_types:
            patterns = policy.get("artifactPatterns")
            _require(
                type(patterns) is list
                and bool(patterns)
                and all(type(pattern) is str and bool(pattern) for pattern in patterns),
                f"{criterion_id}: artifact policy is invalid",
            )
        if "external" in allowed_types:
            targets = policy.get("exactExternalTargets")
            _require(
                type(targets) is list
                and bool(targets)
                and all(type(target) is str and bool(target) for target in targets),
                f"{criterion_id}: external target policy is invalid",
            )
        criterion_policies[criterion_id] = policy
    return expected_report, expected_manifest, criterion_policies


def validate_repository_evidence(
    root: Path,
    state: dict[str, Any],
    evidence_sha: str | None = None,
) -> None:
    evidence_sha = evidence_sha or _run("git", "rev-parse", "HEAD")
    _require(
        state["ralphPhase"] == "awaiting_external_attestations",
        "state is not at the terminal pre-attestation phase",
    )
    validate_milestone_identity(state)
    _require(state["openFindings"] == [], "state contains open findings")
    _require(state["blockers"] == [], "state contains unresolved blockers")
    validate_platform_control_state(state)
    audits = state["independentAuditStatus"]
    _require(
        all(
            audits.get(name) == "pending_external"
            for name in ("specification", "architectureSecurity", "testingEvidence")
        ),
        "in-tree audit state contains a failure or stale result",
    )
    _require(audits.get("auditedSha") is None, "in-tree state predicts an audit SHA")
    terminal = state["terminalAttestation"]
    _require(terminal.get("subject") == "current_pr_head", "invalid attestation subject")
    _require(terminal.get("status") == "pending_external", "invalid attestation state")
    _require_exact_string_list(
        terminal.get("requiredContexts"),
        REQUIRED_AUDITS,
        "attestation contexts",
    )

    milestone = state.get("currentMilestone")
    _require(bool(MILESTONE_RE.fullmatch(milestone or "")), "invalid current milestone")
    registry = load_milestone_registry(root, state, evidence_sha)
    expected_report, expected_manifest, criterion_policies = validate_milestone_descriptor(
        state, registry
    )
    report = _git_blob_bytes(
        evidence_sha,
        expected_report,
        "Completion Report",
    ).decode("utf-8")
    manifest = _strict_json_loads(
        _git_blob_bytes(evidence_sha, expected_manifest, "Evidence Manifest").decode(
            "utf-8"
        ),
        f"{milestone} Evidence Manifest",
    )
    _require(state["implementationSha"] in report, "report implementation SHA mismatch")
    _require("NO-GO" in report, "report production boundary missing")
    validate_manifest(
        manifest,
        state["implementationSha"],
        criterion_policies,
        milestone,
        root,
        evidence_sha,
    )


def validate(args: argparse.Namespace) -> None:
    root = Path(__file__).resolve().parents[1]
    validate_execution_root(root)
    requested = _run("git", "rev-parse", args.sha)
    _require(bool(SHA_RE.fullmatch(requested)), "requested SHA is not a full commit SHA")
    _require(_run("git", "cat-file", "-t", requested) == "commit", "SHA is not a commit")
    _require(_run("git", "rev-parse", "HEAD") == requested, "local HEAD differs")
    _require(not _run("git", "status", "--porcelain"), "worktree is not clean")
    validate_canonical_specs(requested)
    state = _strict_json_loads(
        _git_blob_bytes(
            requested,
            EXECUTION_STATE_PATH,
            "autonomous execution state",
        ).decode("utf-8"),
        "autonomous execution state",
    )
    validate_repository_binding(
        args.repo,
        args.pr,
        _run("git", "remote", "get-url", "origin"),
        state,
    )
    validate_trusted_control_blobs(state, requested)
    validate_repository_evidence(root, state, requested)

    pr = _gh_json(f"repos/{args.repo}/pulls/{args.pr}")
    remote = _gh_json(f"repos/{args.repo}/git/ref/heads/{state['branch']}")
    base_remote = _gh_json(
        f"repos/{args.repo}/git/ref/heads/{state['pullRequest']['base']}"
    )
    validate_identity(pr, remote, base_remote, state, requested)
    validate_base_binding(pr, state, requested)
    validate_ancestry(state, requested)
    validate_platform_control_binding(state, requested)

    statuses = _gh_paginated_array(
        f"repos/{args.repo}/commits/{requested}/statuses",
        "commit statuses",
    )
    mode = validate_platform_control_state(state)
    validate_audit_statuses(
        statuses,
        state["terminalAttestation"],
        repo=args.repo,
        pr_number=args.pr,
        requested=requested,
        base_sha=state["baseSha"],
        require_distinct_publishers=mode == "server_enforced",
    )
    validate_ci_matrix(
        exact_head_ci_matrix(
            args.repo,
            requested,
            branch=state["branch"],
            pr_number=args.pr,
            pr_base_ref=pr["base"]["ref"],
            pr_base_sha=pr["base"]["sha"],
        )
    )

    if mode == "server_enforced":
        trusted_context_apps = state["repositoryPlatformControl"][
            "trustedContextAppIds"
        ]
        for branch in PROTECTED_BRANCHES:
            validate_branch_protection(args.repo, branch, trusted_context_apps)

    _require(state["productionReadiness"] == "NO-GO", "production readiness overclaim")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--sha", default="HEAD")
    args = parser.parse_args()
    try:
        validate(args)
    except (RuntimeError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS: exact-head autonomous merge gate is satisfied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
