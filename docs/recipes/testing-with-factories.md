# Recipe: Scaling test data with factories

**Problem:** a test needs more than one or two users — a page of results, an
admin plus some members, an inactive account next to an active one — and
copy-pasting user setup into every test makes the suite slow to read and
painful to change.

**Approach:** this template already ships a small factory as a pytest fixture,
so start there and only add a factory library when the fixture stops being
enough. Nothing in this recipe is required, and the template does not include
factory_boy or polyfactory — adopting either is an opt-in decision for your
fork.

## What you already have

[`tests/conftest.py`](../../tests/conftest.py) provides function-scoped async
fixtures. Each test runs inside a transaction that is rolled back afterwards,
so data created in one test never leaks into the next:

| Fixture | What it gives you |
| --- | --- |
| `db_session` | An `AsyncSession` bound to the per-test transaction. |
| `client` | An `httpx.AsyncClient` wired to the app and `db_session`. |
| `user_factory` | An async callable that creates and flushes a `User`. |
| `auth_headers` | Builds `Authorization` headers for a given user. |

`user_factory` accepts keyword overrides (`email`, `password`, `is_active`,
`is_superuser`), generates a unique email when you do not pass one, hashes the
password for you, and returns a `(user, plain_password)` tuple:

```python
async def test_factory_returns_plain_password(user_factory):
    user, password = await user_factory(is_active=False)
    assert user.is_active is False
    assert password == "Test1234!"
```

Note the `await`: the factory is async because it writes through
`db_session`. It flushes but does not commit, which is what lets the
rollback clean everything up.

## 1. Scale with the fixture first

For a handful of users, a loop plus explicit overrides is usually all you
need. Override only the fields the test actually cares about, so the intent
stays readable:

```python
async def test_members_have_unique_emails(user_factory):
    members = [await user_factory() for _ in range(5)]
    emails = {user.email for user, _ in members}
    assert len(emails) == 5
```

```python
async def test_admin_and_member(user_factory, auth_headers):
    admin, _ = await user_factory(is_superuser=True)
    member, _ = await user_factory(email="member@example.com")
    assert auth_headers(admin) != auth_headers(member)
```

Two habits keep this cheap and deterministic:

- **Create only what the test asserts on.** Every `user_factory` call hashes a
  password, so building fifty users "just in case" makes the suite slower
  for no coverage gain.
- **Pass explicit values for anything you assert on.** Rely on the generated
  unique email for uniqueness, not for a specific expected value.

## 2. Extract a local helper when a shape repeats

If several tests need the same variation, wrap the fixture in a small helper
next to the tests that use it (or in a `tests/factories.py` module of your
own). Keep the helper dumb — defaults only, no business logic:

```python
async def make_admin(user_factory, **overrides):
    overrides.setdefault("is_superuser", True)
    return await user_factory(**overrides)
```

This keeps persistence, hashing, and cleanup in the existing fixture while
giving repeated shapes a name. For many projects this is as far as factories
ever need to go.

## 3. Opt in to a factory library when shapes multiply

When you have several models with interlocking defaults, traits, and
sequences, a library such as [factory_boy](https://factoryboy.readthedocs.io/)
or [polyfactory](https://polyfactory.litestar.dev/) earns its keep. Add it as
a dev dependency in your fork — it is deliberately not part of this
template:

```bash
uv add --dev factory-boy
```

One low-risk way to adopt factory_boy here is to let it generate the keyword
arguments and keep `user_factory` in charge of async persistence and password
hashing:

```python
import factory


class UserKwargsFactory(factory.Factory):
    class Meta:
        model = dict

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    is_active = True
    is_superuser = False
```

```python
async def test_admin_from_factory(user_factory):
    admin, _ = await user_factory(**UserKwargsFactory.build(is_superuser=True))
    assert admin.is_superuser is True
```

Prefer polyfactory instead if you mainly want typed factories for dataclasses
or Pydantic models rather than declarative traits and sequences. Pick one
library, not both.

Whichever you choose:

- Keep randomness seeded or avoided. A sequence is reproducible; unseeded
  fake data is a classic source of flaky, order-dependent tests.
- Do not bypass `user_factory` by inserting users with plain-text passwords —
  login tests would then pass against data production could never contain.
- Keep factory defaults valid but boring. Tests should override the one field
  that makes their scenario special.

## When to stay simple vs. when to adopt factories

Stay with `user_factory` and local helpers when:

- tests need one to five users with a field or two overridden;
- the same shapes repeat only within one test module;
- you value zero extra dependencies over declarative syntax.

Adopt a factory library when:

- several models need consistent, interlocking default data;
- you find yourself writing many near-identical helper functions;
- traits or sequences ("admin", "inactive", numbered emails) appear across
  many modules and need one shared definition.

## Related recipes

- [Rate limiting](rate-limiting.md) — another opt-in addition, with the same
  "add it when you need it" trade-off.
- [Redis and background jobs](redis-and-background-jobs.md) — for work that
  outgrows a single process.
