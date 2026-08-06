"""Repository secret scan.

Runs in CI beside bandit and pip-audit, which check code safety and dependency
advisories but never look for a credential that was committed by accident.

The scan is repository-native on purpose: a third-party scanning action would
add supply-chain surface to the one job whose whole point is trust, and its
rules would be harder to audit than the ones in `secret_patterns`.

It walks everything Git would consider part of the working tree — tracked
files plus untracked ones that are not ignored — so build output, caches and
virtualenvs stay out of scope by construction rather than by an exclusion list
that drifts.

Untracked files are included deliberately. A credential in a file that has not
been staged yet is the case worth catching early, and scanning only the index
would report it for the first time in CI, after the commit already exists.
"""
from __future__ import annotations

import subprocess  # nosec B404 - fixed argv, no shell, reads the local index
import sys
from pathlib import Path

from ubt_os.secret_patterns import Finding, scan_text

ROOT = Path(__file__).resolve().parents[2]

#: Binary and generated content: scanning it produces noise, not signal.
SKIP_SUFFIXES = frozenset(
    {
        ".ico", ".jpeg", ".jpg", ".gif", ".pdf", ".png", ".svg", ".webp",
        ".woff", ".woff2", ".ttf", ".eot", ".zip", ".gz", ".mp4", ".webm",
    }
)

#: Built artifacts that mirror sources already scanned in place.
SKIP_PREFIXES = ("dashboard-static/", "dashboard/dist/", "dashboard/dist-bff/", "node_modules/")

MAX_FILE_BYTES = 2_000_000


def scannable_files() -> list[str]:
    """Tracked files plus untracked ones Git would not ignore."""
    result = subprocess.run(  # nosec B603 - fixed argv, shell disabled
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    return sorted({name for name in result.stdout.decode("utf-8", "replace").split("\0") if name})


def _should_scan(name: str) -> bool:
    if any(name.startswith(prefix) for prefix in SKIP_PREFIXES):
        return False
    return Path(name).suffix.lower() not in SKIP_SUFFIXES


def scan_repository(names: list[str] | None = None) -> dict[str, list[Finding]]:
    findings: dict[str, list[Finding]] = {}
    for name in names if names is not None else scannable_files():
        if not _should_scan(name):
            continue
        path = ROOT / name
        try:
            if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # unreadable or binary content is not a finding
            continue
        hits = scan_text(text)
        if hits:
            findings[name] = hits
    return findings


def main() -> int:
    findings = scan_repository()
    if not findings:
        print("Secret scan: no credentials found in the working tree.")
        return 0
    total = sum(len(items) for items in findings.values())
    print(f"Secret scan: {total} finding(s) in {len(findings)} file(s).", file=sys.stderr)
    for name, items in sorted(findings.items()):
        for item in items:
            print(f"  {name}:{item.line_number}: {item.rule}: {item.excerpt}", file=sys.stderr)
    print(
        "\nIf a finding is a deliberate fixture, mark that line with "
        "'secret-scan: allow'. Never silence a real credential — rotate it.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
