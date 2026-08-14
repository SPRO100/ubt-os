"""Fresh-install ordering guards for the first repository migration."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_proxies_precedes_accounts_foreign_key() -> None:
    sql = (ROOT / "deploy" / "01_schema_sot.sql").read_text(encoding="utf-8")
    proxies = sql.index("CREATE TABLE IF NOT EXISTS proxies")
    accounts = sql.index("CREATE TABLE IF NOT EXISTS accounts")
    assert proxies < accounts
    assert "proxy_id        UUID REFERENCES proxies(id)" in sql
