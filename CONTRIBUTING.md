# Contributing to FastAPI Backend Template

First off—thank you for considering contributing! Whether you are fixing a typo, improving documentation, adding a test, or building a new feature, your work helps make backend development cleaner and more approachable for everyone.

This repository welcomes **both seasoned engineers and first-time open-source contributors**. Nobody expects perfection on your first pull request—we are happy to help you iterate through review.

Please note that this project follows our [Code of Conduct](CODE_OF_CONDUCT.md). By participating, you agree to uphold it.

---

## Your First Open-Source PR (Step by Step)

Never contributed on GitHub before? Follow this checklist from start to finish:

### 1. Pick an Issue (or Start Small)
- Check the [Issues tab](https://github.com/Alhariri369/fastapi-backend-template/issues) for items labeled [`good first issue`](https://github.com/Alhariri369/fastapi-backend-template/labels/good%20first%20issue) or [`help wanted`](https://github.com/Alhariri369/fastapi-backend-template/labels/help%20wanted).
- Browse [`ROADMAP.md`](ROADMAP.md) for upcoming ideas.
- Leave a quick comment like *"I'd like to work on this!"* so nobody duplicates your effort.
- Found a small typo or doc gap? Feel free to open a PR directly without waiting for an issue.

### 2. Fork & Clone
Click **Fork** in the top-right corner of the GitHub page, then clone *your* fork:

```bash
git clone https://github.com/<your-username>/fastapi-backend-template.git
cd fastapi-backend-template

# Add the original repo as "upstream" so you can stay in sync later
git remote add upstream https://github.com/Alhariri369/fastapi-backend-template.git
```

### 3. Create a Branch
Always work on a descriptive branch rather than `main`:

```bash
git checkout -b feat/task-due-soon-filter
# Other good prefixes: fix/, docs/, test/, refactor/, chore/
```

### 4. Set Up Your Environment
You do not need Docker for most contributions. Run:

```bash
make setup
make migrate
```

If you don't have `make`, run `uv sync && cp .env.example .env && uv run alembic upgrade head`.

Optional (recommended): install the pre-commit hooks so formatting issues are caught automatically before you commit:

```bash
uv run pre-commit install
```

### 5. Make Your Changes
- Keep pull requests focused on **one** logical change—small PRs are faster to review and easier to merge.
- Add or update tests in `tests/` for behavior changes.
- Update docs (`README.md`, `docs/**`, or `examples/requests.http`) if you change endpoints, settings, or developer workflows.

### 6. Run the Full Quality Check
Before pushing, run the exact checks that CI runs:

```bash
make check
```

This runs Ruff linting, Ruff formatting check, strict Mypy type checking, and the pytest suite. If Ruff flags formatting issues, run `make format` to fix them automatically.

> **Testing against PostgreSQL:** CI tests both SQLite (Python 3.11 & 3.12) and PostgreSQL 16. If your change touches SQLAlchemy models, migrations, or query expressions, make sure your code stays portable across both engines—or test locally against Docker Compose (`make dev-docker`).

### 7. Commit with Conventional Commits
Use clear, concise commit messages following [Conventional Commits](https://www.conventionalcommits.org/):

```bash
git add <files>
git commit -m "feat(tasks): add due-soon filter query parameter"
```

Common types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`.

### 8. Push & Open a Pull Request
```bash
git push origin feat/task-due-soon-filter
```

Go to your fork on GitHub and click **Compare & pull request**. Fill out the PR template explaining:
- **What** changed and **why**
- **How** you tested it (output or confirmation of `make check`)
- Any linked issue (e.g. `Closes #42`)

### 9. Respond to Review
Code review is a conversation, not a test. If a reviewer suggests changes:
- Push new commits to the same branch—the PR updates automatically.
- Ask questions if any feedback is unclear!
- Once approved and CI is green, a maintainer will merge your PR. Congratulations on your contribution!

---

## Coding Standards

To keep the codebase clean and pleasant for everyone:

- **Python `>=3.11` compatibility**: Avoid Python 3.12+-only syntax such as `class Box[T]:`, `type Alias = ...`, or `itertools.batched`. Use `TypeVar` + `Generic[T]`, `StrEnum`, `datetime.UTC`, and `X | Y` unions.
- **Formatting & Linting**: Managed by **Ruff** (`make lint`, `make format`). Configuration lives in `pyproject.toml`.
- **Typing**: **Mypy strict mode** (`make typecheck`) must pass across `src/` and `tests/`. Avoid bare `Any` unless interfacing with untyped external data.
- **Module Layering**: Follow the `models.py` → `schemas.py` → `repository.py` → `service.py` → `router.py` split inside `src/app/modules/<module>/`:
  - `repository.py` handles database queries only (no HTTP or `FastAPI` imports).
  - `service.py` owns business rules, authorization checks, and raises `AppError` subclasses from `src/app/core/exceptions.py`.
  - `router.py` stays thin: request/response schemas, FastAPI dependencies, status codes, and delegating to the service.
- **Portable Database Types**: Use `UUIDPrimaryKeyMixin` / `Uuid(as_uuid=True)`, `TZDateTime` (UTC-normalized), and `Enum(..., native_enum=False, length=32)` so models work identically on SQLite and PostgreSQL. Always follow model changes with an Alembic migration (`make revision m="describe change"`).
- **No `print()` in `src/app/`**: Use `structlog` via `structlog.get_logger(__name__)` so logs carry `request_id` and respect `LOG_FORMAT`.
- **Safe Errors**: Raise subclasses of `AppError` (`BadRequestError`, `UnauthorizedError`, `ForbiddenError`, `NotFoundError`, `ConflictError`, `ServiceUnavailableError`) so responses consistently use RFC 7807 `application/problem+json`.

---

## Adding a New Feature Module

Building a brand-new resource (like `notes`, `projects`, or `comments`)? Follow the hands-on walkthrough in [Add Your First Module](docs/guides/add-your-first-module.md).

---

## Reporting Bugs & Requesting Features

- **Bugs**: Open a [Bug Report](https://github.com/Alhariri369/fastapi-backend-template/issues/new/choose) and include Python version, database URL type (SQLite or PostgreSQL), steps to reproduce, and any error output (including `request_id` if applicable).
- **Feature Requests**: Use the Feature Request form and briefly describe the problem you're solving. Remember our core goal: keep the default template **lean and pure backend**—large optional integrations (Redis, Sentry, rate limiting) are best contributed as guides in `docs/recipes/` rather than mandatory dependencies.
- **Security Issues**: Please do **not** open a public issue. Follow [`SECURITY.md`](SECURITY.md) instead.

Thank you for helping improve `fastapi-backend-template`!
