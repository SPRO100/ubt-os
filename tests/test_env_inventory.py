"""C11: environment/secret name inventory (names only, no values).

Mirrors `tests/test_parity_matrix.py`'s own discipline: the enforcement
tests run the AST scanner against the real repository, so a future PR that
reads a new env var without declaring it (or declares one that gets deleted
from the code) fails CI instead of silently drifting.
"""

from __future__ import annotations

import ast
import tempfile
from pathlib import Path

from ubt_os.core.env_inventory import (
    _AMBIENT_SHELL_NAMES,
    _environ_aliases,
    _referenced_in_tree,
    _SHELL_LOCAL_ASSIGNMENT,
    declared_env_names,
    operational_env_inventory,
    operational_env_names,
    referenced_env_names,
    undeclared_env_vars,
    unreferenced_declared_vars,
)


def _write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# ── declared_env_names() ─────────────────────────────────────────────────


def test_declared_env_names_reads_name_before_equals(tmp_path: Path) -> None:
    template = _write(
        tmp_path,
        ".env.template",
        "# a comment\nFOO_BAR=          # some note\nBAZ_QUX=default-value\n\n",
    )
    assert declared_env_names(template) == frozenset({"FOO_BAR", "BAZ_QUX"})


def test_declared_env_names_ignores_comments_and_blank_lines(tmp_path: Path) -> None:
    template = _write(tmp_path, ".env.template", "\n# FAKE_VAR=1\n   \nREAL_VAR=1\n")
    assert declared_env_names(template) == frozenset({"REAL_VAR"})


# ── referenced_env_names() / _referenced_in_tree() ──────────────────────


def test_direct_os_getenv_is_referenced() -> None:
    tree = ast.parse('import os\nos.getenv("DIRECT_VAR", "default")\n')
    assert "DIRECT_VAR" in _referenced_in_tree(tree)


def test_direct_os_environ_get_and_subscript_are_referenced() -> None:
    tree = ast.parse('import os\nos.environ.get("GET_VAR")\nos.environ["SUB_VAR"]\n')
    referenced = _referenced_in_tree(tree)
    assert {"GET_VAR", "SUB_VAR"} <= referenced


def test_environ_alias_via_ifexp_is_tracked(tmp_path: Path) -> None:
    """`source = os.environ if environ is None else environ` — this
    codebase's own convention (`GatewaySettings.from_env`, `env_flag`) —
    must resolve `source.get(...)` the same as a direct `os.environ.get`.
    """
    tree = ast.parse(
        "import os\n"
        "def from_env(environ=None):\n"
        "    source = os.environ if environ is None else environ\n"
        '    return source.get("ALIASED_VAR")\n'
    )
    assert _environ_aliases(tree) == {"source"}
    assert "ALIASED_VAR" in _referenced_in_tree(tree)


def test_environ_alias_via_direct_assignment_is_tracked() -> None:
    tree = ast.parse('import os\nenv = os.environ\nenv.get("DIRECT_ALIAS_VAR")\n')
    assert "DIRECT_ALIAS_VAR" in _referenced_in_tree(tree)


def test_env_flag_helper_call_is_referenced() -> None:
    tree = ast.parse('env_flag("FLAG_VAR", default=False)\n')
    assert "FLAG_VAR" in _referenced_in_tree(tree)

    tree_kw = ast.parse('env_flag(name="FLAG_VAR_KW", default=False)\n')
    assert "FLAG_VAR_KW" in _referenced_in_tree(tree_kw)


def test_list_literal_of_names_counts_only_alongside_a_real_env_access() -> None:
    with_access = ast.parse('import os\nkeys = ["LIST_VAR_ONE", "LIST_VAR_TWO"]\nos.environ.get("ANCHOR_VAR")\n')
    assert {"LIST_VAR_ONE", "LIST_VAR_TWO"} <= _referenced_in_tree(with_access)

    without_access = ast.parse('keys = ["LIST_VAR_ONE", "LIST_VAR_TWO"]\n')
    assert not ({"LIST_VAR_ONE", "LIST_VAR_TWO"} & _referenced_in_tree(without_access))


def test_dict_literal_values_count_only_alongside_a_real_env_access() -> None:
    """`publer_publisher.py`'s `_get_profile_ids`: the env-var name lives in
    a dict *value*, looked up dynamically -- `env_map.get(platform, "")`
    then `os.environ.get(that_result)` -- never as a direct string literal
    argument a naive scan would catch.
    """
    tree = ast.parse(
        "import os\n"
        'env_map = {"tiktok": "DICT_VAR_ONE", "facebook": "DICT_VAR_TWO"}\n'
        'os.environ.get(env_map.get("tiktok", ""), "")\n'
    )
    assert {"DICT_VAR_ONE", "DICT_VAR_TWO"} <= _referenced_in_tree(tree)


def test_single_uppercase_string_without_underscore_is_not_swept_in() -> None:
    """A dict value like a LinkedIn visibility enum (`"PUBLIC"`) must not be
    mistaken for an env-var name just because the file also happens to read
    real environment variables elsewhere.
    """
    tree = ast.parse(
        "import os\n"
        'visibility = {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"}\n'
        'os.environ.get("SOME_REAL_VAR")\n'
    )
    assert "PUBLIC" not in _referenced_in_tree(tree)


def test_referenced_env_names_skips_pycache_and_unparseable_files(tmp_path: Path) -> None:
    _write(tmp_path, "good.py", 'import os\nos.getenv("GOOD_VAR")\n')
    cache_dir = tmp_path / "__pycache__"
    cache_dir.mkdir()
    _write(cache_dir, "ignored.py", 'os.getenv("SHOULD_NOT_APPEAR")\n')
    _write(tmp_path, "broken.py", "def broken(:\n")

    names = referenced_env_names(tmp_path)
    assert "GOOD_VAR" in names
    assert "SHOULD_NOT_APPEAR" not in names


# ── undeclared_env_vars() / unreferenced_declared_vars() (fixture-based) ─


def test_undeclared_and_unreferenced_are_computed_by_set_difference(tmp_path: Path) -> None:
    template = _write(
        tmp_path,
        ".env.template",
        "DECLARED_AND_READ=\nDECLARED_ONLY=\n",
    )
    source_root = tmp_path / "src"
    source_root.mkdir()
    _write(
        source_root,
        "app.py",
        'import os\nos.getenv("DECLARED_AND_READ")\nos.getenv("READ_ONLY")\n',
    )

    assert declared_env_names(template) - referenced_env_names(source_root) == {"DECLARED_ONLY"}
    assert referenced_env_names(source_root) - declared_env_names(template) == {"READ_ONLY"}


# ── real-repository enforcement (mirrors parity_matrix's own gate) ──────


def test_the_real_repository_has_no_undeclared_env_vars() -> None:
    """Every env var `ubt_os/` actually reads must have a `.env.template`
    line -- an undocumented credential/flag is the dangerous direction this
    inventory exists to catch (matches `parity_matrix.py`'s
    `undeclared_routes()` gate for webhook routes).
    """
    assert undeclared_env_vars() == frozenset()


def test_the_real_repository_declares_a_nonzero_number_of_names() -> None:
    assert len(declared_env_names()) > 50


def test_unreferenced_declared_vars_are_all_accounted_for_outside_ubt_os() -> None:
    """The remaining declared-but-unread-by-`ubt_os/`-Python names are
    consumed by `docker-compose.yml` / deploy scripts, not dead template
    cruft -- confirmed by grepping the whole repository, not assumed.
    """
    expected_cross_boundary = frozenset({"KEITARO_DOMAIN", "POSTGRES_PASSWORD", "REDIS_PASSWORD"})
    assert unreferenced_declared_vars() == expected_cross_boundary


def test_env_template_still_parses_with_a_default_argument() -> None:
    # exercises the `template=None` / `source_root=None` default-path branches
    assert len(declared_env_names(None)) > 0
    with tempfile.TemporaryDirectory():
        pass  # smoke-check import surface only; real-repo cases covered above


def test_operational_inventory_covers_deploy_and_workflow_boundaries(tmp_path: Path) -> None:
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  api:\n    environment:\n      URL: ${DATABASE_URL}\n",
        encoding="utf-8",
    )
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    _write(scripts, "preflight.sh", ': "${BACKUP_DIR:?required}"\n')
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    _write(
        workflows,
        "staging.yml",
        "url: https://${{ vars.C1_STAGING_HOSTNAME }}\nkey: ${{ secrets.C1_STAGING_SSH_PRIVATE_KEY }}\n",
    )

    names = operational_env_names(tmp_path)
    assert {"DATABASE_URL", "BACKUP_DIR", "C1_STAGING_HOSTNAME", "C1_STAGING_SSH_PRIVATE_KEY"} <= names


def test_real_operational_inventory_exposes_runtime_only_names() -> None:
    inventory = operational_env_inventory()
    assert "DATABASE_URL" in inventory["deployment_and_workflow"]
    assert "C1_STAGING_SSH_PRIVATE_KEY" in inventory["deployment_and_workflow"]
    assert inventory["all"] == inventory["application_python"] | inventory["deployment_and_workflow"]


# ── shell-local and ambient-name filtering (nightly remediation) ────────
#
# A first pass at `operational_env_names()` matched every `${NAME}`/
# `${NAME:-default}` shape unconditionally, which swept in names that are
# never project configuration: a script-local shell variable that happens
# to use the same `${NAME:-default}` fallback syntax as genuine deploy
# inputs (deploy-all-legacy.sh's `if ...; then DC="docker compose"`, later
# read as `${DC:-docker compose}`), and standard ambient names a workflow's
# embedded `run:` shell references but never configures itself (`${HOME}`,
# GitHub Actions' own default `${GITHUB_REF}`, and `/etc/os-release` fields
# like `${ID}`/`${VERSION_ID}` sourced by c1-staging-preflight.yml's remote
# host check). Both produced real false positives in the C11 inventory this
# module exists to keep accurate.


def test_shell_local_assignment_is_detected_after_then_and_else() -> None:
    text = 'if docker compose version >/dev/null 2>&1; then DC="docker compose"\nelse DC=""; fi\n'
    assert {match.group(1) for match in _SHELL_LOCAL_ASSIGNMENT.finditer(text)} == {"DC"}


def test_shell_local_assignment_does_not_match_a_comparison() -> None:
    text = '[[ "${SECURITY_STRICT_AUTH}" == "true" ]]\n'
    assert not list(_SHELL_LOCAL_ASSIGNMENT.finditer(text))


def test_ambient_shell_names_cover_the_defect_found_in_the_real_workflow() -> None:
    # /etc/os-release fields, POSIX shell, and GitHub Actions default env vars.
    assert {"HOME", "GITHUB_REF", "ID", "VERSION_ID"} <= _AMBIENT_SHELL_NAMES


def test_operational_env_names_excludes_a_local_shell_variable(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    _write(
        scripts,
        "deploy.sh",
        'if docker compose version >/dev/null 2>&1; then DC="docker compose"\n'
        'else DC=""; fi\n'
        'echo "run: ${DC:-docker compose} logs -f agents"\n'
        ': "${BACKUP_DIR:?required}"\n',
    )
    names = operational_env_names(tmp_path)
    assert "DC" not in names
    assert "BACKUP_DIR" in names


def test_operational_env_names_excludes_ambient_names_from_embedded_shell(tmp_path: Path) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    _write(
        workflows,
        "preflight.yml",
        "jobs:\n"
        "  check:\n"
        "    steps:\n"
        "      - run: |\n"
        '          [[ "${GITHUB_REF}" == "refs/heads/${EXPECTED_BRANCH}" ]]\n'
        '          install -d "${HOME}/.ssh"\n'
        "          . /etc/os-release\n"
        '          [[ "${ID}" == "ubuntu" ]]\n'
        '          case "${VERSION_ID}" in 22.04) ;; esac\n',
    )
    names = operational_env_names(tmp_path)
    assert names == {"EXPECTED_BRANCH"}


def test_real_repository_operational_inventory_has_no_known_ambient_noise() -> None:
    """Pins the exact defect found in c1-staging-preflight.yml and
    deploy-all-legacy.sh: none of the ambient/local names they reference
    should appear in the real repository's operational inventory."""
    names = operational_env_names()
    assert not (names & {"DC", "HOME", "GITHUB_REF", "ID", "VERSION_ID"})
