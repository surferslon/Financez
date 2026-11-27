UV_RUN := uv run $(if $(wildcard .env),--env-file ../.env)

.PHONY: run test

run:
	cd app && $(UV_RUN) python -m interface.cli run

test:
	uv run pytest
