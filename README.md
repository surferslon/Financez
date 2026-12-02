# Financez
Accounting app

## Run
Requires [uv](https://docs.astral.sh/uv/).

- `make run` starts the terminal UI; `i` creates a new entry, `enter` in the list of entries edits one, `s` syncs with the client
- `make test` runs the tests in `tests/`

Other commands, from `app/`: `uv run python -m interface.cli --help`

The data is stored in `db/db.sqlite3` (override with `DATABASE_PATH`).
The client sync needs `CLIENT_URL` and `CLIENT_SYNC_TOKEN`, for example in `.env`.
