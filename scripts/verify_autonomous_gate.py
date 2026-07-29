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
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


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


def validate_branch_protection(repo: str, branch: str) -> None:
    protection = _gh_json(f"repos/{repo}/branches/{branch}/protection")
    checks = protection.get("required_status_checks") or {}
    contexts = {
        item["context"] if isinstance(item, dict) else item
        for item in checks.get("checks", checks.get("contexts", []))
    }
    _require(checks.get("strict") is True, f"{branch}: strict checks are not enabled")
    _require(
        REQUIRED_CI | REQUIRED_AUDITS <= contexts,
        f"{branch}: required exact-head contexts are incomplete",
    )
    _require(
        protection.get("enforce_admins", {}).get("enabled") is True,
        f"{branch}: administrator enforcement is disabled",
    )
    _require(
        protection.get("required_pull_request_reviews") is not None,
        f"{branch}: pull-request-only changes are not enforced",
    )
    _require(
        protection.get("allow_force_pushes", {}).get("enabled") is False,
        f"{branch}: force pushes are allowed",
    )
    _require(
        protection.get("allow_deletions", {}).get("enabled") is False,
        f"{branch}: deletion is allowed",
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

    pr = _gh_json(f"repos/{args.repo}/pulls/{args.pr}")
    _require(pr["state"] == "open", "PR is not open")
    _require(pr["draft"] is False, "PR is still Draft")
    _require(pr["base"]["ref"] == "codex/repository-first-core", "unexpected PR base")
    _require(pr["head"]["sha"] == requested, "PR head differs from requested SHA")
    _require(pr["head"]["ref"] == state["branch"], "PR branch differs from state")
    remote = _gh_json(f"repos/{args.repo}/git/ref/heads/{state['branch']}")
    _require(remote["object"]["sha"] == requested, "remote branch head differs")

    for field in ("baseSha", "implementationSha", "lastVerifiedSha"):
        value = state[field]
        _require(bool(value and SHA_RE.fullmatch(value)), f"{field} is invalid")
        _require(_run("git", "cat-file", "-t", value) == "commit", f"{field} is not a commit")
        _require(_is_ancestor(value, requested), f"{field} is not an ancestor of PR head")

    statuses = _gh_json(f"repos/{args.repo}/commits/{requested}/status")["statuses"]
    successful_statuses = {
        item["context"] for item in statuses if item["state"] == "success"
    }
    _require(REQUIRED_AUDITS <= successful_statuses, "independent audits are incomplete")

    checks = _gh_json(
        f"repos/{args.repo}/commits/{requested}/check-runs"
    )["check_runs"]
    successful_checks = {
        item["name"] for item in checks if item["conclusion"] == "success"
    }
    _require(REQUIRED_CI <= successful_checks, "required CI is incomplete")

    for branch in PROTECTED_BRANCHES:
        validate_branch_protection(args.repo, branch)

    _require(state["productionReadiness"] == "NO-GO", "production readiness overclaim")
    _require(
        (root / "docs" / "completion" / "R0.1-completion-report.md").is_file(),
        "Completion Report missing",
    )
    _require(
        (root / "docs" / "completion" / "evidence" / "R0.1" / "manifest.json").is_file(),
        "Evidence Manifest missing",
    )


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
