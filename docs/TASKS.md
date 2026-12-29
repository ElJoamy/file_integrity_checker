# Tasks

## Needs the owner

- [ ] Decide which paths to watch, and with which account the tool runs. See the remaining risks in
  [ARCHITECTURE.md](ARCHITECTURE.md#remaining-risks).
- [ ] Keep a copy of the database and the key in separate, private places after the first `init`.
- [ ] Schedule the check: [README.md](../README.md#scheduling-a-check).
- [ ] First real `docker compose build` and run.
- [ ] Create the Git repository, if it is wanted.

## Not verified yet

Move each item to "Done" only after running it, with its result.

- [ ] The test suite on Linux and macOS: the first push to GitHub runs it. On Windows, 7 tests are skipped: POSIX permissions, pipes,
  links to files, and names with control characters.
- [ ] The Bash launcher and the owner-only permissions on Linux or macOS.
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
- [x] `pip-audit` found no known vulnerabilities in the pinned dependencies.
- [x] First Graphify graph: [GRAPHIFY.md](GRAPHIFY.md).
- [x] The example of the README run on Windows with a temporary baseline: record, compare, update,
  altered database (exit code 3), and `init --reset`.
