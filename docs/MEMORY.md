# Durable Decisions

| Decision | Reason |
| --- | --- |
| SQLite, not the MySQL of the reference projects | One person uses it on one computer; checking logs must not depend on a server or a password |
| A command-line tool, not an API | The assignment asks for a command, and it must be easy to schedule |
| No Swagger, OpenAPI, or Arazzo | They describe HTTP endpoints and there are none; the interface is documented in `DESIGN.md` |
| Synchronous code | One command does one thing at a time, so `async` would add complexity without a benefit |
| SHA-256 for the files | Named in the assignment, in the standard library, and without known practical collisions |
| HMAC over the hashes, not only the hashes | Without a secret, whoever edits the database could also recalculate a hash |
| One seal over the whole baseline, not one per row | A seal per row does not notice a deleted row or an old one put back |
| Key in a file outside the database | A copy of the database alone is not enough to forge a baseline |
| The key is never created again while a baseline exists | A new key would hide that the previous one was lost or replaced |
| `init --reset` always creates a new key | The old one may be known, and it would accept an old copy of the database |
| A key without its database is tampering, not a first use | Otherwise deleting the database would hide a change |
| `update` forgets a recorded file replaced by a link or a folder | The file is gone, and without this only `--reset` could clear it |
| The log file and its folder are created with the first record | Importing a module, or asking for `--help`, must not create anything |
| Only errors reach the console log | The results are already on standard output |
| The launcher finds `.venv` by itself | It works the same on every system and in scheduled tasks, without activating an environment |
| Every variable starts with `INTEGRITY_` | In a terminal, a `DB_PATH` of another project made `init --reset` replace its database |
| Unknown `INTEGRITY_` variables are errors | A misspelled pattern would silently change what is checked |
| `init` refuses a database with tables of another program | A wrong path must not destroy data |
| `init` applies the migrations | The first use needs no extra step, and the file belongs to one person |
| `init` refuses when the path is already recorded | Repeating a command by accident must not accept tampering; `update` and `--force` are explicit |
| Appended content has its own detail, but is still `Modified` with exit code 1 | A log in use grows normally, but the tool cannot know who wrote the new lines |
| Every regular file counts, whatever its extension | `syslog` and `wtmp` have none; patterns can narrow it |
| Recorded files are compared even if a pattern now excludes them | Changing a setting must not silence a discrepancy |
| Symbolic links are not followed | A link could take the check to another file and hide the replacement |
| A path that cannot be read keeps its recorded hash | Taking away a permission must not remove a file from the baseline |

Reference projects: `backend_audio_trans` for structure, settings, logging, and documentation, and
`itsecurity-scans` for the agent guide. Neither is a runtime dependency.
