from pathlib import Path


DEPLOY = Path(__file__).parents[1] / "deploy"


def test_canonical_migrations_do_not_transfer_ownership_to_service_role() -> None:
    migrations = sorted(DEPLOY.glob("[0-9][0-9]_*.sql"))
    migrations = [path for path in migrations if not path.name.endswith(".rollback.sql")]
    offenders = [
        path.name
        for path in migrations
        if "OWNER TO service_role" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
