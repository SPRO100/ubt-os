#!/usr/bin/env python3
"""Fail-closed local/GitHub validation for an autonomous milestone merge."""

from __future__ import annotations

import argparse
import json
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
PROTECTED_BRANCHES = {"main", "codex/repository-first-core"}
EXPECTED_REPOSITORY = "SPRO100/ubt-os"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
HTTPS_RE = re.compile(r"^https://", re.IGNORECASE)


def _run(*args: str) -> str:
    result = subprocess.run(args, check=False, capture_output=True, text=True)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def _gh_json(endpoint: str) -> Any:
    return json.loads(_run("gh", "api", endpoint))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _is_ancestor(ancestor: str, descendant: str) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def validate_protection_payload(branch: str, protection: dict[str, Any]) -> None:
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
        all(
            isinstance(check_apps.get(context), int)
            and check_apps[context] > 0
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


def validate_branch_protection(repo: str, branch: str) -> None:
    protection = _gh_json(f"repos/{repo}/branches/{branch}/protection")
    validate_protection_payload(branch, protection)


def validate_identity(
    pr: dict[str, Any],
    remote: dict[str, Any],
    state: dict[str, Any],
    requested: str,
) -> None:
    _require(pr["state"] == "open", "PR is not open")
    _require(pr["draft"] is False, "PR is still Draft")
    _require(pr["base"]["ref"] == "codex/repository-first-core", "unexpected PR base")
    _require(pr["head"]["sha"] == requested, "PR head differs from requested SHA")
    _require(pr["head"]["ref"] == state["branch"], "PR branch differs from state")
    _require(remote["object"]["sha"] == requested, "remote branch head differs")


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
    _require(state["pullRequest"]["number"] == pr_number, "PR number differs from state")
    _require(
        state["pullRequest"]["url"]
        == f"https://github.com/{EXPECTED_REPOSITORY}/pull/{pr_number}",
        "PR URL differs from trust domain",
    )


def validate_ancestry(state: dict[str, Any], requested: str) -> None:
    for field in ("baseSha", "implementationSha", "lastVerifiedSha"):
        value = state[field]
        _require(bool(value and SHA_RE.fullmatch(value)), f"{field} is invalid")
        _require(_run("git", "cat-file", "-t", value) == "commit", f"{field} is not a commit")
        _require(_is_ancestor(value, requested), f"{field} is not an ancestor of PR head")


def validate_audit_statuses(
    statuses: list[dict[str, Any]],
    trusted_publishers: dict[str, str | None],
) -> None:
    _require(
        set(trusted_publishers) == REQUIRED_AUDITS,
        "trusted audit publisher mapping is incomplete",
    )
    publishers = list(trusted_publishers.values())
    _require(
        all(isinstance(value, str) and value for value in publishers),
        "trusted audit publisher identity is unresolved",
    )
    _require(len(set(publishers)) == len(REQUIRED_AUDITS), "audit publishers are not independent")
    latest: dict[str, dict[str, Any]] = {}
    for item in statuses:
        context = item.get("context")
        if context not in REQUIRED_AUDITS:
            continue
        current = latest.get(context)
        if current is None or int(item.get("id", 0)) > int(current.get("id", 0)):
            latest[context] = item
    _require(set(latest) == REQUIRED_AUDITS, "independent audits are incomplete")
    targets: set[str] = set()
    for context, item in latest.items():
        _require(item.get("state") == "success", f"{context}: latest status is not success")
        target = item.get("target_url") or ""
        _require(bool(HTTPS_RE.match(target)), f"{context}: durable HTTPS evidence target missing")
        _require(target not in targets, f"{context}: evidence target is not independent")
        targets.add(target)
        creator = (item.get("creator") or {}).get("login")
        _require(
            creator == trusted_publishers[context],
            f"{context}: untrusted status publisher",
        )


def validate_ci_matrix(matrix: dict[str, set[str]]) -> None:
    for event in ("push", "pull_request"):
        _require(event in matrix, f"{event} CI suite is missing")
        _require(
            REQUIRED_CI <= matrix[event],
            f"{event} CI contexts are incomplete",
        )


def exact_head_ci_matrix(repo: str, requested: str) -> dict[str, set[str]]:
    matrix: dict[str, set[str]] = {}
    suites = _gh_json(f"repos/{repo}/commits/{requested}/check-suites")["check_suites"]
    for suite in suites:
        event = suite.get("event")
        if event not in {"push", "pull_request"}:
            continue
        if suite.get("conclusion") != "success":
            continue
        if suite.get("head_sha") != requested:
            continue
        if (suite.get("app") or {}).get("slug") != "github-actions":
            continue
        runs = _gh_json(
            f"repos/{repo}/check-suites/{suite['id']}/check-runs"
        )["check_runs"]
        successful = {
            item["name"]
            for item in runs
            if item.get("conclusion") == "success"
            and item.get("head_sha") == requested
            and (item.get("app") or {}).get("slug") == "github-actions"
            and HTTPS_RE.match(item.get("details_url") or "")
        }
        matrix.setdefault(event, set()).update(successful)
    return matrix


def validate_repository_evidence(
    root: Path,
    state: dict[str, Any],
) -> None:
    _require(
        state["ralphPhase"] == "awaiting_external_attestations",
        "state is not at the terminal pre-attestation phase",
    )
    _require(state["openFindings"] == [], "state contains open findings")
    _require(state["blockers"] == [], "state contains unresolved blockers")
    _require(
        state["branchProtection"].get("verified") is True,
        "state does not record verified branch protection",
    )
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
    _require(
        set(terminal.get("requiredContexts", [])) == REQUIRED_AUDITS,
        "attestation contexts differ from protocol",
    )

    report_path = root / "docs" / "completion" / "R0.1-completion-report.md"
    manifest_path = root / "docs" / "completion" / "evidence" / "R0.1" / "manifest.json"
    _require(report_path.is_file(), "Completion Report missing")
    _require(manifest_path.is_file(), "Evidence Manifest missing")
    report = report_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    _require(state["implementationSha"] in report, "report implementation SHA mismatch")
    _require("NO-GO" in report, "report production boundary missing")
    _require(manifest.get("commit_sha") == state["implementationSha"], "manifest SHA mismatch")
    _require(manifest.get("owner_accepted") is False, "owner acceptance is overclaimed")
    boundary = manifest.get("evidence_boundary") or {}
    _require(boundary.get("production_readiness") == "no_go", "manifest readiness overclaim")
    _require(boundary.get("runtime_evidence_claimed") is False, "runtime evidence overclaim")
    allowed_pending = {
        "pending_external_exact_head_attestation",
        "pending_exact_head_reaudit",
    }
    for criterion in manifest.get("criteria", []):
        if criterion.get("status") == "blocked":
            _require(
                criterion.get("disposition") in allowed_pending,
                f"{criterion.get('id')}: unresolved non-attestation blocker",
            )


def validate(args: argparse.Namespace) -> None:
    root = Path(__file__).resolve().parents[1]
    state_path = root / "docs" / "governance" / "autonomous-execution-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    requested = _run("git", "rev-parse", args.sha)
    _require(bool(SHA_RE.fullmatch(requested)), "requested SHA is not a full commit SHA")
    _require(_run("git", "cat-file", "-t", requested) == "commit", "SHA is not a commit")
    _require(_run("git", "rev-parse", "HEAD") == requested, "local HEAD differs")
    _require(not _run("git", "status", "--porcelain"), "worktree is not clean")
    validate_repository_binding(
        args.repo,
        args.pr,
        _run("git", "remote", "get-url", "origin"),
        state,
    )
    validate_repository_evidence(root, state)

    pr = _gh_json(f"repos/{args.repo}/pulls/{args.pr}")
    remote = _gh_json(f"repos/{args.repo}/git/ref/heads/{state['branch']}")
    validate_identity(pr, remote, state, requested)
    validate_ancestry(state, requested)

    statuses = _gh_json(f"repos/{args.repo}/commits/{requested}/status")["statuses"]
    validate_audit_statuses(statuses, state["terminalAttestation"]["trustedPublishers"])
    validate_ci_matrix(exact_head_ci_matrix(args.repo, requested))

    for branch in PROTECTED_BRANCHES:
        validate_branch_protection(args.repo, branch)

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
