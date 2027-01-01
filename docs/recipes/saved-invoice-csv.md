# Reopen a CSV report after a lost response

You asked for a report and the tab closed. Did the server save it? Give the
report a name **before** sending the request. Here each signed-in user can
try the same synthetic invoice match under `march`. The API saves it on
one machine. A separate Python process calculates the answer. Use this with Track A’s
local SQLite setup, where the API and worker can share a private disk.

## Prepare one local report

Follow [Track A](../../README.md#track-a-30-second-local-start-no-docker-sqlite)
through `make migrate`. Stop the dev server if it's running. Save the
[Primitive 0.0.15 wheel](https://github.com/primitivesystemsdev/examples/releases/download/python-worker-1d814551/primitive_fastapi_forecast_demo-0.0.15-py3-none-any.whl)
in `~/Downloads`. The commands check the download with `shasum`, then
use it to generate the worker and CSV routes outside the checkout.
The project dependencies stay the same.

From the project root in Bash or Zsh, run this once on a development machine.
If you already have a report, [reopen it](#reopen-the-report) without repeating setup.

```bash
source .venv/bin/activate
(
  set -eu
  cd "$HOME"
  wheel=Downloads/primitive_fastapi_forecast_demo-0.0.15-py3-none-any.whl
  printf '%s  %s\n' 9814e2fb9664769cce2234b2c0383c844ff5b0301ebc3c2bc00a6d50e0f91c35 "$wheel" | shasum -a 256 -c -
  PYTHONPATH="$wheel" python -BPS -c 'from first_worker.scaffold import main; main()' .saved-invoice --invoice-csv
  cd .saved-invoice
  python -EsB -m unittest check_invoice_csv
  python -EsB -m report_jobs init "$PWD/reports.sqlite"
)
```

## Use the template's sign-in

Save this as `~/.saved-invoice/reopen.py`. The active user's UUID scopes
each receipt. The server approves just one example amount and calculation.

```python
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import Depends

from app.core.config import get_settings
from app.main import app
from app.modules.auth.dependencies import get_current_active_user
from app.modules.users.models import User
from invoice_csv import INVOICES, invoice_downloads
from report_jobs.routes import reports

db = Path(__file__).resolve().with_name("reports.sqlite")
prefix = get_settings().API_V1_PREFIX


def owner(user: Annotated[User, Depends(get_current_active_user)]) -> UUID:
    return user.id


def original(user_id, key):
    # All demo users get the same sample. Look up real inputs by (user_id, key).
    return {"invoices": [50, 75], "payment": 125} if key == "march" else None


def approved(user_id, key, revision, batch):
    return revision == INVOICES and batch == original(user_id, key)


app.include_router(reports(db, owner, approved), prefix=prefix)
app.include_router(invoice_downloads(db, owner, original), prefix=prefix)
```

Start the API from the project root in the same shell so it still uses
your local `dev.db`.

```bash
python -m uvicorn --app-dir "$HOME/.saved-invoice" reopen:app
```

1. Open [Swagger UI](http://127.0.0.1:8000/docs). Register a local test
   account if needed. Click **Authorize** and enter your email as the username.
2. Execute `POST /api/v1/reports/march` with `{"invoices":[50,75],"payment":125}`.
   Ignore the 202 response. Close the tab and stop the API with Ctrl+C.
   Keep `dev.db` and the `~/.saved-invoice` directory for the next step.
3. In the same shell, finish one report while the API is down.

```bash
(cd "$HOME/.saved-invoice" && python -EsB -m report_jobs work "$PWD/reports.sqlite")
python -m uvicorn --app-dir "$HOME/.saved-invoice" reopen:app
```

## Reopen the report

If you closed the terminal, go back to the project root. Activate
`.venv` and start the same API with the `--app-dir` command above.
Open `/docs` and authorize again as the same user.

Run `GET /api/v1/reports/march` first.

If it's `pending`, stop Uvicorn with Ctrl+C. Check that no worker is
running. In the same terminal, run both commands in step 3 to finish
one report and restart the API. Authorize again in `/docs` and repeat
the GET.

Once it says `succeeded`, use `GET /api/v1/reports/march/download.csv`. The row
`125,yes,2` means two invoices explain the payment. Another account with
no report gets 404. Check the account and original file before retrying.

This exercise assumes one persistent disk, one worker and a repeatable
calculation. Keep the original approved inputs for downloads. In a real
app, check access on every read and plan for retention and worker failures.
