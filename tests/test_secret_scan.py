"""Committed-secret scan.

The scan is only worth having if both halves hold: it must catch a real
credential, and it must stay quiet about the hundreds of SHA-256 values this
repository legitimately records. A scanner that cries wolf is turned off, and
a scanner that is off catches nothing.

Fixtures below carry deliberate fake credentials and are marked so the scan
skips them; the marker is itself under test.
"""
from __future__ import annotations

import pytest

from ubt_os.cli.secret_scan import ROOT, _should_scan, scan_repository, scannable_files
from ubt_os.secret_patterns import ALLOW_MARKER, redact, scan_text

PRIVATE_KEY = "-----BEGIN RSA PRIVATE KEY-----"  # secret-scan: allow — detection fixture
STRIPE_KEY = "sk_live_" + "4eC39HqLyjWDarjtT1zdp7dc"  # secret-scan: allow — detection fixture
AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"  # secret-scan: allow — detection fixture
GITHUB_TOKEN = "ghp_" + "016C7e42F292c6912E7710c838347Ae178B4a"  # secret-scan: allow — detection fixture
SLACK_TOKEN = "xoxb-" + "123456789012-abcdefghijkl"  # secret-scan: allow — detection fixture
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.dozjgNryP4J3jVmNHl0w5N"  # secret-scan: allow — detection fixture
URL_CREDS = "postgres://admin:Tr0ub4dor&3@db.internal:5432/app"  # secret-scan: allow — detection fixture


# --- it catches a real credential -------------------------------------------


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        (PRIVATE_KEY, "private_key_block"),
        (f"key = '{STRIPE_KEY}'", "prefixed_provider_key"),
        (f"aws = {AWS_KEY}", "aws_access_key_id"),
        (f"gh = {GITHUB_TOKEN}", "github_token"),
        (f"slack = {SLACK_TOKEN}", "slack_token"),
        (f"auth = {JWT}", "jwt"),
        (f"dsn = {URL_CREDS}", "url_credentials"),
    ],
)
def test_high_confidence_credentials_are_found(text: str, rule: str) -> None:
    findings = scan_text(text)
    assert rule in {item.rule for item in findings}


def test_a_named_assignment_with_an_entropic_value_is_found() -> None:
    findings = scan_text('API_KEY = "Xk7$mQ2vLp9wZr4T"')  # secret-scan: allow — detection fixture
    assert "named_credential_assignment" in {item.rule for item in findings}


def test_the_line_number_is_reported() -> None:
    findings = scan_text(f"first\nsecond\n{PRIVATE_KEY}\n")
    assert findings[0].line_number == 3


# --- it stays quiet about what is not a credential --------------------------


def test_governance_checksums_are_not_flagged() -> None:
    """The repository records hundreds of these; flagging them ends the scan."""
    digest = "cf348f2956c1057c65e9353457454cd5a862e572"
    sha256 = "76e1f8a434168db244ad4c8f767f3cd216ce0a21685ca84269c442b5c16d9be3"
    assert scan_text(f"baseSha: {digest}\npackageSha256: {sha256}\n") == []


@pytest.mark.parametrize(
    "line",
    [
        "REDIS_URL=  # redis://default:<pass>@<host>:<port>",
        "DATABASE_URL: postgresql://ubt_os:${POSTGRES_PASSWORD}@postgres:5432/ubt_os",
        "url = 'https://user:{{password}}@example.com'",
    ],
)
def test_connection_string_templates_are_not_flagged(line: str) -> None:
    assert scan_text(line) == []


@pytest.mark.parametrize(
    "value",
    ["access-token-secret", "phase7-webhook-secret", "stale-token", "rollback-token", "changeme", "your_key_here"],
)
def test_label_like_test_fixtures_are_not_flagged(value: str) -> None:
    assert scan_text(f'access_token="{value}"') == []


def test_an_empty_or_placeholder_assignment_is_not_flagged() -> None:
    assert scan_text('WEBHOOK_SECRET = ""') == []
    assert scan_text("WEBHOOK_SECRET = os.environ['WEBHOOK_SECRET']") == []


@pytest.mark.parametrize(
    "value",
    ["$(mktemp)", "${WEBHOOK_SECRET}", "`cat /run/secret`", "$WEBHOOK_SECRET"],
)
def test_a_substitution_is_not_the_credential(value: str) -> None:
    """These expand at runtime; the literal in the file is not a secret."""
    assert scan_text(f'secret_file="{value}"') == []


def test_the_commonest_assignment_form_is_covered() -> None:
    """A leading-character requirement once made API_KEY= invisible."""
    for name in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "APIKEY"):
        assert scan_text(f'{name} = "Xk7$mQ2vLp9wZr4T"'), name


# --- the allow marker -------------------------------------------------------


def test_a_marked_line_is_skipped() -> None:
    assert scan_text(f"{PRIVATE_KEY}  # {ALLOW_MARKER}") == []
    assert scan_text(PRIVATE_KEY) != []


# --- a finding never reprints the credential --------------------------------


def test_the_excerpt_redacts_the_value_it_reports() -> None:
    findings = scan_text(f"stripe = '{STRIPE_KEY}'")
    assert findings
    for item in findings:
        assert "4eC39HqLyjWDarjtT1zdp7dc" not in item.excerpt


def test_redaction_and_scanning_use_different_strengths() -> None:
    """Redaction may over-reach; the scan may not."""
    digest = "0123456789abcdef0123456789abcdef"
    assert digest not in redact(f"value {digest}")
    assert scan_text(f"value {digest}") == []


# --- file selection ---------------------------------------------------------


@pytest.mark.parametrize("name", ["logo.png", "font.woff2", "dashboard-static/assets/index.js", "node_modules/x/y.js"])
def test_binary_and_built_artifacts_are_skipped(name: str) -> None:
    assert _should_scan(name) is False


@pytest.mark.parametrize("name", ["ubt_os/main.py", ".env.template", "docker-compose.yml", "dashboard/src/App.jsx"])
def test_source_and_configuration_are_scanned(name: str) -> None:
    assert _should_scan(name) is True


# --- the repository itself --------------------------------------------------


def test_the_working_tree_contains_no_credentials() -> None:
    findings = scan_repository()
    assert findings == {}, f"credentials found: {sorted(findings)}"


def test_an_unstaged_file_is_scanned_before_it_is_ever_committed() -> None:
    """Scanning only the index once let a fixture reach CI.

    The file was new, so `git ls-files` did not list it and the local run
    reported clean; the first report came from CI, after the commit existed.
    """
    scratch = ROOT / "unstaged_secret_probe.tmp.py"
    scratch.write_text('API_KEY = "Xk7$mQ2vLp9wZr4T"\n', encoding="utf-8")  # secret-scan: allow — detection fixture
    try:
        assert scratch.name in scannable_files()
        findings = scan_repository()
        assert scratch.name in findings
        assert findings[scratch.name][0].rule == "named_credential_assignment"
    finally:
        scratch.unlink()


def test_ignored_paths_stay_out_of_the_listing() -> None:
    listed = scannable_files()
    assert not any(name.startswith(("node_modules/", "dashboard/dist/")) for name in listed)
