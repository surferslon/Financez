run:
	docker compose up

build:
	docker compose build
	docker compose up

dev:
	uv run python app/manage.py runserver
