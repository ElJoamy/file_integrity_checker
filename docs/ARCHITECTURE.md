# Architecture

## Layers

```mermaid
flowchart LR
    User --> CLI[src/cli.py] --> Service --> Repository --> SQLite[(SQLite)]
    Service --> Utils[Utils: discovery, hashing, seal]
    Utils --> Files[Log files] & Key[HMAC key]
```

| Path | Responsibility |
| --- | --- |
| `integrity-check`, `integrity-check.cmd` | Launchers for `sh` and for Windows; they choose the Python |
| `launcher.py` | Common entry point: checks the version of Python and the dependencies |
| `src/cli.py` | Arguments, printed text, and exit codes; no rules |
| `src/services/integrity_service.py` | Rules and transactions |
| `src/repositories/baseline_repository.py` | SQL; it never commits |
| `src/models/` | Tables |
| `src/schemas/reports.py` | Results that the service returns to the command line |
| `src/utils/` | Discovery, hashing, seal, permissions, errors, and logger |
| `src/config/` | Typed settings, database, and migrations |
| `alembic/` | Migrations |

## Data model

| Table | Content |
| --- | --- |
| `baseline_files` | One row per file: `path`, `sha256`, `size_bytes`, `recorded_at` |
| `baseline_seal` | A single row: `revision`, `mac`, `sealed_at` |

`path` holds the bytes the operating system uses, because a Linux file name may not be valid
UTF-8. Dates are naive UTC.

## Security model

The person who alters a log may also try to alter its hash, so the baseline is protected too.

- **Seal.** Each change recalculates an HMAC-SHA256 over every row and the revision. Every command
  verifies it first. An edited, added, or deleted row stops the command with exit code 3, and so
  does an emptied or deleted database while its key exists.
- **Key.** 32 random bytes in `secrets/baseline_hmac.key`, created on the first `init`. It is never
  created again while a baseline exists, and never logged or printed. `init --reset` always creates
  another, which replaces the previous one only when the new baseline is saved. Copies of the old
  database stop being valid.
- **Permissions.** The key, the database, and the folders the tool creates are only accessible by
  their owner; on Windows, also by SYSTEM and Administrators in the folders. On Linux and macOS a key
  that others own or can access is rejected.
- **Files.** Links are not followed, only regular files are opened, and opening never blocks on a
  pipe. A recorded file or folder replaced by a link is reported.
- **Output.** File names are escaped before they are printed or logged, so a name cannot forge a
  line or send commands to the terminal.
- **Failures are visible.** A file or folder that cannot be read is reported and never counted as
  unmodified, and checking nothing is an error. On Windows this includes names that end in a dot or a
  space, and names that differ only in case.
- **Launcher.** On Windows it does not run a `python` found in the current folder.

### Remaining risks

- Whoever can read the key and write the database can forge a baseline. Run the tool with a
  separate account, or move the key and the database with `INTEGRITY_KEY_PATH` and `INTEGRITY_DB_PATH`.
- Replacing the database with an older copy sealed with the same key is not detected. The revision in
  the log of the tool helps to notice it.
- Deleting the database **and** the key looks like a first use.
- Links found inside a directory are neither recorded nor reported, unless they replace a recorded file.
- Alternate data streams of NTFS are not hashed.
- On Linux and macOS, `init --reset` during another run of `update` can discard what it saved.
- A change made and undone between two checks leaves no trace.
- The first `init` trusts what it finds.

## Transactions

`init` and `update` hold the SQLite write lock (`BEGIN IMMEDIATE`) from reading the baseline until
sealing it, so two runs cannot overwrite each other. They save everything or nothing.
`init --reset` prepares a new database and key, and swaps them in at the end.

## Migrations

`init` applies pending migrations, so the first use needs no extra step. This differs from a server
with a shared database: here the file belongs to one person. The other commands never alter the
tables.
