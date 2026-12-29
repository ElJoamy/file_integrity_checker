# File Integrity Checker

A command-line tool that detects tampering in log files. It records the SHA-256 hash of each file
and later reports every file that no longer matches. Python, SQLite, SQLAlchemy, and Alembic.

It solves the [File Integrity Checker](https://roadmap.sh/projects/file-integrity-checker) project
of roadmap.sh.

## Features

- Checks one file or a whole directory with its subdirectories.
- Tells a changed file apart from one that only grew, and reports missing, new, and unreadable files.
- Protects the recorded hashes with a secret key, so editing them is detected too.
- Never accepts a change by accident: recording again needs an explicit command.
- Exit codes for scripts and scheduled checks.

## Quick start

Works on Linux, macOS, and Windows, also in WSL and Git Bash. It only needs Python 3.12 or later. Run these
commands from the project folder.

Linux and macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
chmod +x integrity-check

./integrity-check init /var/log
./integrity-check check /var/log
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -e .

.\integrity-check init C:\logs
.\integrity-check check C:\logs
```

- The launcher finds `.venv` by itself, so there is nothing to activate, and it works from any folder.
- The first `init` creates the database and the key. `.env` is optional.
- Many files of `/var/log` can only be read by root. Use `sudo ./integrity-check ...` there, and
  always with the same account: the baseline belongs to the one that ran `init`.
- On Debian and Ubuntu, `venv` may need `sudo apt install python3-venv`.
- WSL and Windows need a `.venv` each. Use a separate copy of the project for each one.

## Commands

| Command | What it does |
| --- | --- |
| `init <path>` | Records the hashes. Refuses if the path already has recorded files |
| `init --force <path>` | Records the path again and accepts its current content |
| `init --reset <path>` | Discards the **whole** baseline and starts again with this path |
| `check <path>` | Compares and reports. Never changes the baseline |
| `update <path>` | Accepts the current content: changed, new, and deleted files |

`-check` and `--check` also work, and the same holds for the other commands. A relative path starts
at the current directory.

### Example

```console
$ ./integrity-check init /var/log
Hashes stored successfully.
Files recorded: 3

$ ./integrity-check check /var/log/syslog
Status: Modified (Hash mismatch)

$ ./integrity-check -check /var/log/auth.log
Status: Unmodified

$ ./integrity-check check /var/log
/var/log/syslog: Modified (Hash mismatch)
Checked 3 files: 2 unmodified, 1 modified, 0 missing, 0 new, 0 unreadable
Status: Modified

$ ./integrity-check update /var/log/syslog
Hash updated successfully.
```

Each discrepancy is also written to `logs/app.log`.

## Results

| Status | Meaning |
| --- | --- |
| `Unmodified` | Same content |
| `Modified (Hash mismatch)` | Recorded content was changed or removed |
| `Modified (Content appended)` | Recorded content is intact, with more after it |
| `Modified (Replaced by a symbolic link)` | The path now leads to another place |
| `Modified (No longer a regular file)` | A folder, pipe, or device took its place |
| `Missing` | Recorded, but no longer there |
| `New (Not in the baseline)` | There, but never recorded |
| `Unreadable (<reason>)` | It could not be verified |

| Exit code | Meaning | What to do |
| --- | --- | --- |
| 0 | Everything matches, or the change was saved | Nothing |
| 1 | A file is modified, missing, or new | Review it. If the change is legitimate, `update` it |
| 2 | The command could not finish, a file could not be read, or there was nothing to check | Read the message; often a permission is missing |
| 3 | The baseline itself was altered or deleted | See [If the exit code is 3](#if-the-exit-code-is-3) |

## Logs that grow or rotate

A log in use changes all the time, so a check of it returns 1. The detail tells the cases apart:

- **It grew.** `Content appended` means that the recorded part is intact. The new lines are not
  verified until you record them with `update`.
- **It rotated.** `syslog` starts again and its old content moves to `syslog.1`, so both are
  reported as different. Check before the rotation, and `update` the directory after it.
- **Only closed logs matter.** Exclude the active ones, for example
  `INTEGRITY_EXCLUDE_PATTERNS=syslog,auth.log`. A file that is already recorded is still compared:
  use `init --reset` to start without it.

Do not schedule `update` without a `check` first: it accepts any content, tampered or not.

## Scheduling a check

Use full paths. Each discrepancy is also written to `logs/app.log`.

### Linux and macOS (cron)

Every hour, save the output and add a line to the system log when the result is not 0:

```cron
0 * * * * /path/to/file_integrity_checker/integrity-check check /var/log > /path/to/private/last-check.txt 2>&1 || logger -p auth.warning "integrity-check exit code $?"
```

The account needs permission to read the logs, and it must be the one that ran `init`.

### Windows Task Scheduler

```powershell
$tool = "C:\path\to\file_integrity_checker\integrity-check.cmd"
$action = New-ScheduledTaskAction -Execute $tool -Argument "check `"C:\logs`""
$trigger = New-ScheduledTaskTrigger -Daily -At 8am
Register-ScheduledTask -TaskName "Log integrity check" -Action $action -Trigger $trigger
(Get-ScheduledTaskInfo -TaskName "Log integrity check").LastTaskResult   # exit code
```

## Configuration

Settings are read from environment variables and then from `.env`. All of them have a default. To
change one, copy `.env.example` to `.env`. `INTEGRITY_ENV_FILE` selects another file. Relative paths start at
the project folder, and `~` is the home folder.

Every name starts with `INTEGRITY_`, so the variables of other projects never affect the tool. A
misspelled name, a wrong value, or a missing `INTEGRITY_ENV_FILE` stops it with exit code 2.

### Log of the tool

| Variable | Default | Description |
| --- | --- | --- |
| `INTEGRITY_LOG_LEVEL` | `INFO` | Minimum severity written to the log file |
| `INTEGRITY_LOG_CONSOLE_LEVEL` | `ERROR` | Minimum severity shown on the console (stderr) |
| `INTEGRITY_LOG_DIRECTORY` | `logs` | Directory of the rotating log files of the tool |
| `INTEGRITY_LOG_FILENAME` | `app.log` | Filename of the rotating log of the tool; it must end in `.log` |
| `INTEGRITY_LOG_MAX_BYTES` | `10000000` | Maximum size in bytes of each log file of the tool (min 1024, max 1000000000) |
| `INTEGRITY_LOG_BACKUP_COUNT` | `5` | Number of rotated log files of the tool retained (min 1, max 100) |

### Database

| Variable | Default | Description |
| --- | --- | --- |
| `INTEGRITY_DB_PATH` | `data/integrity.db` | SQLite file that stores the baseline |
| `INTEGRITY_DB_BUSY_TIMEOUT_SECONDS` | `30` | Seconds to wait while another run is changing the baseline (min 1, max 600) |

### Integrity

| Variable | Default | Description |
| --- | --- | --- |
| `INTEGRITY_KEY_PATH` | `secrets/baseline_hmac.key` | Secret key that seals the baseline; the first `init` creates it |
| `INTEGRITY_INCLUDE_PATTERNS` | `*` | Comma-separated patterns of the file names a directory includes; at least one |
| `INTEGRITY_EXCLUDE_PATTERNS` | empty | Comma-separated patterns of the file names a directory skips |

Patterns are separated by commas and compared with the file name, not with its path: `*.log,syslog*`.

## How the baseline is protected

The hashes live in a private SQLite database, sealed with a key that is kept in another file. Every
command verifies the seal before using them. The guarantees and the remaining risks are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#security-model).

Keep a copy of `data/integrity.db` and `secrets/baseline_hmac.key` in separate places that the
account writing the logs cannot reach. Without the key, the baseline cannot be verified.

## If the exit code is 3

Somebody or something changed the database outside the tool, or the key is not the one that sealed
it. No earlier hash can be trusted.

1. Do not run `init --reset` yet: it discards the evidence.
2. Copy `data/`, `logs/`, and the log files to a safe place.
3. Look for the last operation and its revision in `logs/app.log`, and find out who could write to
   `data/` and `secrets/`.
4. If you have a trusted copy, restore the database **and** the key it was sealed with, and run
   `check`. Its results are valid again from the date of that copy.
5. Without a copy, review the logs by other means and only then start again. `init --reset` also
   creates a new key, so the old one stops being useful to whoever may have read it:

   ```bash
   ./integrity-check init --reset /var/log
   ```

   It keeps only this path; run `init` for any other.

## With Docker

Requires Docker with Compose. Each run executes one command and ends.

```bash
docker compose build
docker compose run --rm integrity-check init /watched
docker compose run --rm integrity-check check /watched
```

- `LOGS_PATH` chooses the folder of the host, `/var/log` by default. It is mounted read-only in
  `/watched`. In PowerShell: `$env:LOGS_PATH = "C:\logs"`.
- The recorded paths are those of the container, so this baseline is separate from the one of the
  local tool.
- The database, the key, and the log of the tool are kept in volumes.
  `docker compose down --volumes` deletes them.
- The container runs as UID 10001. Files it cannot read are reported as unreadable;
  `docker-compose.yml` explains how to add the group that can read them.

## Verification

Install the development tools with `.venv/bin/python -m pip install -e ".[dev]"` and run these with
the same Python (`.venv\Scripts\python` on Windows):

```bash
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy src tests
.venv/bin/python -m pytest
.venv/bin/python -m alembic check
.venv/bin/python -m pip_audit
```

`.github/workflows/tests.yml` runs the tests on Linux, macOS, and Windows after each push to GitHub.

The tests use temporary folders and never touch your baseline. `alembic check` needs a database that
is up to date.

## Project structure

```text
integrity-check                        Launcher for Linux, macOS, WSL, and Git Bash
integrity-check.cmd                    Launcher for Windows
launcher.py                            Entry point of both
src/cli.py                             Arguments, printed text, and exit codes
src/services/                          Rules
src/repositories/                      SQL
src/models/, src/schemas/              Tables and reports
src/utils/                             Discovery, hashing, seal, permissions, errors, and logger
src/config/                            Settings, database, and migrations
alembic/                               Migrations
tests/                                 Unit and integration tests
docs/                                  Documentation
data/, secrets/, logs/                 Created when used; never committed
```

## Documentation

- [Product requirements](docs/PRD.md)
- [Architecture and security model](docs/ARCHITECTURE.md)
- [Command-line design](docs/DESIGN.md)
- [Engineering rules](docs/RULES.md)
- [Durable decisions](docs/MEMORY.md)
- [Task status](docs/TASKS.md)
- [Graphify workflow](docs/GRAPHIFY.md)
<!-- - [Agent guide](AGENTS.md) -->

## Author

<p align="center">
  <a href="https://github.com/ElJoamy">
    <img src="https://avatars.githubusercontent.com/u/68487005?v=4" width="100" alt="ElJoamy" style="border-radius:50%" />
    <br />
    <sub><b>Joseph Meneses (ElJoamy)</b></sub>
  </a>
  <br />
  Backend and AI Developer · Cybersecurity Engineer
  <br />
  <a href="https://linkedin.com/in/joamy5902">
    <img src="https://img.shields.io/badge/LinkedIn-0077B5?style=for-the-badge&logo=linkedin&logoColor=white" />
  </a>