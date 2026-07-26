"""Supply-chain security gates stay mandatory and reproducible."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_ci_scans_python_and_dashboard_production_dependencies():
    workflow = (
        ROOT / ".github" / "workflows" / "ci.yml"
    ).read_text(encoding="utf-8")

    assert "pip-audit==2.10.1" in workflow
    assert "pip-audit -r deploy/requirements.txt --progress-spinner off" in workflow
    assert "npm audit --omit=dev --audit-level=high" in workflow
    assert "bandit==1.8.3" in workflow


def test_dependency_scanners_and_fixed_packages_are_pinned():
    production = (
        ROOT / "deploy" / "requirements.txt"
    ).read_text(encoding="utf-8")
    development = (
        ROOT / "deploy" / "requirements-dev.txt"
    ).read_text(encoding="utf-8")

    assert "litellm==1.84.10" in production
    assert "python-dotenv==1.2.2" in production
    assert "pip-audit==2.10.1" in development


def test_dependabot_covers_python_dashboard_and_actions():
    config = yaml.safe_load(
        (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    )
    updates = config["updates"]

    assert config["version"] == 2
    assert {
        (entry["package-ecosystem"], entry["directory"])
        for entry in updates
    } == {
        ("pip", "/deploy"),
        ("npm", "/dashboard"),
        ("github-actions", "/"),
    }
    assert all(
        entry["schedule"]["interval"] == "weekly"
        and entry["open-pull-requests-limit"] <= 5
        for entry in updates
    )
