FROM python:3.12

ADD ./app /usr/app
ADD ./pyproject.toml ./uv.lock /usr/app/
WORKDIR /usr/app

RUN pip install uv && uv sync --locked --no-dev

RUN uv run --no-sync python manage.py collectstatic --noinput
