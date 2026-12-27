## Summary

<!-- Briefly describe what this PR changes and why. -->

Closes #<!-- issue number, if applicable -->

## Type of Change

- [ ] Bug fix (`fix`)
- [ ] New feature (`feat`)
- [ ] Documentation / guide / recipe (`docs`)
- [ ] Refactor / cleanup (`refactor`)
- [ ] Tests (`test`)
- [ ] CI / Docker / tooling (`ci` / `chore`)

## Checklist

Run `make check` locally before marking ready for review:

- [ ] `uv run ruff check .` passes
- [ ] `uv run ruff format --check .` passes
- [ ] `uv run mypy src tests` passes
- [ ] `uv run pytest` passes (and new behavior is covered by tests)
- [ ] Changes keep Python 3.11+ compatibility
- [ ] If database models changed, an Alembic migration is included and tested on SQLite (and PostgreSQL if applicable)
- [ ] Relevant docs (`README.md`, `docs/`, `examples/requests.http`) are updated if behavior changed

## Notes for Reviewers

<!-- First time contributing to open source? Mention it here if you'd like extra-friendly guidance during review! -->
