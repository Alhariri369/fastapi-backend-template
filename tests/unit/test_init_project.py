"""Unit tests for the template initialization CLI script."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
INIT_SCRIPT = REPO_ROOT / "scripts" / "init_project.py"


def _copy_minimal_template(target: Path) -> dict[Path, str]:
    """Create a minimal copy of template files inside ``target``."""
    files = {
        target / "pyproject.toml": (
            "[project]\n"
            'name = "fastapi-backend-template"\n'
            'description = "Production-ready pure-backend FastAPI template '
            'for small and medium projects."\n'
            'authors = [{ name = "Your Name", email = "you@example.com" }]\n'
        ),
        target / "README.md": (
            "# FastAPI Backend Template\n\n"
            "Production-ready pure-backend FastAPI template for small and medium projects.\n"
            "Clone `fastapi-backend-template` to begin.\n"
        ),
        target / "src" / "app" / "core" / "config.py": (
            'APP_NAME: str = "FastAPI Backend Template"\n'
            "APP_DESCRIPTION: str = (\n"
            '    "Production-ready pure-backend FastAPI template for small and medium projects."\n'
            ")\n"
            'SMTP_FROM_NAME: str = "FastAPI Backend"\n'
        ),
        target / "docker-compose.yml": (
            "POSTGRES_DB: ${POSTGRES_DB:-app}\nSMTP_FROM_NAME: ${SMTP_FROM_NAME:-FastAPI Backend}\n"
        ),
        target / ".env.example": (
            "APP_NAME=FastAPI Backend Template\n"
            "APP_DESCRIPTION=Default description\n"
            "DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/fastapi_db\n"
            "SECRET_KEY=dev-only-change-me-in-production-at-least-32-characters-long\n"
            "SMTP_FROM_NAME=FastAPI Backend\n"
        ),
    }
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return files


def _run_init_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(INIT_SCRIPT), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def _extract_secret_key(env_text: str) -> str:
    match = re.search(r"^SECRET_KEY=(.+)$", env_text, flags=re.MULTILINE)
    assert match is not None
    return match.group(1)


def test_init_project_dry_run_makes_no_changes(tmp_path: Path) -> None:
    """Running with --non-interactive --dry-run leaves all files untouched."""
    originals = _copy_minimal_template(tmp_path)

    result = _run_init_script(
        "--project-dir",
        str(tmp_path),
        "--non-interactive",
        "--dry-run",
        "--name",
        "Billing API",
        "--slug",
        "billing-api",
        "--description",
        "Internal billing service.",
        "--author",
        "Jane Doe",
        "--email",
        "jane@example.com",
    )

    assert result.returncode == 0, result.stderr
    assert "Dry run complete" in result.stdout
    for path, original_content in originals.items():
        assert path.read_text(encoding="utf-8") == original_content
    assert not (tmp_path / ".env").exists()


def test_init_project_updates_metadata_and_handles_force_env(tmp_path: Path) -> None:
    """Real execution updates template metadata, generates SECRET_KEY, and respects --force-env."""
    _copy_minimal_template(tmp_path)

    first = _run_init_script(
        "--project-dir",
        str(tmp_path),
        "--non-interactive",
        "--name",
        "Billing API",
        "--slug",
        "billing-api",
        "--description",
        "Internal billing service.",
        "--author",
        "Jane Doe",
        "--email",
        "jane@example.com",
    )
    assert first.returncode == 0, first.stderr

    pyproject = (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "billing-api"' in pyproject
    assert 'description = "Internal billing service."' in pyproject
    assert 'authors = [{ name = "Jane Doe", email = "jane@example.com" }]' in pyproject

    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "# Billing API" in readme
    assert "Internal billing service." in readme
    assert "billing-api" in readme

    config_py = (tmp_path / "src" / "app" / "core" / "config.py").read_text(encoding="utf-8")
    assert 'APP_NAME: str = "Billing API"' in config_py
    assert 'APP_DESCRIPTION: str = "Internal billing service."' in config_py
    assert 'SMTP_FROM_NAME: str = "Billing API"' in config_py

    compose = (tmp_path / "docker-compose.yml").read_text(encoding="utf-8")
    assert "${POSTGRES_DB:-billing_api}" in compose
    assert "${SMTP_FROM_NAME:-Billing API}" in compose

    env_example = (tmp_path / ".env.example").read_text(encoding="utf-8")
    assert 'APP_NAME="Billing API"' in env_example
    assert 'APP_DESCRIPTION="Internal billing service."' in env_example
    assert "/billing_api" in env_example
    assert 'SMTP_FROM_NAME="Billing API"' in env_example

    env_file = tmp_path / ".env"
    assert env_file.exists()
    first_secret = _extract_secret_key(env_file.read_text(encoding="utf-8"))
    assert len(first_secret) >= 32
    assert "change-me" not in first_secret.lower()

    # Running again without --force-env keeps the existing .env untouched.
    second = _run_init_script(
        "--project-dir",
        str(tmp_path),
        "--non-interactive",
        "--name",
        "Billing API",
        "--slug",
        "billing-api",
    )
    assert second.returncode == 0, second.stderr
    assert _extract_secret_key(env_file.read_text(encoding="utf-8")) == first_secret

    # Running with --force-env overwrites .env with a fresh SECRET_KEY.
    forced = _run_init_script(
        "--project-dir",
        str(tmp_path),
        "--non-interactive",
        "--force-env",
        "--name",
        "Billing API",
        "--slug",
        "billing-api",
    )
    assert forced.returncode == 0, forced.stderr
    second_secret = _extract_secret_key(env_file.read_text(encoding="utf-8"))
    assert len(second_secret) >= 32
    assert second_secret != first_secret


def test_init_project_rejects_missing_name_and_bad_slug(tmp_path: Path) -> None:
    """CLI exits non-zero when --name is missing in non-interactive mode or slug is invalid."""
    _copy_minimal_template(tmp_path)

    missing_name = _run_init_script("--project-dir", str(tmp_path), "--non-interactive")
    assert missing_name.returncode == 2

    bad_slug = _run_init_script(
        "--project-dir",
        str(tmp_path),
        "--non-interactive",
        "--name",
        "Bad App",
        "--slug",
        "Not_A_Valid_Slug!",
    )
    assert bad_slug.returncode == 2
