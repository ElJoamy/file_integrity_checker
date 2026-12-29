# Tasks

## Needs the owner

- [ ] Decide which paths to watch, and with which account the tool runs. See the remaining risks in
  [ARCHITECTURE.md](ARCHITECTURE.md#remaining-risks).
- [ ] Keep a copy of the database and the key in separate, private places after the first `init`.
- [ ] Schedule the check: [README.md](../README.md#scheduling-a-check).
- [ ] First real `docker compose build` and run.

## Not verified yet

Move each item to "Done" only after running it, with its result.

- [ ] GitHub Actions on Windows: 2 of 243 tests failed, because its account reads folders that deny
  access. The tests are now skipped there; the next push has to confirm it.
- [ ] The cron and Task Scheduler examples of the README.
- [ ] A second review, of the corrections made after the first ones.

## Later

- [ ] Record the last revision outside the computer, to detect an old copy of the database.
- [ ] A command to list what is recorded.
- [ ] JSON output for other programs.
- [ ] A command to replace the key without recording the files again.

## Done on 2026-12-29

- [x] `init`, `check`, and `update` for files and directories, with the sealed baseline.
- [x] Initial migration; `alembic check` found no differences with the models.
- [x] Launchers, Docker files, and tests written.
- [x] Security and correctness reviews, with a regression test for each correction.
- [x] On Windows: Ruff and mypy clean, 242 tests passed and 7 skipped with Python 3.12.
- [x] GitHub Actions on Linux and macOS, with Python 3.12 and 3.14, including the launcher and the
  owner-only permissions: 242 tests passed on Linux and 241 on macOS.
- [x] `pip-audit` found no known vulnerabilities in the pinned dependencies.
- [x] First Graphify graph: [GRAPHIFY.md](GRAPHIFY.md).
- [x] The example of the README run on Windows with a temporary baseline: record, compare, update,
  altered database (exit code 3), and `init --reset`.
