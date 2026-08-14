from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE = ROOT / "docs" / "governance"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_canonical_spec_hashes_are_immutable() -> None:
    assert _sha256(ROOT / "UBT-OS-Codex-Spec-v3.0-2026-07-25.md") == (
        "b2fbdc43573b81b6ae3f154529d6bb73e2af8bd518cb9e7cedeb3d004f686d38"
    )
    assert _sha256(ROOT / "UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md") == (
        "71e182ec081e1c1e7c0acffb59e8899c795ab044645d00822b729e05fb3fc5b9"
    )


def test_gate_rechecks_canonical_tree_bytes_and_regular_control_blobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_canonical_tree", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    head = module._run("git", "rev-parse", "HEAD")
    module.validate_canonical_specs(head)
    with pytest.raises(RuntimeError, match="canonical spec hash mismatch"):
        monkeypatch.setattr(module, "_run_bytes", lambda *args: b"tampered")
        module.validate_canonical_specs(head)
    with pytest.raises(RuntimeError, match="not a regular Git blob"):
        module._git_blob_bytes(head, ".git", "metadata")


def test_github_api_host_is_pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_github_host", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        module,
        "_run",
        lambda *args: calls.append(args) or "{}",
    )
    module._gh_json("repos/SPRO100/ubt-os/pulls/63")
    assert calls == [("gh", "api", "--hostname", "github.com", "repos/SPRO100/ubt-os/pulls/63")]


def test_traceability_and_runtime_register_are_complete() -> None:
    matrix = (GOVERNANCE / "spec-traceability-matrix.md").read_text(encoding="utf-8")
    ids = re.findall(r"^\| (V[34]-[A-Z0-9-]+) ", matrix, re.MULTILINE)
    assert len(ids) == 91
    assert len(set(ids)) == 91
    assert "ROADMAP-GAP" not in matrix
    for requirement_id in (
        "V3-ACC-001",
        "V3-CUR-001",
        "V3-MON-001",
        "V3-SAA-001",
        "V4-C10-001",
    ):
        row = next(line for line in matrix.splitlines() if line.startswith(f"| {requirement_id} "))
        assert "RESOLVED BY OWNER AMENDMENT" in row
    assert "Fleet-scale criterion needs clarification" not in matrix
    assert "Fleet-scale acceptance should be made explicit" not in matrix
    assert (
        "Content Blueprint → Master Creative → Creative Revision → "
        "Platform Variant → Account Edition → Publication Job"
    ) in matrix

    register = (GOVERNANCE / "deferred-infrastructure-register.md").read_text(
        encoding="utf-8"
    )
    rows = [
        line for line in register.splitlines() if re.match(r"^\| DIR-\d{3} \|", line)
    ]
    dir_ids = [re.match(r"^\| (DIR-\d{3}) \|", line).group(1) for line in rows]
    assert dir_ids == [f"DIR-{number:03d}" for number in range(1, 32)]
    assert len(set(dir_ids)) == 31
    for row in rows:
        columns = [column.strip() for column in row.strip("|").split("|")]
        assert len(columns) == 10
        assert all(columns)
        assert columns[6] != "-"
        assert columns[7] != "-"
    assert "ALL ITEMS UNEXECUTED" in register
    assert "No deferred task may be closed by a mock" in register


def test_r01_external_audit_criterion_matches_locked_policy() -> None:
    registry = json.loads(
        (GOVERNANCE / "autonomous-milestone-evidence-registry.json").read_text(
            encoding="utf-8"
        )
    )
    manifest = json.loads(
        (ROOT / "docs" / "completion" / "evidence" / "R0.1" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    locked = next(
        item for item in registry["milestones"]["R0.1"]["criteria"] if item["id"] == "R01-AC-07"
    )
    actual = next(item for item in manifest["criteria"] if item["id"] == "R01-AC-07")
    assert locked["evidencePolicy"]["allowedTypes"] == ["external"]
    assert actual["evidence_type"] == "external"
    assert actual["artifact"] == "https://github.com/SPRO100/ubt-os/pull/63"


def test_initial_runtime_gates_remain_22_and_exclude_r11() -> None:
    roadmap = (GOVERNANCE / "repository-first-roadmap.md").read_text(encoding="utf-8")
    gate_block = roadmap.split("All of the following remain mandatory:", 1)[1].split(
        "All 22 gates above are mandatory", 1
    )[0]
    gate_lines = [line for line in gate_block.splitlines() if re.match(r"^\d+\.", line)]
    assert [int(line.split(".", 1)[0]) for line in gate_lines] == list(range(1, 23))
    assert "R11" not in "\n".join(gate_lines)
    assert "production readiness is `NO-GO`" in roadmap
    matrix = (GOVERNANCE / "spec-traceability-matrix.md").read_text(encoding="utf-8")
    rg_ids = set(re.findall(r"RG-\d{2}", matrix))
    assert {f"RG-{number:02d}" for number in range(1, 23)} <= rg_ids


def test_source_adapter_contract_is_fully_mapped() -> None:
    roadmap = (GOVERNANCE / "repository-first-roadmap.md").read_text(encoding="utf-8")
    amendment = (GOVERNANCE / "R0.1-roadmap-amendment.md").read_text(encoding="utf-8")
    matrix = (GOVERNANCE / "spec-traceability-matrix.md").read_text(encoding="utf-8")
    combined = "\n".join((roadmap, amendment, matrix))
    for phrase in (
        "campaign/offer import",
        "terms snapshots",
        "allowed GEO/platform",
        "link/sub-ID",
        "conversion/payout",
        "correction/reversal",
        "connection health",
        "S2S postback",
        "last successful synchronization",
        "schema version",
        "affiliate network",
        "direct advertiser",
        "own business",
        "marketplace",
        "content rewards",
        "social monetization",
        "manual source",
        "custom source",
        "S2S/Webhook → API → Scheduled import → CSV → Manual",
    ):
        assert phrase in combined
    assert "RESOLVED BY R0.1 AUDIT REMEDIATION" in matrix


def test_autonomous_state_and_visual_inventory_are_restart_safe() -> None:
    state = json.loads((GOVERNANCE / "autonomous-execution-state.json").read_text(encoding="utf-8"))
    required = {
        "currentMilestone",
        "ralphPhase",
        "branch",
        "baseSha",
        "implementationSha",
        "lastVerifiedSha",
        "pullRequest",
        "milestoneEvidence",
        "iteration",
        "milestoneRequirements",
        "testStatus",
        "independentAuditStatus",
        "terminalAttestation",
        "repositoryPlatformControl",
        "branchProtection",
        "openFindings",
        "deferredTasks",
        "nextStep",
        "blockers",
        "productionReadiness",
    }
    assert required <= state.keys()
    assert state["productionReadiness"] == "NO-GO"
    assert state["pullRequest"]["lifecycle"] in {"draft", "ready", "merged", "closed"}
    assert state["pullRequest"]["base"] == "codex/repository-first-core"
    if state["currentMilestone"] == "R0.1":
        assert state["pullRequest"]["head"] == "codex/r00-spec-traceability"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R0.1-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R0.1/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R01-AC-{number:02d}" for number in range(1, 11)
        }
    elif state["currentMilestone"] == "R1":
        assert state["currentMilestone"] == "R1"
        assert state["pullRequest"]["head"] == "codex/r01-domain-contract-foundation"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R1-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R1/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R1-AC-{number:02d}" for number in range(1, 9)
        }
    elif state["currentMilestone"] == "R2":
        assert state["currentMilestone"] == "R2"
        assert state["pullRequest"]["head"] == "codex/r02-project-brain-core"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R2-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R2/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R2-AC-{number:02d}" for number in range(1, 8)
        }
    elif state["currentMilestone"] == "R3":
        assert state["currentMilestone"] == "R3"
        assert state["pullRequest"]["head"] == "codex/r03-content-production-core"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R3-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R3/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R3-AC-{number:02d}" for number in range(1, 8)
        }
    elif state["currentMilestone"] == "R5":
        assert state["pullRequest"]["head"] == "codex/r05-attribution-economics-core"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R5-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R5/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R5-AC-{number:02d}" for number in range(1, 12)
        }
    elif state["currentMilestone"] == "R6":
        assert state["pullRequest"]["head"] == "codex/r06-control-surfaces-core"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R6-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R6/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R6-AC-{number:02d}" for number in range(1, 16)
        }
    else:
        assert state["currentMilestone"] == "R4"
        assert state["pullRequest"]["head"] == "codex/r04-account-fleet-core"
        assert state["milestoneEvidence"]["completionReport"] == (
            "docs/completion/R4-completion-report.md"
        )
        assert state["milestoneEvidence"]["manifest"] == (
            "docs/completion/evidence/R4/manifest.json"
        )
        assert set(state["milestoneEvidence"]["criterionIds"]) == {
            f"R4-AC-{number:02d}" for number in range(1, 12)
        }
    assert state["milestoneEvidence"]["registryPath"] == (
        "docs/governance/autonomous-milestone-evidence-registry.json"
    )
    assert state["milestoneEvidence"]["registrySource"] in {
        "current_r0.1_bootstrap",
        "integration_base",
    }
    sha_pattern = re.compile(r"^[0-9a-f]{40}$")
    for field in ("baseSha", "implementationSha", "lastVerifiedSha"):
        assert sha_pattern.fullmatch(state[field])
    audited_sha = state["independentAuditStatus"]["auditedSha"]
    assert audited_sha is None or sha_pattern.fullmatch(audited_sha)
    assert state["terminalAttestation"]["subject"] == "current_pr_head"
    assert set(state["terminalAttestation"]["requiredContexts"]) == {
        "independent-audit/specification",
        "independent-audit/architecture-security",
        "independent-audit/testing-evidence",
    }
    assert set(state["branchProtection"]["branches"]) == {
        "main",
        "codex/repository-first-core",
    }
    assert state["repositoryPlatformControl"]["mode"] in {
        "server_enforced",
        "procedural_fail_closed",
    }
    assert state["repositoryPlatformControl"]["ownerAuthorized"] is True

    inventory = json.loads(
        (ROOT / "docs" / "design" / "dashboard-v4-reference-inventory.json").read_text(encoding="utf-8")
    )
    assert inventory["rules"]["binaryFilesCommitted"] is False
    assert inventory["rules"]["implementationBlockedUntilHashVerifiedAndOwnerApproved"] is True
    assert inventory["rules"]["silentReplacementProhibited"] is True
    assert len(inventory["files"]) == 2
    assert {item["sha256"] for item in inventory["files"]} == {
        "41a7e9e53501e0c2f041af5cd0110e53c79685b3726c2093d0487b170b043078",
        "e7a32298a961387f3cd2bb51a11e1886b284a063aa1518dbad7fd9c9667e83fa",
    }
    transcript = (
        ROOT / "docs" / "completion" / "evidence" / "R0.1" / "inventory-verification.md"
    ).read_text(encoding="utf-8")
    assert inventory["generatedFrom"]["packageSha256"] in transcript
    for item in inventory["files"]:
        assert item["sourceName"] in transcript
        assert item["sha256"] in transcript
        assert f"{item['width']} × {item['height']}" in transcript


def test_r01_completion_evidence_is_present_and_bounded() -> None:
    report = (ROOT / "docs" / "completion" / "R0.1-completion-report.md").read_text(
        encoding="utf-8"
    )
    for section in range(1, 13):
        assert re.search(rf"^## {section}\.", report, re.MULTILINE)
    assert "production readiness: `NO-GO`" in report
    assert "R1 has not" in report

    manifest_path = ROOT / "docs" / "completion" / "evidence" / "R0.1" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["phase"] == "R0.1"
    assert re.fullmatch(r"[0-9a-f]{40}", manifest["commit_sha"])
    assert manifest["environment"] == "test"
    assert manifest["owner_accepted"] is False
    assert manifest["evidence_boundary"]["runtime_evidence_claimed"] is False
    assert manifest["evidence_boundary"]["production_readiness"] == "no_go"
    assert len({criterion["id"] for criterion in manifest["criteria"]}) == len(
        manifest["criteria"]
    )
    for criterion in manifest["criteria"]:
        assert criterion["required_level"] == "E1"
        assert criterion["status"] in {"pass", "fail", "blocked"}
        assert criterion["evidence_type"] in {"automated", "external", "owner"}
        artifact = criterion["artifact"]
        if not artifact.startswith("https://"):
            assert (manifest_path.parent / artifact).resolve().exists()
    assert manifest["blocked_items"]


def test_c1_automated_evidence_points_to_a_test() -> None:
    manifest = json.loads(
        (ROOT / "docs" / "completion" / "evidence" / "C1" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    criterion = next(item for item in manifest["criteria"] if item["id"] == "C1-AC-10")
    assert criterion["evidence_type"] == "automated"
    assert criterion["artifact"].endswith("tests/test_orchestrator_integration_spine.py")


def test_fail_closed_gate_validator_declares_all_required_contexts() -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_autonomous_gate", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    assert module.REQUIRED_CI == {"test", "security", "dashboard"}
    assert module.REQUIRED_AUDITS == {
        "independent-audit/specification",
        "independent-audit/architecture-security",
        "independent-audit/testing-evidence",
    }
    assert module.PROTECTED_BRANCHES == {"main", "codex/repository-first-core"}
    assert module.PLATFORM_MODES == {"server_enforced", "procedural_fail_closed"}
    assert module.EXPECTED_REPOSITORY == "SPRO100/ubt-os"
    assert module.EXPECTED_CI_NAME == "CI"
    assert module.EXPECTED_CI_PATH == ".github/workflows/ci.yml"
    assert module.GITHUB_ACTIONS_APP_ID == 15368
    assert module.GITHUB_ACTIONS_APP_SLUG == "github-actions"
    assert module.R01_BOOTSTRAP_PR == 63
    assert module.R01_BOOTSTRAP_BRANCH == "codex/r00-spec-traceability"
    assert module.R01_BOOTSTRAP_BASE == (
        "4807f3ef304fdf9d66534fa9d55426042465eef6"
    )
    assert module.R01_AUTHORIZATION_SHA == (
        "786dd1bff6c01b8cf307759c2b9b8fecadf39310"
    )
    assert module.R01_AUTHORIZED_MODE == "procedural_fail_closed"
    assert set(module.R01_TERMINAL_PENDING) == {
        "R01-AC-07",
        "R01-AC-08",
        "R01-AC-10",
    }
    assert module.MILESTONE_RE.fullmatch("R0.1")
    assert module.MILESTONE_RE.fullmatch("R9")
    assert not module.MILESTONE_RE.fullmatch("R11")


def test_gate_validator_rejects_missing_event_audit_identity_ancestry_and_protection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_autonomous_gate_behavior", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    real_run = module._run

    complete = {"test", "security", "dashboard"}
    module.validate_ci_matrix({"push": complete, "pull_request": complete})
    with pytest.raises(RuntimeError, match="pull_request CI suite is missing"):
        module.validate_ci_matrix({"push": complete})
    with pytest.raises(RuntimeError, match="push CI contexts are incomplete"):
        module.validate_ci_matrix(
            {"push": {"test", "security"}, "pull_request": complete}
        )

    requested = "a" * 40
    base_sha_for_ci = "c" * 40
    branch_for_ci = "codex/r00-spec-traceability"
    pr_link = {
        "number": 63,
        "url": "https://api.github.com/repos/SPRO100/ubt-os/pulls/63",
        "head": {
            "ref": branch_for_ci,
            "sha": requested,
            "repo": {"url": "https://api.github.com/repos/SPRO100/ubt-os"},
        },
        "base": {
            "ref": "codex/repository-first-core",
            "sha": base_sha_for_ci,
            "repo": {"url": "https://api.github.com/repos/SPRO100/ubt-os"},
        },
    }
    ci_identity = {
        "repo": "SPRO100/ubt-os",
        "branch": branch_for_ci,
        "pr_number": 63,
        "pr_base_ref": "codex/repository-first-core",
        "pr_base_sha": base_sha_for_ci,
        "trusted_run_ids": {101, 102},
    }
    actions_runs = [
        {
            "id": 101,
            "check_suite_id": 1001,
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "head_sha": requested,
            "head_branch": branch_for_ci,
            "head_commit": {"id": requested},
            "repository": {"full_name": "SPRO100/ubt-os"},
            "head_repository": {"full_name": "SPRO100/ubt-os"},
            "pull_requests": [pr_link],
            "name": "CI",
            "path": ".github/workflows/ci.yml",
            "run_attempt": 1,
            "updated_at": "2026-07-29T18:00:00Z",
        },
        {
            "id": 102,
            "check_suite_id": 1002,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "head_sha": requested,
            "head_branch": branch_for_ci,
            "head_commit": {"id": requested},
            "repository": {"full_name": "SPRO100/ubt-os"},
            "head_repository": {"full_name": "SPRO100/ubt-os"},
            "pull_requests": [pr_link],
            "name": "CI",
            "path": ".github/workflows/ci.yml",
            "run_attempt": 1,
            "updated_at": "2026-07-29T18:00:01Z",
        },
    ]
    jobs = {
        (run["id"], run["run_attempt"]): [
            {
                "id": run["id"] * 100 + index,
                "run_id": run["id"],
                "head_sha": requested,
                "workflow_name": "CI",
                "name": name,
                "status": "completed",
                "conclusion": "success",
                "html_url": (
                    "https://github.com/SPRO100/ubt-os/actions/runs/"
                    f"{run['id']}/job/{run['id'] * 100 + index}"
                ),
            }
            for index, name in enumerate(sorted(complete), start=1)
        ]
        for run in actions_runs
    }
    assert module.ci_matrix_from_actions_payload(
        actions_runs, jobs, requested, **ci_identity
    ) == {
        "push": complete,
        "pull_request": complete,
    }
    assert module.ci_matrix_from_actions_payload(
        actions_runs
        + [
                {
                    **actions_runs[0],
                    "id": 99,
                    "run_attempt": 2,
                    "updated_at": "2026-07-29T19:00:00Z",
                    "conclusion": "failure",
                }
        ],
        jobs,
        requested,
        **{**ci_identity, "trusted_run_ids": {99, 101, 102}},
    ) == {"pull_request": complete}

    wrong_branch = json.loads(json.dumps(actions_runs))
    wrong_branch[0]["head_branch"] = "other-branch"
    assert module.ci_matrix_from_actions_payload(
        wrong_branch, jobs, requested, **ci_identity
    ) == {"pull_request": complete}

    wrong_pr = json.loads(json.dumps(actions_runs))
    wrong_pr[1]["pull_requests"][0]["number"] = 999
    assert module.ci_matrix_from_actions_payload(
        wrong_pr, jobs, requested, **ci_identity
    ) == {"push": complete}

    wrong_base = json.loads(json.dumps(actions_runs))
    wrong_base[1]["pull_requests"][0]["base"]["sha"] = "d" * 40
    assert module.ci_matrix_from_actions_payload(
        wrong_base, jobs, requested, **ci_identity
    ) == {"push": complete}

    boolean_job_run = json.loads(json.dumps(actions_runs[0]))
    boolean_job_run["id"] = 1
    boolean_job = json.loads(json.dumps(jobs[(101, 1)]))
    for job in boolean_job:
        job["run_id"] = True
        job["html_url"] = job["html_url"].replace(
            "/runs/101/", "/runs/1/"
        )
    with pytest.raises(RuntimeError, match="Actions job identity is invalid"):
        module.ci_matrix_from_actions_payload(
            [boolean_job_run],
            {(1, 1): boolean_job},
            requested,
            **{**ci_identity, "trusted_run_ids": {1}},
        )

    untrusted_app = {**ci_identity, "trusted_run_ids": {101}}
    assert module.ci_matrix_from_actions_payload(
        actions_runs, jobs, requested, **untrusted_app
    ) == {"push": complete}

    audit_comments: dict[int, dict] = {}

    def fake_gh_json(endpoint: str) -> dict:
        if endpoint.startswith("repos/SPRO100/ubt-os/actions/runs?"):
            return {"total_count": len(actions_runs), "workflow_runs": actions_runs}
        if "/check-suites/" in endpoint:
            suite_id = int(endpoint.rsplit("/", 1)[1])
            return {
                "id": suite_id,
                "head_sha": requested,
                "head_branch": branch_for_ci,
                "head_commit": {"id": requested},
                "repository": {"full_name": "SPRO100/ubt-os"},
                "pull_requests": [pr_link],
                "app": {
                    "id": 15368,
                    "slug": "github-actions",
                    "owner": {"login": "github"},
                },
            }
        if "/issues/comments/" in endpoint:
            comment_id = int(endpoint.rsplit("/", 1)[1])
            if comment_id not in audit_comments:
                raise RuntimeError("audit comment is unreachable")
            return audit_comments[comment_id]
        suffix = endpoint.split("/actions/runs/", 1)[1]
        run_id = int(suffix.split("/", 1)[0])
        attempt = int(suffix.split("/attempts/", 1)[1].split("/", 1)[0])
        return {
            "total_count": len(jobs[(run_id, attempt)]),
            "jobs": jobs[(run_id, attempt)],
        }

    monkeypatch.setattr(module, "_gh_json", fake_gh_json)
    assert module.exact_head_ci_matrix(
        "SPRO100/ubt-os",
        requested,
        **{
            key: value
            for key, value in ci_identity.items()
            if key not in {"repo", "trusted_run_ids"}
        },
    ) == {
        "push": complete,
        "pull_request": complete,
    }

    publishers = {
        context: f"auditor-{index}"
        for index, context in enumerate(sorted(module.REQUIRED_AUDITS), start=1)
    }
    base_sha = "c" * 40

    def audit_fixture(
        context: str,
        index: int,
        publisher: str,
        session: str,
    ) -> dict:
        comment_id = 9000 + index
        target = (
            "https://github.com/SPRO100/ubt-os/pull/63"
            f"#issuecomment-{comment_id}"
        )
        envelope = {
            "schemaVersion": "1.0",
            "auditClass": module.AUDIT_CLASSES[context],
            "auditorSessionId": session,
            "auditedSha": requested,
            "baseSha": base_sha,
            "verdict": "pass",
            "unresolvedFindings": {
                "critical": 0,
                "high": 0,
                "specification": 0,
            },
            "summary": f"Independent {context} audit passed.",
        }
        body = (
            "<!-- UBT-OS-AUDIT-ATTESTATION\n"
            f"{json.dumps(envelope)}\n-->\n"
            "## Independent audit report\n\nEvidence reviewed independently."
        )
        audit_comments[comment_id] = {
            "html_url": target,
            "user": {"login": publisher},
            "created_at": "2026-08-03T12:00:00Z",
            "updated_at": "2026-08-03T12:00:00Z",
            "body": body,
        }
        return {
            "id": index,
            "sha": requested,
            "url": f"https://api.github.com/repos/SPRO100/ubt-os/statuses/{requested}",
            "context": context,
            "state": "success",
            "target_url": target,
            "creator": {"login": publisher},
            "description": (
                "ubt-os-audit-sha256:"
                + hashlib.sha256(body.encode("utf-8")).hexdigest()
            ),
        }

    def terminal_attestation(publisher_map: dict[str, str]) -> dict:
        return {
            "auditModel": "three_independent_subagent_sessions",
            "transportIsAuditorIdentity": False,
            "trustedTransportPublishers": publisher_map,
        }

    passing_audits = [
        audit_fixture(
            context,
            index,
            publishers[context],
            f"server-auditor-session-{index}",
        )
        for index, context in enumerate(sorted(module.REQUIRED_AUDITS), start=1)
    ]
    module.validate_audit_statuses(
        passing_audits,
        terminal_attestation(publishers),
        repo="SPRO100/ubt-os",
        pr_number=63,
        requested=requested,
        base_sha=base_sha,
        require_distinct_publishers=True,
    )
    wrong_status_sha = json.loads(json.dumps(passing_audits))
    wrong_status_sha[0]["sha"] = "b" * 40
    with pytest.raises(RuntimeError, match="commit status identity"):
        module.validate_audit_statuses(
            wrong_status_sha,
            terminal_attestation(publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=True,
        )
    with pytest.raises(RuntimeError, match="independent audits are incomplete"):
        module.validate_audit_statuses(
            passing_audits[:-1],
            terminal_attestation(publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=True,
        )
    with pytest.raises(RuntimeError, match="latest status is not success"):
        module.validate_audit_statuses(
            passing_audits
            + [
                {
                    **passing_audits[0],
                    "id": 99,
                    "state": "failure",
                }
            ],
            terminal_attestation(publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=True,
        )
    duplicated_publishers = dict(publishers)
    duplicated_publishers[next(iter(duplicated_publishers))] = list(
        duplicated_publishers.values()
    )[1]
    with pytest.raises(RuntimeError, match="publishers are not distinct"):
        module.validate_audit_statuses(
            passing_audits,
            terminal_attestation(duplicated_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=True,
        )
    procedural_publishers = {
        context: "SPRO100" for context in module.REQUIRED_AUDITS
    }
    procedural_audits = [
        audit_fixture(
            context,
            index + 10,
            "SPRO100",
            f"subagent-auditor-session-{index}",
        )
        for index, context in enumerate(sorted(module.REQUIRED_AUDITS), start=1)
    ]
    module.validate_audit_statuses(
        procedural_audits,
        terminal_attestation(procedural_publishers),
        repo="SPRO100/ubt-os",
        pr_number=63,
        requested=requested,
        base_sha=base_sha,
        require_distinct_publishers=False,
    )
    duplicated_targets = json.loads(json.dumps(procedural_audits))
    duplicated_targets[1]["target_url"] = duplicated_targets[0]["target_url"]
    with pytest.raises(RuntimeError, match="evidence target is not independent"):
        module.validate_audit_statuses(
            duplicated_targets,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    fragment_alias = json.loads(json.dumps(procedural_audits))
    fragment_alias[0]["target_url"] = (
        "https://github.com/SPRO100/ubt-os/pull/63#audit-1"
    )
    with pytest.raises(RuntimeError, match="not a canonical PR comment"):
        module.validate_audit_statuses(
            fragment_alias,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    query_alias = json.loads(json.dumps(procedural_audits))
    query_alias[0]["target_url"] = (
        f"{query_alias[0]['target_url']}?duplicate=1"
    )
    with pytest.raises(RuntimeError, match="not a canonical PR comment"):
        module.validate_audit_statuses(
            query_alias,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    missing_model = terminal_attestation(procedural_publishers)
    missing_model.pop("auditModel")
    with pytest.raises(RuntimeError, match="audit model"):
        module.validate_audit_statuses(
            procedural_audits,
            missing_model,
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    false_identity = terminal_attestation(procedural_publishers)
    false_identity["transportIsAuditorIdentity"] = True
    with pytest.raises(RuntimeError, match="incorrectly represented"):
        module.validate_audit_statuses(
            procedural_audits,
            false_identity,
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    unreachable = json.loads(json.dumps(procedural_audits))
    unreachable[0]["target_url"] = (
        "https://github.com/SPRO100/ubt-os/pull/63#issuecomment-999999"
    )
    with pytest.raises(RuntimeError, match="unreachable"):
        module.validate_audit_statuses(
            unreachable,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    first_comment_id = int(
        procedural_audits[0]["target_url"].rsplit("issuecomment-", 1)[1]
    )
    valid_first_comment = json.loads(json.dumps(audit_comments[first_comment_id]))
    first_status = procedural_audits[0]

    def sync_first_status_digest() -> None:
        first_status["description"] = (
            "ubt-os-audit-sha256:"
            + hashlib.sha256(
                audit_comments[first_comment_id]["body"].encode("utf-8")
            ).hexdigest()
        )

    edited_comment = json.loads(json.dumps(valid_first_comment))
    audit_comments[first_comment_id]["updated_at"] = "2026-08-03T12:00:01Z"
    with pytest.raises(RuntimeError, match="comment was edited"):
        module.validate_audit_statuses(
            procedural_audits,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    audit_comments[first_comment_id] = edited_comment
    api_shape_audits = [
        {key: value for key, value in item.items() if key != "sha"}
        for item in procedural_audits
    ]
    module.validate_audit_statuses(
        api_shape_audits,
        terminal_attestation(procedural_publishers),
        repo="SPRO100/ubt-os",
        pr_number=63,
        requested=requested,
        base_sha=base_sha,
        require_distinct_publishers=False,
    )
    first_status["description"] = "ubt-os-audit-sha256:" + "0" * 64
    with pytest.raises(RuntimeError, match="digest does not match"):
        module.validate_audit_statuses(
            procedural_audits,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    sync_first_status_digest()
    audit_comments[first_comment_id]["body"] = audit_comments[first_comment_id][
        "body"
    ].replace("subagent-auditor-session-1", "bad")
    sync_first_status_digest()
    with pytest.raises(RuntimeError, match="session ID"):
        module.validate_audit_statuses(
            procedural_audits,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    audit_comments[first_comment_id] = json.loads(json.dumps(valid_first_comment))
    duplicate_cases = [
        ('"verdict": "pass"', '"verdict": "fail", "verdict": "pass"'),
        (
            f'"auditedSha": "{requested}"',
            f'"auditedSha": "{"b" * 40}", "auditedSha": "{requested}"',
        ),
        (
            '"auditClass": "architecture-security"',
            '"auditClass": "testing-evidence", '
            '"auditClass": "architecture-security"',
        ),
        (
            '"auditorSessionId": "subagent-auditor-session-1"',
            '"auditorSessionId": "other-auditor-session", '
            '"auditorSessionId": "subagent-auditor-session-1"',
        ),
        ('"critical": 0', '"critical": 7, "critical": 0'),
    ]
    for original, contradictory in duplicate_cases:
        audit_comments[first_comment_id] = json.loads(
            json.dumps(valid_first_comment)
        )
        audit_comments[first_comment_id]["body"] = audit_comments[
            first_comment_id
        ]["body"].replace(original, contradictory)
        sync_first_status_digest()
        with pytest.raises(RuntimeError, match="invalid or contradictory JSON"):
            module.validate_audit_statuses(
                procedural_audits,
                terminal_attestation(procedural_publishers),
                repo="SPRO100/ubt-os",
                pr_number=63,
                requested=requested,
                base_sha=base_sha,
                require_distinct_publishers=False,
            )
    audit_comments[first_comment_id] = json.loads(json.dumps(valid_first_comment))
    audit_comments[first_comment_id]["body"] = audit_comments[first_comment_id][
        "body"
    ].replace(requested, "b" * 40)
    sync_first_status_digest()
    with pytest.raises(RuntimeError, match="audited SHA mismatch"):
        module.validate_audit_statuses(
            procedural_audits,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    audit_comments[first_comment_id] = json.loads(json.dumps(valid_first_comment))
    audit_comments[first_comment_id]["body"] = audit_comments[first_comment_id][
        "body"
    ].replace('"critical": 0', '"critical": false')
    sync_first_status_digest()
    with pytest.raises(RuntimeError, match="unresolved critical"):
        module.validate_audit_statuses(
            procedural_audits,
            terminal_attestation(procedural_publishers),
            repo="SPRO100/ubt-os",
            pr_number=63,
            requested=requested,
            base_sha=base_sha,
            require_distinct_publishers=False,
        )
    audit_comments[first_comment_id] = json.loads(json.dumps(valid_first_comment))

    state = {
        "branch": "codex/r00-spec-traceability",
        "pullRequest": {
            "base": "codex/repository-first-core",
            "head": "codex/r00-spec-traceability",
        },
    }
    pr = {
        "state": "open",
        "draft": False,
        "base": {"ref": "codex/repository-first-core", "sha": "c" * 40},
        "head": {"sha": requested, "ref": state["branch"]},
    }
    remote = {"object": {"sha": requested}}
    base_remote = {"object": {"sha": "c" * 40}}
    module.validate_identity(pr, remote, base_remote, state, requested)
    with pytest.raises(RuntimeError, match="PR head differs"):
        module.validate_identity(
            {**pr, "head": {**pr["head"], "sha": "b" * 40}},
            remote,
            base_remote,
            state,
            requested,
        )
    with pytest.raises(RuntimeError, match="remote branch head differs"):
        module.validate_identity(
            pr, {"object": {"sha": "b" * 40}}, base_remote, state, requested
        )
    with pytest.raises(RuntimeError, match="PR base SHA differs"):
        module.validate_identity(
            pr, remote, {"object": {"sha": "d" * 40}}, state, requested
        )
    wrong_state_base = json.loads(json.dumps(state))
    wrong_state_base["pullRequest"]["base"] = "main"
    with pytest.raises(RuntimeError, match="base ref differs from state"):
        module.validate_identity(pr, remote, base_remote, wrong_state_base, requested)
    wrong_state_head = json.loads(json.dumps(state))
    wrong_state_head["pullRequest"]["head"] = "codex/other"
    with pytest.raises(RuntimeError, match="head ref differs from state"):
        module.validate_identity(pr, remote, base_remote, wrong_state_head, requested)
    binding_state = {
        "pullRequest": {
            "number": 63,
            "url": "https://github.com/SPRO100/ubt-os/pull/63",
        }
    }
    module.validate_repository_binding(
        "SPRO100/ubt-os",
        63,
        "https://github.com/SPRO100/ubt-os.git",
        binding_state,
    )
    with pytest.raises(RuntimeError, match="state PR number is invalid"):
        boolean_state = json.loads(json.dumps(binding_state))
        boolean_state["pullRequest"]["number"] = True
        module.validate_repository_binding(
            "SPRO100/ubt-os",
            63,
            "https://github.com/SPRO100/ubt-os.git",
            boolean_state,
        )
    with pytest.raises(RuntimeError, match="outside trust domain"):
        module.validate_repository_binding(
            "attacker/ubt-os",
            63,
            "https://github.com/SPRO100/ubt-os.git",
            binding_state,
        )

    base_state = {"baseSha": "1" * 40}

    def honest_base_run(*args: str) -> str:
        if args[:2] == ("git", "merge-base"):
            return base_state["baseSha"]
        return "commit"

    monkeypatch.setattr(module, "_run", honest_base_run)
    monkeypatch.setattr(module, "_is_ancestor", lambda ancestor, descendant: True)
    module.validate_base_binding(pr, base_state, requested)

    def malicious_base_run(*args: str) -> str:
        if args[:2] == ("git", "merge-base"):
            return "9" * 40
        return "commit"

    monkeypatch.setattr(module, "_run", malicious_base_run)
    with pytest.raises(RuntimeError, match="not the feature/integration fork point"):
        module.validate_base_binding(pr, base_state, requested)

    ancestry_state = {
        "baseSha": "1" * 40,
        "implementationSha": "2" * 40,
        "lastVerifiedSha": "3" * 40,
    }
    monkeypatch.setattr(module, "_run", lambda *args: "commit")
    monkeypatch.setattr(
        module, "_is_ancestor", lambda ancestor, descendant: ancestor != "2" * 40
    )
    with pytest.raises(RuntimeError, match="implementationSha is not an ancestor"):
        module.validate_ancestry(ancestry_state, requested)

    protection = {
        "required_status_checks": {
            "strict": True,
            "checks": [
                {"context": context, "app_id": index}
                for index, context in enumerate(
                    module.REQUIRED_CI | module.REQUIRED_AUDITS, start=1
                )
            ],
        },
        "enforce_admins": {"enabled": True},
        "required_pull_request_reviews": {
            "bypass_pull_request_allowances": {
                "users": [],
                "teams": [],
                "apps": [],
            }
        },
        "required_conversation_resolution": {"enabled": True},
        "allow_force_pushes": {"enabled": False},
        "allow_deletions": {"enabled": False},
    }
    trusted_context_apps = {
        item["context"]: item["app_id"]
        for item in protection["required_status_checks"]["checks"]
    }
    module.validate_protection_payload("main", protection, trusted_context_apps)
    with pytest.raises(RuntimeError, match="administrator enforcement"):
        module.validate_protection_payload(
            "main",
            {**protection, "enforce_admins": {"enabled": False}},
            trusted_context_apps,
        )
    wrong_app_allowlist = dict(trusted_context_apps)
    wrong_app_allowlist["test"] = True
    with pytest.raises(RuntimeError, match="allowlist is incomplete"):
        module.validate_protection_payload(
            "main", protection, wrong_app_allowlist
        )
    mismatched_app_allowlist = dict(trusted_context_apps)
    mismatched_app_allowlist["test"] = 999999
    with pytest.raises(RuntimeError, match="not bound to trusted"):
        module.validate_protection_payload(
            "main", protection, mismatched_app_allowlist
        )

    procedural_state = {
        "repositoryPlatformControl": {
            "mode": "procedural_fail_closed",
            "ownerAuthorized": True,
            "repository": "SPRO100/ubt-os",
            "exactHeadGateRequired": True,
            "directPushesProhibited": True,
            "forcePushesProhibited": True,
            "mainMergeAuthorized": False,
        },
        "branchProtection": {
            "branches": ["main", "codex/repository-first-core"],
            "required": False,
            "verified": False,
        },
    }
    assert module.validate_platform_control_state(procedural_state) == (
        "procedural_fail_closed"
    )
    server_state = json.loads(json.dumps(procedural_state))
    server_state["repositoryPlatformControl"]["mode"] = "server_enforced"
    server_state["repositoryPlatformControl"]["trustedContextAppIds"] = (
        trusted_context_apps
    )
    server_state["branchProtection"]["required"] = True
    server_state["branchProtection"]["verified"] = True
    assert module.validate_platform_control_state(server_state) == "server_enforced"
    unsafe_server_state = json.loads(json.dumps(server_state))
    unsafe_server_state["repositoryPlatformControl"]["directPushesProhibited"] = False
    with pytest.raises(RuntimeError, match="does not prohibit direct/force pushes"):
        module.validate_platform_control_state(unsafe_server_state)
    main_merge_server_state = json.loads(json.dumps(server_state))
    main_merge_server_state["repositoryPlatformControl"]["mainMergeAuthorized"] = True
    with pytest.raises(RuntimeError, match="over-authorizes main merge"):
        module.validate_platform_control_state(main_merge_server_state)
    lying_procedural_state = json.loads(json.dumps(procedural_state))
    lying_procedural_state["branchProtection"]["verified"] = True
    with pytest.raises(RuntimeError, match="must not claim"):
        module.validate_platform_control_state(lying_procedural_state)
    object_branches = json.loads(json.dumps(procedural_state))
    object_branches["branchProtection"]["branches"] = {
        "main": False,
        "codex/repository-first-core": False,
    }
    with pytest.raises(RuntimeError, match="must be a JSON array"):
        module.validate_platform_control_state(object_branches)
    duplicate_branches = json.loads(json.dumps(procedural_state))
    duplicate_branches["branchProtection"]["branches"].append("main")
    with pytest.raises(RuntimeError, match="duplicates or has wrong cardinality"):
        module.validate_platform_control_state(duplicate_branches)
    unsafe_procedural_state = json.loads(json.dumps(procedural_state))
    unsafe_procedural_state["repositoryPlatformControl"]["mainMergeAuthorized"] = True
    with pytest.raises(RuntimeError, match="over-authorizes main merge"):
        module.validate_platform_control_state(unsafe_procedural_state)
    with pytest.raises(RuntimeError, match="conversation resolution"):
        module.validate_protection_payload(
            "main",
            {**protection, "required_conversation_resolution": {"enabled": False}},
            trusted_context_apps,
        )
    with pytest.raises(RuntimeError, match="bypass allowances"):
        module.validate_protection_payload(
            "main",
            {
                **protection,
                "required_pull_request_reviews": {
                    "bypass_pull_request_allowances": {
                        "users": [{"login": "bypass"}],
                        "teams": [],
                        "apps": [],
                    }
                },
            },
            trusted_context_apps,
        )

    monkeypatch.setattr(module, "_run", real_run)
    registry = json.loads(
        (
            GOVERNANCE / "autonomous-milestone-evidence-registry.json"
        ).read_text(encoding="utf-8")
    )
    r01_policies = {
        criterion["id"]: criterion["evidencePolicy"]
        for criterion in registry["milestones"]["R0.1"]["criteria"]
    }
    expected_criteria = set(r01_policies)
    r01_artifacts = {
        1: "../../../governance/spec-baseline-readme.md",
        2: "../../../governance/spec-traceability-matrix.md",
        3: "../../../governance/repository-first-roadmap.md",
        4: "../../../governance/deferred-infrastructure-register.md",
        5: "../../../governance/R0.1-roadmap-amendment.md",
        6: "inventory-verification.md",
            7: "https://github.com/SPRO100/ubt-os/pull/63",
        8: "https://github.com/SPRO100/ubt-os/pull/63",
        9: "../../../governance/R0.1-autonomous-platform-control-amendment.md",
        10: "https://github.com/SPRO100/ubt-os/pull/63",
    }
    manifest = {
        "commit_sha": requested,
        "owner_accepted": False,
        "evidence_boundary": {
            "level": "E1",
            "production_readiness": "no_go",
            "runtime_evidence_claimed": False,
        },
        "criteria": [
            {
                "id": f"R01-AC-{number:02d}",
                "status": "blocked" if number in {7, 8, 10} else "pass",
                "disposition": (
                    "pending_external_exact_head_attestation"
                    if number in {7, 8, 10}
                    else None
                ),
                "required_level": "E1",
                "evidence_type": "external" if number in {7, 8, 10} else "automated",
                "artifact": r01_artifacts[number],
                "notes": f"Criterion {number} evidence.",
            }
            for number in range(1, 11)
        ],
        "blocked_items": list(module.R01_ALLOWED_BLOCKED_ITEMS),
    }
    manifest["phase"] = "R0.1"
    module.validate_manifest(manifest, requested, r01_policies, "R0.1")
    all_blocked_manifest = json.loads(json.dumps(manifest))
    for criterion in all_blocked_manifest["criteria"]:
        criterion["status"] = "blocked"
        criterion["disposition"] = "pending_external_exact_head_attestation"
    with pytest.raises(RuntimeError, match="R01-AC-01: unresolved"):
        module.validate_manifest(
            all_blocked_manifest, requested, r01_policies, "R0.1"
        )
    arbitrary_blocker = json.loads(json.dumps(manifest))
    arbitrary_blocker["blocked_items"].append("Unresolved security blocker.")
    with pytest.raises(RuntimeError, match="blockers differ"):
        module.validate_manifest(
            arbitrary_blocker, requested, r01_policies, "R0.1"
        )
    missing_metadata = json.loads(json.dumps(manifest))
    missing_metadata["criteria"][0]["required_level"] = "E2"
    with pytest.raises(RuntimeError, match="required evidence level mismatch"):
        module.validate_manifest(
            missing_metadata, requested, r01_policies, "R0.1"
        )
    missing_artifact = json.loads(json.dumps(manifest))
    missing_artifact["criteria"][0]["artifact"] = "missing/evidence.txt"
    with pytest.raises(RuntimeError, match="evidence artifact is missing"):
        module.validate_manifest(
            missing_artifact, requested, r01_policies, "R0.1"
        )
    failed_manifest = json.loads(json.dumps(manifest))
    failed_manifest["criteria"][0]["status"] = "fail"
    with pytest.raises(RuntimeError, match="unresolved or invalid criterion status"):
        module.validate_manifest(failed_manifest, requested, r01_policies, "R0.1")
    empty_manifest = {**manifest, "criteria": []}
    with pytest.raises(RuntimeError, match="criteria are missing"):
        module.validate_manifest(empty_manifest, requested, r01_policies, "R0.1")
    duplicated_manifest = json.loads(json.dumps(manifest))
    duplicated_manifest["criteria"].append(duplicated_manifest["criteria"][0])
    with pytest.raises(RuntimeError, match="criterion IDs are duplicated"):
        module.validate_manifest(
            duplicated_manifest, requested, r01_policies, "R0.1"
        )
    unknown_manifest = json.loads(json.dumps(manifest))
    unknown_manifest["criteria"][0]["status"] = "unknown"
    with pytest.raises(RuntimeError, match="unresolved or invalid criterion status"):
        module.validate_manifest(unknown_manifest, requested, r01_policies, "R0.1")
    missing_manifest = json.loads(json.dumps(manifest))
    missing_manifest["criteria"].pop()
    with pytest.raises(RuntimeError, match="criterion set is incomplete"):
        module.validate_manifest(missing_manifest, requested, r01_policies, "R0.1")
    wrong_phase_manifest = json.loads(json.dumps(manifest))
    wrong_phase_manifest["phase"] = "R1"
    with pytest.raises(RuntimeError, match="manifest phase mismatch"):
        module.validate_manifest(
            wrong_phase_manifest, requested, r01_policies, "R0.1"
        )

    r1_artifacts = {
        f"R1-AC-{number:02d}": f"../../../../tests/{name}"
        for number, name in enumerate(
            [
                "test_white_pilot_rollout.py",
                "test_white_pilot_migration.py",
                "test_white_pilot_api.py",
                "test_webhook_rollout.py",
                "test_webhook_replay.py",
                "test_webhook_auth.py",
                "test_warmup_manager.py",
                "test_video_uniqualizer.py",
            ],
            start=1,
        )
    }
    r1_policies = {
        criterion_id: {
            "allowedTypes": ["automated"],
            "artifactPatterns": [
                r1_artifacts[criterion_id].removeprefix("../../../../")
            ],
        }
        for criterion_id in r1_artifacts
    }
    r1_manifest = json.loads(json.dumps(manifest))
    r1_manifest["phase"] = "R1"
    r1_manifest["blocked_items"] = []
    r1_manifest["criteria"] = [
        {
            "id": criterion_id,
            "required_level": "E1",
            "status": "pass",
            "evidence_type": "automated",
            "artifact": r1_artifacts[criterion_id],
            "notes": "Repository criterion passed.",
        }
        for criterion_id in sorted(r1_policies)
    ]
    module.validate_manifest(r1_manifest, requested, r1_policies, "R1")
    generic_artifact = json.loads(json.dumps(r1_manifest))
    generic_artifact["criteria"][0]["artifact"] = (
        "../../../governance/spec-baseline-readme.md"
    )
    with pytest.raises(RuntimeError, match="locked criterion policy"):
        module.validate_manifest(
            generic_artifact, requested, r1_policies, "R1"
        )
    local_only_artifact = json.loads(json.dumps(r1_manifest))
    local_only_artifact["criteria"][0]["artifact"] = (
        "../../../../.pytest_cache/README.md"
    )
    local_only_policies = json.loads(json.dumps(r1_policies))
    local_only_policies["R1-AC-01"]["artifactPatterns"] = [
        ".pytest_cache/README.md"
    ]
    with pytest.raises(
        RuntimeError,
        match="evidence artifact is missing|not a regular Git blob",
    ):
        module.validate_manifest(
            local_only_artifact, requested, local_only_policies, "R1"
        )
    git_directory_artifact = json.loads(json.dumps(r1_manifest))
    git_directory_artifact["criteria"][0]["artifact"] = "../../../../.git"
    git_directory_policies = json.loads(json.dumps(r1_policies))
    git_directory_policies["R1-AC-01"]["artifactPatterns"] = [".git"]
    with pytest.raises(
        RuntimeError,
        match="evidence artifact is missing|not a regular Git blob",
    ):
        module.validate_manifest(
            git_directory_artifact, requested, git_directory_policies, "R1"
        )
    blocked_r1 = json.loads(json.dumps(r1_manifest))
    blocked_r1["criteria"][0]["status"] = "blocked"
    blocked_r1["criteria"][0]["disposition"] = (
        "pending_external_exact_head_attestation"
    )
    with pytest.raises(RuntimeError, match="unresolved or invalid criterion status"):
        module.validate_manifest(blocked_r1, requested, r1_policies, "R1")
    blocked_r1["criteria"][0]["status"] = "pass"
    blocked_r1["criteria"][0].pop("disposition")
    blocked_r1["blocked_items"] = ["Unresolved migration blocker."]
    with pytest.raises(RuntimeError, match="contains unresolved blockers"):
        module.validate_manifest(blocked_r1, requested, r1_policies, "R1")
    current_state = json.loads(
        (GOVERNANCE / "autonomous-execution-state.json").read_text(encoding="utf-8")
    )
    module.validate_milestone_identity(current_state)
    object_contexts = json.loads(json.dumps(current_state))
    # R6 may be intentionally blocked before terminal attestation; normalize
    # this mutation fixture to the validator's terminal boundary so the test
    # reaches the malformed-context assertion it is exercising.
    object_contexts["ralphPhase"] = "awaiting_external_attestations"
    object_contexts["openFindings"] = []
    object_contexts["blockers"] = []
    object_contexts["independentAuditStatus"] = {
        "specification": "pending_external",
        "architectureSecurity": "pending_external",
        "testingEvidence": "pending_external",
        "auditedSha": None,
    }
    object_contexts["terminalAttestation"]["requiredContexts"] = {
        context: False for context in module.REQUIRED_AUDITS
    }
    with pytest.raises(RuntimeError, match="must be a JSON array"):
        module.validate_repository_evidence(ROOT, object_contexts)
    duplicate_contexts = json.loads(json.dumps(current_state))
    duplicate_contexts["ralphPhase"] = "awaiting_external_attestations"
    duplicate_contexts["openFindings"] = []
    duplicate_contexts["blockers"] = []
    duplicate_contexts["independentAuditStatus"] = {
        "specification": "pending_external",
        "architectureSecurity": "pending_external",
        "testingEvidence": "pending_external",
        "auditedSha": None,
    }
    duplicate_contexts["terminalAttestation"]["requiredContexts"].append(
        next(iter(module.REQUIRED_AUDITS))
    )
    with pytest.raises(RuntimeError, match="duplicates or has wrong cardinality"):
        module.validate_repository_evidence(ROOT, duplicate_contexts)
    replayed_r01 = json.loads(json.dumps(current_state))
    replayed_r01["branch"] = "codex/r01-masquerading-as-r00"
    replayed_r01["pullRequest"]["number"] = 999
    replayed_r01["pullRequest"]["head"] = replayed_r01["branch"]
    if current_state["currentMilestone"] == "R0.1":
        with pytest.raises(RuntimeError, match="bootstrap identity"):
            module.validate_milestone_identity(replayed_r01)
    else:
        # R1 identity is bound by the exact PR/base/head and ancestry checks,
        # while the historical R0.1 bootstrap replay rule is not reused.
        module.validate_milestone_identity(replayed_r01)
    report_path, manifest_path, locked_ids = module.validate_milestone_descriptor(
        current_state, registry
    )
    expected_phase = current_state["currentMilestone"]
    assert report_path == f"docs/completion/{expected_phase}-completion-report.md"
    assert manifest_path == f"docs/completion/evidence/{expected_phase}/manifest.json"
    expected_criteria = {
        item["id"] for item in registry["milestones"][expected_phase]["criteria"]
    }
    assert set(locked_ids) == expected_criteria

    r1_entry_ids = [
        item["id"] for item in registry["milestones"]["R1"]["criteria"]
    ]
    r1_state = {
        "currentMilestone": "R1",
        "milestoneEvidence": {
            "registryPath": module.MILESTONE_REGISTRY_PATH,
            "registrySource": "integration_base",
            "completionReport": "docs/completion/R1-completion-report.md",
            "manifest": "docs/completion/evidence/R1/manifest.json",
            "criterionIds": r1_entry_ids,
        },
    }
    module.validate_milestone_descriptor(r1_state, registry)
    truncated_r1 = json.loads(json.dumps(r1_state))
    truncated_r1["milestoneEvidence"]["criterionIds"] = ["R1-AC-01"]
    with pytest.raises(RuntimeError, match="authoritative registry"):
        module.validate_milestone_descriptor(truncated_r1, registry)
    replayed_r1 = json.loads(json.dumps(r1_state))
    replayed_r1["milestoneEvidence"]["criterionIds"] = ["R01-AC-01"]
    with pytest.raises(RuntimeError, match="authoritative registry"):
        module.validate_milestone_descriptor(replayed_r1, registry)

    committed_state = json.loads(json.dumps(current_state))
    committed_state["implementationSha"] = current_state["implementationSha"]
    committed_state["lastVerifiedSha"] = current_state["lastVerifiedSha"]
    if current_state["ralphPhase"] == "awaiting_external_attestations":
        old_r01_pending = module.R01_TERMINAL_PENDING["R01-AC-07"]
        module.R01_TERMINAL_PENDING["R01-AC-07"] = "pending_exact_head_reaudit"
        try:
            module.validate_repository_evidence(ROOT, committed_state, "HEAD")
        finally:
            module.R01_TERMINAL_PENDING["R01-AC-07"] = old_r01_pending


def test_agents_points_to_the_protocol() -> None:
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "docs/governance/autonomous-ralph-loop-protocol.md" in agents
    assert "docs/governance/autonomous-execution-state.json" in agents
    assert "owner-approved repository platform-control" in agents


def test_protocol_activation_gate_has_ten_consistent_conditions() -> None:
    protocol = (GOVERNANCE / "autonomous-ralph-loop-protocol.md").read_text(
        encoding="utf-8"
    )
    activation = protocol.split("## 1. Activation gate", 1)[1].split(
        "## 2. Authorized scope", 1
    )[0]
    numbered = [
        int(match.group(1))
        for match in re.finditer(r"(?m)^(\d+)\. ", activation)
    ]
    assert numbered == list(range(1, 11))
    assert "Until all ten conditions pass" in activation
    assert "Until all nine conditions pass" not in activation
    assert "owner-approved repository platform-control mode" in activation


def test_platform_control_amendment_preserves_runtime_boundaries() -> None:
    amendment = (
        GOVERNANCE / "R0.1-autonomous-platform-control-amendment.md"
    ).read_text(encoding="utf-8")
    assert "OWNER AUTHORIZED" in amendment
    assert "`procedural_fail_closed`" in amendment
    assert "transport identity is not the auditor identity" in amendment.lower()
    assert "does not:" in amendment
    assert "RG-01 through RG-22" in amendment
    assert "DIR-001 through DIR-031" in amendment
    assert "production readiness from `NO-GO`" in amendment


def test_platform_control_authorization_is_ancestry_and_baseline_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_platform_binding", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    state = json.loads(
        (GOVERNANCE / "autonomous-execution-state.json").read_text(encoding="utf-8")
    )
    current_head = module._run("git", "rev-parse", "HEAD")
    module.validate_platform_control_binding(state, current_head)

    changed_publishers = json.loads(json.dumps(state))
    changed_publishers["terminalAttestation"]["trustedTransportPublishers"] = {
        context: "attacker" for context in module.REQUIRED_AUDITS
    }
    with pytest.raises(RuntimeError, match="terminal trust policy"):
        module.validate_platform_control_binding(changed_publishers, current_head)

    changed_authorization = json.loads(json.dumps(state))
    changed_authorization["repositoryPlatformControl"]["authorizationSha"] = (
        current_head
    )
    with pytest.raises(RuntimeError, match="not owner-pinned"):
        module.validate_platform_control_binding(changed_authorization, current_head)

    future = json.loads(json.dumps(state))
    future["currentMilestone"] = "R1"
    baseline = json.loads(json.dumps(state))
    original_run = module._run

    def bound_run(*args: str) -> str:
        if args[:3] == ("git", "show", f"{future['baseSha']}:{module.EXECUTION_STATE_PATH}"):
            return json.dumps(baseline)
        return original_run(*args)

    monkeypatch.setattr(module, "_run", bound_run)
    module.validate_platform_control_binding(future, current_head)

    mutated = json.loads(json.dumps(future))
    mutated["repositoryPlatformControl"]["exactHeadGateRequired"] = False
    with pytest.raises(RuntimeError, match="outside integration baseline"):
        module.validate_platform_control_binding(mutated, current_head)


def test_ci_fetches_history_required_by_authorization_ancestry() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    test_job = workflow.split("  test:", 1)[1].split("  security:", 1)[0]
    assert "uses: actions/checkout@v4" in test_job
    assert "fetch-depth: 0" in test_job
    assert "Validate exact integration diff whitespace" in test_job
    assert 'git diff --check "${integration_base}"..HEAD' in test_job
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert (
        "UBT-OS-Codex-Spec-v3.0-2026-07-25.md "
        "whitespace=-trailing-space,-blank-at-eof"
    ) in attributes
    base = "4807f3ef304fdf9d66534fa9d55426042465eef6"
    result = subprocess.run(
        ["git", "diff", "--check", f"{base}..HEAD"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_future_gate_and_ci_are_bound_to_integration_blobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_trusted_blobs", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    state = {
        "currentMilestone": "R1",
        "baseSha": "b" * 40,
    }
    requested = "c" * 40

    monkeypatch.setattr(module, "_run", lambda *args: "trusted-blob")
    module.validate_trusted_control_blobs(state, requested)

    def changed_blob(*args: str) -> str:
        revision = args[2]
        if revision == f"{requested}:{module.EXPECTED_CI_PATH}":
            return "feature-blob"
        return "trusted-blob"

    monkeypatch.setattr(module, "_run", changed_blob)
    with pytest.raises(RuntimeError, match="changed trusted control blob"):
        module.validate_trusted_control_blobs(state, requested)

    protocol = (
        GOVERNANCE / "autonomous-ralph-loop-protocol.md"
    ).read_text(encoding="utf-8")
    assert "git show <baseSha>:scripts/verify_autonomous_gate.py" in protocol
    assert "feature-tree copy is prohibited" in protocol


@pytest.mark.parametrize(
    ("label", "raw"),
    [
        (
            "execution state",
            '{"productionReadiness":"GO","productionReadiness":"NO-GO"}',
        ),
        (
            "evidence manifest",
            '{"owner_accepted":true,"owner_accepted":false}',
        ),
        (
            "milestone registry",
            '{"criterion":{"status":"fail","status":"pass"}}',
        ),
        (
            "integration baseline",
            '{"repositoryPlatformControl":{"mode":"server_enforced",'
            '"mode":"procedural_fail_closed"}}',
        ),
        (
            "GitHub API",
            '{"state":"failure","state":"success"}',
        ),
    ],
)
def test_all_trusted_json_rejects_duplicate_keys(label: str, raw: str) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_strict_json", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    with pytest.raises(RuntimeError, match="invalid or contradictory JSON"):
        module._strict_json_loads(raw, label)


@pytest.mark.parametrize(
    ("label", "raw"),
    [
        ("execution state", '{"iteration":NaN}'),
        ("evidence manifest", '{"owner_accepted":Infinity}'),
        ("milestone registry", '{"criterion":{"status":-Infinity}}'),
        (
            "integration baseline",
            '{"repositoryPlatformControl":{"mode":NaN}}',
        ),
        ("GitHub API", '{"state":Infinity}'),
        (
            "audit envelope",
            '{"unresolvedFindings":{"critical":-Infinity}}',
        ),
        ("overflowing JSON number", '{"ignoredMetric":1e400}'),
    ],
)
def test_all_trusted_json_rejects_non_finite_constants(
    label: str, raw: str
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_finite_json", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    with pytest.raises(RuntimeError, match="invalid or contradictory JSON"):
        module._strict_json_loads(raw, label)


def test_github_pagination_is_exhaustive_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_pagination", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    page_one = [{"id": number} for number in range(1, 101)]
    page_two = [{"id": 101}]

    def paged_json(endpoint: str):
        if "objects" in endpoint:
            items = page_one if endpoint.endswith("page=1") else page_two
            return {"total_count": 101, "items": items}
        return page_one if endpoint.endswith("page=1") else page_two

    monkeypatch.setattr(module, "_gh_json", paged_json)
    assert len(
        module._gh_paginated_object_items("objects", "items", "objects")
    ) == 101
    assert len(module._gh_paginated_array("arrays", "arrays")) == 101

    monkeypatch.setattr(
        module,
        "_gh_json",
        lambda endpoint: {"total_count": 2, "items": [{"id": 1}]},
    )
    with pytest.raises(RuntimeError, match="truncated or ambiguous"):
        module._gh_paginated_object_items("objects", "items", "objects")

    def repeated_pages(endpoint: str):
        if "objects" in endpoint:
            return {"total_count": 200, "items": page_one}
        return page_one

    monkeypatch.setattr(module, "_gh_json", repeated_pages)
    with pytest.raises(RuntimeError, match="repeated or duplicated"):
        module._gh_paginated_object_items("objects", "items", "objects")
    with pytest.raises(RuntimeError, match="repeated or duplicated"):
        module._gh_paginated_array("arrays", "arrays")

    duplicated_page = [{"id": 1}, {"id": 1}]
    monkeypatch.setattr(
        module,
        "_gh_json",
        lambda endpoint: duplicated_page,
    )
    with pytest.raises(RuntimeError, match="repeated or duplicated"):
        module._gh_paginated_array("arrays", "arrays")


def test_validate_fetches_creator_bearing_commit_status_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "scripts" / "verify_autonomous_gate.py"
    spec = importlib.util.spec_from_file_location("verify_status_endpoint", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    requested = "a" * 40
    endpoints: list[str] = []

    def fake_gh_json(endpoint: str):
        endpoints.append(endpoint)
        if endpoint.endswith(
            f"commits/{requested}/statuses?per_page=100&page=1"
        ):
            return []
        if endpoint.endswith("pulls/63"):
            return {}
        if "/git/ref/heads/" in endpoint:
            return {}
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    monkeypatch.setattr(module, "_gh_json", fake_gh_json)

    def fake_run(*args: str) -> str:
        if args[:3] == ("git", "cat-file", "-t"):
            return "commit"
        if args == ("git", "status", "--porcelain"):
            return ""
        if args == ("git", "remote", "get-url", "origin"):
            return "https://github.com/SPRO100/ubt-os.git"
        return requested

    monkeypatch.setattr(module, "_run", fake_run)
    monkeypatch.setattr(module, "validate_repository_binding", lambda *args: None)
    monkeypatch.setattr(module, "validate_execution_root", lambda *args: None)
    monkeypatch.setattr(module, "validate_canonical_specs", lambda *args: None)
    monkeypatch.setattr(
        module,
        "_git_blob_bytes",
        lambda *args: b"{}" if args[1].endswith("autonomous-execution-state.json") else b"",
    )
    monkeypatch.setattr(module, "validate_trusted_control_blobs", lambda *args: None)
    monkeypatch.setattr(module, "validate_repository_evidence", lambda *args: None)
    monkeypatch.setattr(module, "validate_identity", lambda *args: None)
    monkeypatch.setattr(module, "validate_base_binding", lambda *args: None)
    monkeypatch.setattr(module, "validate_ancestry", lambda *args: None)
    monkeypatch.setattr(module, "validate_platform_control_binding", lambda *args: None)
    monkeypatch.setattr(module, "validate_platform_control_state", lambda *args: "procedural_fail_closed")
    monkeypatch.setattr(
        module,
        "validate_audit_statuses",
        lambda statuses, *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("status endpoint reached")
        ),
    )

    state = {
        "branch": "codex/r00-spec-traceability",
        "pullRequest": {"base": "codex/repository-first-core"},
        "terminalAttestation": {},
        "baseSha": "b" * 40,
        "productionReadiness": "NO-GO",
    }
    monkeypatch.setattr(
        module,
        "_strict_json_loads",
        lambda raw, label: state,
    )

    args = type("Args", (), {"repo": "SPRO100/ubt-os", "pr": 63, "sha": "HEAD"})()
    with pytest.raises(RuntimeError, match="status endpoint reached"):
        module.validate(args)

    assert (
        f"repos/SPRO100/ubt-os/commits/{requested}/statuses?per_page=100&page=1"
        in endpoints
    )
    assert not any(endpoint.endswith(f"commits/{requested}/status") for endpoint in endpoints)
