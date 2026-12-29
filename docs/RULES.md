# Engineering Rules

## Structure

- CLI -> Service -> Repository. `src/cli.py` holds no rules, services hold no SQL and print
  nothing, and repositories never commit.
- The service returns the dataclasses of `src/schemas/reports.py`; only the CLI turns them into text.
- Shared helpers only when they have two real uses.
- The code is synchronous.
- Every feature works on Linux, macOS, and Windows. System differences stay in `src/utils/` and the
  launchers.

## Command line

- Follow [DESIGN.md](DESIGN.md). Printed texts and exit codes are a contract: scripts depend on them.
- Expected failures are `ApplicationError` subclasses with a `client_message` that is safe to show.
  A traceback only goes to the log file.
- Every setting starts with `INTEGRITY_` and has a default, a `description`, and sensible bounds.

## Security

- Load and verify the whole baseline before using any row of it.
- Every change recalculates the seal in the same transaction.
- Create the key only when there is no baseline, or with `--reset`. Never log or print it.
- Compare seals with `hmac.compare_digest`.
- Open log files only through `src/utils/hashing.py`, which rejects links and special files.
- Pass every path through `display_path` before printing or logging it.
- What cannot be read is reported, never skipped, and never removes a recorded row. A file
  replaced by something else is gone, not unreadable.
- Never write to, move, or delete a log file that is being checked.
- Secrets live only in `.env` and `secrets/`. A new kind of secret is added to `.gitignore` and
  `.dockerignore`.
- Before adding a dependency, check its publisher and license, run `pip-audit`, and pin it.

## Database

- Every table change is an Alembic migration, reviewed by hand and reversible.
- `init` is the only command of the tool that applies migrations.
- A new column of `baseline_files` that matters for integrity also enters the seal, with a new
  version prefix in its message.
- Tests use temporary databases, never the one in `data/`.

## Logging

Use `setup_logger(__name__, get_log_settings())`, as in the reference projects. Record one line per
operation, each discrepancy, changes of the key and of the tables, and failures. Do not add loggers to
modules without useful events. Results are printed by the CLI, never with the logger.

## Tests

A fixed bug keeps a regression test in `tests/integration/test_regressions.py`.

## Definition of done

Ruff, mypy, and the full test suite pass; `alembic check` reports no changes; `README.md`
and `docs/` are updated in the same change.
