# Command-Line Design

**Date:** 2026-12-29

The commands, results, and exit codes are defined in [PRD.md](PRD.md). This document explains how
they are presented. There is no graphical or web interface.

## Conventions

| Topic | Rule |
| --- | --- |
| Shape | `integrity-check <command> [options] <path>`, with one path per run |
| Relative paths | The argument starts at the current directory; settings start at the project folder |
| Standard output | Results: statuses, summaries, and confirmations |
| Standard error | `Error: <message>`, `Not recorded: <path> (<reason>)`, and failures of the logger |
| Exit code | The result for scripts. Decide with it, not with the text |
| Questions | None. The tool never waits for an answer, so it can be scheduled |

## Output of a check

- One file: a single `Status:` line, as in the assignment.
- A directory: one line for each file that needs attention, the summary with the counts, and a final
  `Status:` line. Unmodified files only appear in the count, so a problem is never lost in a long list.

The final line of a directory is `Unmodified`, `Modified`, or `Incomplete`. `Incomplete` means that
nothing different was found, but some file could not be read. When both things happen, `Modified`
and exit code 1 win: a discrepancy is more urgent.

The logger writes each discrepancy to its file. It only shows errors on the console, so a terminal does
not repeat the results; `INTEGRITY_LOG_CONSOLE_LEVEL` changes it.

## Wording

- Short sentences that say what happened. Statuses keep the same words everywhere.
- "Modified" describes a fact. The tool does not say "attack": it cannot know who made the change.
- An error says what to do next when there is a safe option. It never suggests resetting a baseline
  that failed its verification as if it were routine.
- Internal details, such as SQL or a traceback, go to the log file only.

## File names

Whoever can create a log can choose its name. Control characters, such as line breaks and terminal
sequences, and bytes that are not valid text are escaped before printing. A character that the
console cannot show never stops the command.

## Actions that accept changes

`check` is read-only. Accepting content always needs an explicit command:

| Command | Scope |
| --- | --- |
| `update` | The given path |
| `init --force` | The given path |
| `init --reset` | The whole baseline |
