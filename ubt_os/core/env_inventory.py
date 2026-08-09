"""Environment/secret name inventory (C11).

`.env.template` documents every variable this deployment is meant to read
--- names and a Russian comment, never a value, matching C11's own wording
("environment/secret name inventory without values"). What nothing checked
before this module is whether the template and the code actually agree: a
variable the code reads but the template never declares is undocumented by
definition, and a variable the template declares but nothing reads is dead
weight nobody would notice removing.

The Python application surface is parsed with `ast`. Deployment scripts,
Compose files and GitHub workflows use different syntaxes, so those are
inventoried separately instead of pretending that a Python-only scan covers
the runtime boundary.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_TEMPLATE = ROOT / ".env.template"
SOURCE_ROOT = ROOT / "ubt_os"

_TEMPLATE_KEY = re.compile(r"^([A-Z][A-Z0-9_]*)=")
#: Every real name in `.env.template` has at least one `_` (e.g. `LOG_LEVEL`,
#: `PUBLER_API_KEY`) -- requiring one excludes single-word uppercase literals
#: that are not env-var names at all (e.g. a LinkedIn API enum value like
#: `"PUBLIC"`) from the list/dict-literal candidate heuristic below.
_ENV_SHAPED = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")

# `${NAME:?message}`, `${NAME:-default}` and `${NAME:+value}` are the shell
# forms used by this repository for required/defaulted deployment inputs. We
# deliberately do not treat every `$NAME` as configuration: shell locals such
# as `$DC`, `$HOME` and `$BASH_SOURCE` are not project environment variables.
_SHELL_PARAMETER = re.compile(r"\$\{([A-Z][A-Z0-9_]+)(?::[-?+])")
_COMPOSE_PARAMETER = re.compile(r"\$\{([A-Z][A-Z0-9_]+)(?:[:?+\-][^}]*)?\}")
_GITHUB_CONTEXT = re.compile(r"\$\{\{\s*(?:secrets|vars|env)\.([A-Z][A-Z0-9_]+)")

#: `NAME=value` assigned earlier in the same script (line start, or after
#: `;`/`&&`/`then`/`else`, the shapes this repository's own scripts and
#: embedded workflow `run:` blocks actually use -- e.g.
#: `deploy-all-legacy.sh`'s `if ...; then DC="docker compose"`). A name
#: assigned locally is a shell local, not a deployment input, even when it is
#: later read with a `${NAME:-default}` fallback form that would otherwise
#: look identical to genuine required configuration.
_SHELL_LOCAL_ASSIGNMENT = re.compile(r"(?:^|[;&]|\bthen\b|\belse\b)[ \t]*([A-Z_][A-Z0-9_]*)=(?!=)", re.MULTILINE)

#: Standard shell/session variables, GitHub Actions' own documented default
#: environment variables (https://docs.github.com/actions/learn-github-actions/variables),
#: and `/etc/os-release` fields (a fixed, standardized Linux set) that a
#: deploy script or workflow may legitimately reference but that are never
#: something an operator configures for this project -- the runtime or the
#: platform supplies them unconditionally. Listed once here rather than
#: re-derived per file so a new script referencing e.g. `${HOME}` does not
#: reintroduce the same false positive.
_AMBIENT_SHELL_NAMES = frozenset(
    {
        # POSIX/login shell
        "HOME",
        "PATH",
        "USER",
        "SHELL",
        "PWD",
        "OLDPWD",
        "LANG",
        "LC_ALL",
        "TERM",
        # GitHub Actions default environment variables
        "CI",
        "GITHUB_ACTION",
        "GITHUB_ACTIONS",
        "GITHUB_ACTOR",
        "GITHUB_API_URL",
        "GITHUB_BASE_REF",
        "GITHUB_ENV",
        "GITHUB_EVENT_NAME",
        "GITHUB_EVENT_PATH",
        "GITHUB_HEAD_REF",
        "GITHUB_JOB",
        "GITHUB_OUTPUT",
        "GITHUB_PATH",
        "GITHUB_REF",
        "GITHUB_REF_NAME",
        "GITHUB_REPOSITORY",
        "GITHUB_RUN_ATTEMPT",
        "GITHUB_RUN_ID",
        "GITHUB_RUN_NUMBER",
        "GITHUB_SERVER_URL",
        "GITHUB_SHA",
        "GITHUB_WORKFLOW",
        "GITHUB_WORKSPACE",
        "RUNNER_ARCH",
        "RUNNER_OS",
        "RUNNER_TEMP",
        # /etc/os-release (used by c1-staging-preflight.yml's remote host check)
        "ID",
        "ID_LIKE",
        "NAME",
        "VERSION",
        "VERSION_ID",
        "VERSION_CODENAME",
        "PRETTY_NAME",
    }
)

_OPERATIONAL_FILES = (
    "docker-compose.yml",
    ".github/workflows",
    "scripts",
    "deploy",
)

#: os.environ / os.getenv access forms this module recognizes.
_ENV_ACCESSORS = frozenset({"getenv"})
_ENV_MAPPING_METHODS = frozenset({"get", "pop", "setdefault"})


def declared_env_names(template: Path | None = None) -> frozenset[str]:
    """Every `NAME=` line `.env.template` declares."""
    text = (template or ENV_TEMPLATE).read_text(encoding="utf-8")
    names: set[str] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _TEMPLATE_KEY.match(stripped)
        if match:
            names.add(match.group(1))
    return frozenset(names)


#: This codebase's own env-reading helper (`feature_flags.env_flag`):
#: `env_flag("NAME", default=..., environ=source)`. A call site names its
#: variable in the first positional argument (or the `name=` keyword).
_ENV_HELPER_FUNCTIONS = frozenset({"env_flag"})


def _is_os_environ(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "environ"
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    )


def _is_os_name(node: ast.expr) -> bool:
    return isinstance(node, ast.Name) and node.id == "os"


def _string_constant(node: ast.expr) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _environ_aliases(tree: ast.AST) -> set[str]:
    """Local variable names ever assigned `os.environ`, directly or through
    the `source = os.environ if environ is None else environ` pattern this
    codebase's own settings modules use throughout
    (`GatewaySettings.from_env`, `FeatureFlags.from_env`, ...).

    Scoped to the whole module rather than per-function: a few names could
    in principle be reused for something unrelated in a different function
    and get over-counted, but this is an inventory tool, not a correctness
    check -- a stray extra name costs nothing, while missing a real one
    would understate what the code actually reads.
    """

    def is_environ_like(expr: ast.expr) -> bool:
        if _is_os_environ(expr):
            return True
        if isinstance(expr, ast.IfExp):
            return is_environ_like(expr.body) or is_environ_like(expr.orelse)
        return False

    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and is_environ_like(node.value):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases.add(target.id)
        elif isinstance(node, ast.AnnAssign) and node.value is not None and is_environ_like(node.value):
            if isinstance(node.target, ast.Name):
                aliases.add(node.target.id)
    return aliases


def _referenced_in_tree(tree: ast.AST) -> set[str]:
    """Every literal env-var name a direct or aliased access form names,
    plus every uppercase-shaped string in a list or dict literal that
    appears alongside a genuine environment access in the same tree.

    The list-literal half exists for exactly one real shape in this
    codebase: `main.py`'s `_serve_env_check` builds a `keys = [...]` list of
    literal names and reads each with `os.environ.get(k)` -- an indirection
    a direct-call scan alone would miss entirely.

    The dict-literal half covers `publer_publisher.py`'s `_get_profile_ids`:
    a `{"tiktok": "PUBLER_TIKTOK_PROFILE_IDS", ...}` map whose *values* are
    the real env-var names, looked up dynamically
    (`os.environ.get(env_map.get(platform, ""), "")`) -- the literal name
    never appears as a direct `.get()` argument, only inside the dict.
    """
    names: set[str] = set()
    saw_env_access = False
    candidate_lists: list[list[str]] = []
    aliases = _environ_aliases(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            # os.getenv("NAME", ...)
            if _is_os_name(node.func.value) and node.func.attr in _ENV_ACCESSORS and node.args:
                value = _string_constant(node.args[0])
                if value:
                    names.add(value)
                saw_env_access = True
                continue
            # os.environ.get(...) / a tracked alias's .get(...) / .pop(...) / .setdefault(...)
            target = node.func.value
            is_environ_access = _is_os_environ(target) or (isinstance(target, ast.Name) and target.id in aliases)
            if is_environ_access and node.func.attr in _ENV_MAPPING_METHODS:
                saw_env_access = True
                if node.args:
                    value = _string_constant(node.args[0])
                    if value:
                        names.add(value)
                continue
        # this codebase's own env_flag("NAME", ...) helper
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ENV_HELPER_FUNCTIONS:
            saw_env_access = True
            value = None
            if node.args:
                value = _string_constant(node.args[0])
            else:
                value = next(
                    (
                        _string_constant(kw.value)
                        for kw in node.keywords
                        if kw.arg == "name" and _string_constant(kw.value)
                    ),
                    None,
                )
            if value:
                names.add(value)
            continue
        # os.environ["NAME"] / a tracked alias's ["NAME"]
        if isinstance(node, ast.Subscript):
            base = node.value
            if _is_os_environ(base) or (isinstance(base, ast.Name) and base.id in aliases):
                saw_env_access = True
                value = _string_constant(node.slice)
                if value:
                    names.add(value)
                continue
        # a list literal made entirely of env-var-shaped string constants
        if isinstance(node, ast.List) and node.elts:
            values = [_string_constant(item) for item in node.elts]
            if all(value and _ENV_SHAPED.match(value) for value in values):
                candidate_lists.append([value for value in values if value])
        # a dict literal whose values are all env-var-shaped string constants
        if isinstance(node, ast.Dict) and node.values:
            values = [_string_constant(item) for item in node.values]
            if all(value and _ENV_SHAPED.match(value) for value in values):
                candidate_lists.append([value for value in values if value])

    if saw_env_access:
        for candidate in candidate_lists:
            names.update(candidate)
    return names


def referenced_env_names(source_root: Path | None = None) -> frozenset[str]:
    """Every environment variable name the Python source actually reads."""
    names: set[str] = set()
    for path in sorted((source_root or SOURCE_ROOT).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        names.update(_referenced_in_tree(tree))
    return frozenset(names)


def _operational_files(root: Path) -> list[Path]:
    """Return deploy/workflow files whose names are part of the inventory."""
    paths: list[Path] = []
    compose = root / "docker-compose.yml"
    if compose.is_file():
        paths.append(compose)
    for relative in _OPERATIONAL_FILES[1:]:
        directory = root / relative
        if directory.is_dir():
            paths.extend(
                path
                for path in sorted(directory.rglob("*"))
                if path.is_file() and path.suffix.lower() in {".sh", ".yml", ".yaml"}
            )
    return paths


def operational_env_names(source_root: Path | None = None) -> frozenset[str]:
    """Names consumed by Compose, deployment scripts and GitHub workflows.

    These names are intentionally reported separately from
    :func:`referenced_env_names`: staging-only GitHub Environment names and
    deploy-time inputs do not belong in the application `.env.template`, but
    they must still be visible to C11 operators. Values are never parsed or
    returned.
    """
    root = source_root or ROOT
    names: set[str] = set()
    for path in _operational_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        # `${{ secrets.X }}` / `${{ vars.X }}` is unambiguous -- it can only
        # name a real GitHub Environment input, never a shell local, so it is
        # exempt from the ambient/local-assignment filtering below.
        if path.name == "docker-compose.yml" or path.suffix.lower() in {".yml", ".yaml"}:
            names.update(match.group(1) for match in _GITHUB_CONTEXT.finditer(text))
        shell_style = (
            _COMPOSE_PARAMETER.finditer(text)
            if path.name == "docker-compose.yml" or path.suffix.lower() in {".yml", ".yaml"}
            else _SHELL_PARAMETER.finditer(text)
        )
        local = {match.group(1) for match in _SHELL_LOCAL_ASSIGNMENT.finditer(text)}
        names.update(
            match.group(1)
            for match in shell_style
            if match.group(1) not in local and match.group(1) not in _AMBIENT_SHELL_NAMES
        )
    return frozenset(names)


def operational_env_inventory(source_root: Path | None = None) -> dict[str, frozenset[str]]:
    """Return the C11 name-only inventory split by source boundary."""
    root = source_root or ROOT
    application = referenced_env_names(root / "ubt_os")
    operational = operational_env_names(root)
    return {
        "application_python": application,
        "deployment_and_workflow": operational,
        "all": application | operational,
    }


def undeclared_env_vars() -> frozenset[str]:
    """Read by the code, but `.env.template` never says so -- the dangerous set."""
    return referenced_env_names() - declared_env_names()


def unreferenced_declared_vars() -> frozenset[str]:
    """Declared in `.env.template`, but nothing in `ubt_os/` reads it.

    Not dangerous the way `undeclared_env_vars` is -- an unread declared
    variable cannot silently misconfigure anything -- but it is either a
    signal the template is stale or that the reader is outside `ubt_os/`
    (the dashboard build, a deploy script, docker-compose.yml itself).
    """
    return declared_env_names() - referenced_env_names()
