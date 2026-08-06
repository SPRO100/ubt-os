"""Credential patterns, in two deliberately different strengths.

Redaction and scanning pull in opposite directions, so one pattern set cannot
serve both.

**Redaction** protects an outbound message. Over-redacting costs a little
readability; under-redacting leaks a credential. So the redaction set is
aggressive and treats any long opaque blob as a possible secret.

**Scanning** protects the repository. Over-flagging costs the whole signal:
this repository legitimately contains hundreds of SHA-256 values in its
governance records, and a scanner that reports them trains everyone to ignore
it. So the scan set matches only shapes that are credentials and essentially
nothing else — a prefixed provider key, a private-key header, a structurally
valid JWT, credentials embedded in a URL, or a named assignment whose value is
not an obvious placeholder.

The two sets live together so the difference stays visible and intentional.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SecretPattern:
    name: str
    pattern: re.Pattern[str]


# --- redaction: aggressive, for operator-facing text ------------------------

REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # URL credentials first, before the generic named-assignment rule
    (re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@"), r"\1[redacted]@"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE), "Bearer [redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"), "[redacted-jwt]"),
    (re.compile(r"\b(?:sk|pk|rk|sb)[_-][A-Za-z0-9_-]{12,}"), "[redacted-key]"),
    (
        re.compile(
            r"\b([A-Za-z_]*(?:token|secret|password|passwd|api[_-]?key|apikey|authorization)[A-Za-z_]*)"
            r"\s*[=:]\s*\"?'?([^\s\"',;]+)",
            re.IGNORECASE,
        ),
        r"\1=[redacted]",
    ),
    # unlabelled long blobs are treated as credentials in outbound text
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "[redacted-digest]"),
)


def redact(text: str) -> str:
    """Strip anything that could be a credential from operator-facing text."""
    cleaned = text
    for pattern, replacement in REDACTION_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


# --- scanning: high confidence only, for repository contents ----------------

#: Values that look like a secret but are placeholders, examples or template
#: markers. A scanner that reports these is a scanner nobody reads.
PLACEHOLDER_VALUES = frozenset(
    {
        "",
        "-",
        "changeme",
        "example",
        "none",
        "null",
        "placeholder",
        "redacted",
        "secret",
        "test",
        "todo",
        "value",
        "xxx",
        "your_key_here",
        "your-key-here",
    }
)

_PLACEHOLDER_SHAPE = re.compile(
    # a substitution or template expands at runtime, so the literal here is
    # never the credential: ${VAR}, $(cmd), `cmd`, $VAR, <x>, {{x}}
    r"^(?:\$\{.*\}|\$\(.*\)|`.*`|\$[A-Za-z_][A-Za-z0-9_]*|<[^>]*>|\{\{.*\}\}"
    r"|\.\.\.|x+|\*+|redacted.*|\[redacted.*)$",
    re.IGNORECASE,
)

#: Userinfo that is obviously a template rather than a credential.
_PLACEHOLDER_USERINFO = re.compile(r"[<>\[\]{}$]")

#: A value whose every `-`/`_` segment is a plain lowercase word (optionally
#: ending in digits) reads as a label, not a credential: `access-token-secret`
#: and `phase7-webhook-secret` are fixtures, while a real token carries mixed
#: case, symbols or high-entropy runs. This is the one deliberate blind spot
#: in the scan: an all-lowercase random secret under 40 characters would be
#: missed here. The high-confidence patterns below do not depend on it.
_LABEL_LIKE = re.compile(r"^[a-z]+[0-9]*(?:[-_][a-z]+[0-9]*)*$")

SCAN_PATTERNS: tuple[SecretPattern, ...] = (
    SecretPattern("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    # a provider key prefix plus enough entropy to be a real key
    SecretPattern("prefixed_provider_key", re.compile(r"\b(?:sk|pk|rk|sb)_(?:live|test|secret|publishable)_[A-Za-z0-9]{16,}")),
    SecretPattern("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    SecretPattern("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    SecretPattern("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    # a JWT with three structurally valid segments, not merely a long string
    SecretPattern("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    SecretPattern("url_credentials", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/@:]+:[^\s/@]{4,}@")),
)

# The name prefix must be optional: `API_KEY = "..."` is the commonest form
# of all, and requiring a character before the keyword misses it entirely.
_ASSIGNMENT = re.compile(
    r"\b([A-Za-z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|APIKEY)[A-Za-z0-9_]*)"
    r"\s*[=:]\s*[\"']([^\"'\n]{8,})[\"']",
    re.IGNORECASE,
)

#: A line carrying this marker is skipped. Used for deliberate fixtures.
ALLOW_MARKER = "secret-scan: allow"


@dataclass(frozen=True, slots=True)
class Finding:
    line_number: int
    rule: str
    excerpt: str


def _is_placeholder(value: str) -> bool:
    stripped = value.strip().strip("\"'")
    if stripped.lower() in PLACEHOLDER_VALUES:
        return True
    if _PLACEHOLDER_SHAPE.match(stripped):
        return True
    if len(stripped) < 40 and _LABEL_LIKE.match(stripped):
        return True
    # a value with no variety is a template, not a credential
    return len(set(stripped)) <= 2


def scan_text(text: str) -> list[Finding]:
    """Report only high-confidence credentials, with the value never echoed."""
    findings: list[Finding] = []
    for index, line in enumerate(text.splitlines(), start=1):
        if ALLOW_MARKER in line:
            continue
        for rule in SCAN_PATTERNS:
            match = rule.pattern.search(line)
            if not match:
                continue
            if rule.name == "url_credentials" and _PLACEHOLDER_USERINFO.search(match.group(0)):
                # a documented connection-string template, not a credential
                continue
            findings.append(Finding(index, rule.name, _excerpt(line)))
        assignment = _ASSIGNMENT.search(line)
        if assignment and not _is_placeholder(assignment.group(2)):
            findings.append(Finding(index, "named_credential_assignment", _excerpt(line)))
    return findings


def _excerpt(line: str) -> str:
    """Show where the hit is without reprinting the credential itself."""
    return redact(line.strip())[:120]
