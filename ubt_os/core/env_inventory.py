"""Environment/secret name inventory (C11).

`.env.template` documents every variable this deployment is meant to read
--- names and a Russian comment, never a value, matching C11's own wording
("environment/secret name inventory without values"). What nothing checked
before this module is whether the template and the code actually agree: a
variable the code reads but the template never declares is undocumented by
definition, and a variable the template declares but nothing reads is dead
weight nobody would notice removing.

This mirrors `ubt_os/core/parity_matrix.py`'s own discipline exactly --
`undeclared_routes()` there is `undeclared_env_vars()` here, and for the
same reason: parsed from the real source with `ast` rather than copied by
hand, so the two cannot drift silently.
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
                    (_string_constant(kw.value) for kw in node.keywords if kw.arg == "name" and _string_constant(kw.value)),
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
