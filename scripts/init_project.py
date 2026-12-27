#!/usr/bin/env python3
"""Interactive/CLI project customizer for FastAPI Backend Template.

Uses only the Python standard library so it can run before installing dependencies.
"""

from __future__ import annotations

import argparse
import re
import secrets
import sys
from collections.abc import Callable
from pathlib import Path

DEFAULT_NAME = "FastAPI Backend Template"
DEFAULT_SLUG = "fastapi-backend-template"
DEFAULT_DESCRIPTION = (
    "Production-ready pure-backend FastAPI template for small and medium projects."
)
DEFAULT_AUTHOR = "Your Name"
DEFAULT_EMAIL = "you@example.com"
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def slugify(name: str) -> str:
    """Convert a human-readable project name into a lowercase kebab-case slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return cleaned or "my-fastapi-app"


def _escape_toml_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _escape_python_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _escape_env_value(value: str) -> str:
    if any(ch.isspace() for ch in value) or '"' in value:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def _prompt(label: str, default: str) -> str:
    try:
        answer = input(f"{label} [{default}]: ").strip()
    except EOFError:
        return default
    return answer or default


def _apply_replacement(
    path: Path,
    transform: Callable[[str], str],
    *,
    dry_run: bool,
) -> bool:
    if not path.exists():
        print(f"Skipping missing file: {path}")
        return False
    original = path.read_text(encoding="utf-8")
    updated = transform(original)
    if updated == original:
        print(f"Unchanged: {path}")
        return False
    if dry_run:
        print(f"[dry-run] Would update: {path}")
    else:
        path.write_text(updated, encoding="utf-8")
        print(f"Updated: {path}")
    return True


def _update_pyproject(
    text: str,
    name: str,
    slug: str,
    description: str,
    author: str,
    email: str,
) -> str:
    _ = name
    text = re.sub(
        r'^(name\s*=\s*")[^"]*(")',
        lambda m: f"{m.group(1)}{_escape_toml_string(slug)}{m.group(2)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r'^(description\s*=\s*")[^"]*(")',
        lambda m: f"{m.group(1)}{_escape_toml_string(description)}{m.group(2)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r"^authors\s*=\s*\[\{[^\]]*\}\]",
        (
            f'authors = [{{ name = "{_escape_toml_string(author)}", '
            f'email = "{_escape_toml_string(email)}" }}]'
        ),
        text,
        count=1,
        flags=re.MULTILINE,
    )
    return text


def _update_readme(text: str, name: str, slug: str, description: str) -> str:
    text = re.sub(
        r"^#\s+" + re.escape(DEFAULT_NAME),
        f"# {name}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = text.replace(DEFAULT_DESCRIPTION, description)
    text = text.replace(DEFAULT_SLUG, slug)
    return text


def _update_config(text: str, name: str, description: str) -> str:
    escaped_name = _escape_python_string(name)
    escaped_desc = _escape_python_string(description)
    text = re.sub(
        r'(APP_NAME:\s*str\s*=\s*)"[^"]*"',
        lambda m: f'{m.group(1)}"{escaped_name}"',
        text,
        count=1,
    )
    text = re.sub(
        r'(APP_DESCRIPTION:\s*str\s*=\s*)(?:\(\s*)?"[^"]*"(?:\s*\))?',
        lambda m: f'{m.group(1)}"{escaped_desc}"',
        text,
        count=1,
    )
    text = re.sub(
        r'(SMTP_FROM_NAME:\s*str\s*=\s*)"[^"]*"',
        lambda m: f'{m.group(1)}"{escaped_name}"',
        text,
        count=1,
    )
    return text


def _update_docker_compose(text: str, name: str, slug: str) -> str:
    db_name = slug.replace("-", "_")
    text = text.replace(DEFAULT_SLUG, slug)
    text = text.replace(DEFAULT_SLUG.replace("-", "_"), db_name)
    text = text.replace("${POSTGRES_DB:-app}", f"${{POSTGRES_DB:-{db_name}}}")
    text = text.replace(
        "${SMTP_FROM_NAME:-FastAPI Backend}",
        f"${{SMTP_FROM_NAME:-{name}}}",
    )
    return text


def _update_env_example(text: str, name: str, slug: str, description: str) -> str:
    db_name = slug.replace("-", "_")
    text = re.sub(
        r"^APP_NAME=.*$",
        f"APP_NAME={_escape_env_value(name)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r"^APP_DESCRIPTION=.*$",
        f"APP_DESCRIPTION={_escape_env_value(description)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r"^SMTP_FROM_NAME=.*$",
        f"SMTP_FROM_NAME={_escape_env_value(name)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = text.replace(DEFAULT_SLUG, slug)
    text = text.replace(DEFAULT_SLUG.replace("-", "_"), db_name)
    text = text.replace("/fastapi_db", f"/{db_name}")
    return text


def _generate_env_file(
    env_example: Path,
    env_target: Path,
    *,
    dry_run: bool,
    force_env: bool,
) -> bool:
    if not env_example.exists():
        print(f"Skipping .env generation; missing {env_example}")
        return False
    if env_target.exists() and not force_env:
        print(f"Keeping existing {env_target} (pass --force-env to overwrite)")
        return False

    content = env_example.read_text(encoding="utf-8")
    secret = secrets.token_urlsafe(48)
    updated, count = re.subn(
        r"^SECRET_KEY=.*$",
        f"SECRET_KEY={secret}",
        content,
        count=1,
        flags=re.MULTILINE,
    )
    if count == 0:
        updated = f"{updated.rstrip()}\nSECRET_KEY={secret}\n"

    if dry_run:
        print(f"[dry-run] Would write {env_target} with a generated SECRET_KEY")
    else:
        env_target.write_text(updated, encoding="utf-8")
        print(f"Generated {env_target} with a fresh SECRET_KEY")
    return True


def init_project(
    *,
    project_dir: Path,
    name: str,
    slug: str,
    description: str,
    author: str,
    email: str,
    dry_run: bool = False,
    force_env: bool = False,
) -> list[str]:
    """Customize template metadata files and optionally generate `.env`."""
    if not _SLUG_RE.match(slug):
        raise ValueError(
            f"Invalid slug '{slug}'. Use lowercase letters, digits, and single hyphens."
        )

    changed: list[str] = []
    targets = [
        (
            project_dir / "pyproject.toml",
            lambda text: _update_pyproject(text, name, slug, description, author, email),
        ),
        (
            project_dir / "README.md",
            lambda text: _update_readme(text, name, slug, description),
        ),
        (
            project_dir / "src" / "app" / "core" / "config.py",
            lambda text: _update_config(text, name, description),
        ),
        (
            project_dir / "docker-compose.yml",
            lambda text: _update_docker_compose(text, name, slug),
        ),
        (
            project_dir / ".env.example",
            lambda text: _update_env_example(text, name, slug, description),
        ),
    ]

    for path, transform in targets:
        if _apply_replacement(path, transform, dry_run=dry_run):
            changed.append(str(path))

    env_example = project_dir / ".env.example"
    env_target = project_dir / ".env"
    if dry_run:
        _generate_env_file(env_example, env_target, dry_run=True, force_env=force_env)
    elif env_example.exists() and (not env_target.exists() or force_env):
        if _generate_env_file(env_example, env_target, dry_run=False, force_env=force_env):
            changed.append(str(env_target))
    elif env_target.exists():
        print(f"Keeping existing {env_target} (pass --force-env to overwrite)")
    else:
        print(f"Skipping .env generation; missing {env_example}")

    return changed


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Customize FastAPI Backend Template metadata and generate .env.",
    )
    parser.add_argument("--name", help="Human-readable project name (e.g. 'Billing API').")
    parser.add_argument(
        "--slug",
        help="Lowercase kebab-case slug (derived from --name if omitted).",
    )
    parser.add_argument("--description", help="Short project description.")
    parser.add_argument("--author", help="Author full name.")
    parser.add_argument("--email", help="Author email address.")
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Target project directory (defaults to repository root).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned edits without modifying any files.",
    )
    parser.add_argument(
        "--force-env",
        action="store_true",
        help="Overwrite an existing .env file with a fresh SECRET_KEY.",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Do not prompt for missing inputs; require --name.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = build_parser().parse_args(argv)

    if args.non_interactive:
        if not args.name:
            print("Error: --name is required with --non-interactive.", file=sys.stderr)
            return 2
        name = args.name.strip()
        slug = (args.slug or slugify(name)).strip()
        description = (args.description or DEFAULT_DESCRIPTION).strip()
        author = (args.author or DEFAULT_AUTHOR).strip()
        email = (args.email or DEFAULT_EMAIL).strip()
    else:
        name = args.name.strip() if args.name else _prompt("Project name", DEFAULT_NAME)
        suggested_slug = slugify(name)
        slug = args.slug.strip() if args.slug else _prompt("Project slug", suggested_slug)
        description = (
            args.description.strip()
            if args.description
            else _prompt("Description", DEFAULT_DESCRIPTION)
        )
        author = args.author.strip() if args.author else _prompt("Author name", DEFAULT_AUTHOR)
        email = args.email.strip() if args.email else _prompt("Author email", DEFAULT_EMAIL)

    try:
        init_project(
            project_dir=args.project_dir.resolve(),
            name=name,
            slug=slug,
            description=description,
            author=author,
            email=email,
            dry_run=args.dry_run,
            force_env=args.force_env,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print("Dry run complete; no files were modified.")
    else:
        print(f"Project initialized as '{name}' ({slug}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
