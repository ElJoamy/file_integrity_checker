# Product Requirements

## Purpose

A command-line tool that detects tampering in log files. It records the SHA-256 hash of each
file and later reports every file that no longer matches.

## Requirements

| # | Requirement | How it is met |
| --- | --- | --- |
| 1 | Accept a directory or a single log file | Every command takes one path |
| 2 | Use a cryptographic hash | SHA-256, read in blocks |
| 3 | Store the hashes securely on first use | Private SQLite database, sealed with an HMAC key |
| 4 | Compare later hashes with the stored ones | `check` |
| 5 | Report discrepancies clearly | One line per affected file, a summary, and an exit code |
| 6 | Allow manual re-initialization | `update`, `init --force`, and `init --reset` |

## Commands

| Command | Rule |
| --- | --- |
| `init <path>` | Records the files. Refuses when some are already recorded, so tampering is never accepted by accident |
| `init --force <path>` | Records the path again and accepts its current content |
| `init --reset <path>` | Discards the whole baseline, also a damaged one, and starts again with this path |
| `check <path>` | Compares and reports. Never changes the baseline |
| `update <path>` | Accepts the current content of a file or directory: changed, new, and deleted files. Needs a baseline. A file replaced by a link or a folder counts as deleted |

`-check` and `--check` are accepted as `check`, because the assignment uses both forms. The same
holds for the other commands.

## Results of a check

| Status | Meaning |
| --- | --- |
| `Unmodified` | Same content |
| `Modified (Hash mismatch)` | Recorded content was changed or removed |
| `Modified (Content appended)` | Recorded content is intact and there is more after it, as in a log in use |
| `Modified (Replaced by a symbolic link)` | The path now leads to another place |
| `Modified (No longer a regular file)` | A folder, pipe, or device took its place |
| `Missing` | Recorded, but no longer there |
| `New (Not in the baseline)` | There, but never recorded |
| `Unreadable (<reason>)` | It could not be verified |

| Exit code | Meaning |
| --- | --- |
| 0 | Everything matches, or the change was saved |
| 1 | At least one file is modified, missing, or new |
| 2 | The command could not finish, or some file could not be read, or there was nothing to check |
| 3 | The baseline itself was altered or deleted; its results cannot be trusted |

## Files covered

A directory includes its subdirectories. Every regular file counts, because many logs have no
extension (`syslog`, `wtmp`); `INTEGRITY_INCLUDE_PATTERNS` and `INTEGRITY_EXCLUDE_PATTERNS` narrow
it. Symbolic links are not followed. The files of the tool itself are skipped.

## Out of scope

HTTP API, web interface, continuous monitoring, notifications, and restoring files.
