# syntax=docker/dockerfile:1
FROM python:3.14-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

COPY --from=ghcr.io/astral-sh/uv:0.9.9 /uv /uvx /bin/

WORKDIR /app

# The virtualenv lives outside /app, so the source bind mount in Compose does not hide it.
COPY pyproject.toml uv.lock ./
EXPOSE 8000


FROM base AS production

RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-install-project --no-dev

# A new volume takes the owner of the folder it covers, so the app can write its files.
RUN useradd --uid 1000 --create-home app && install -d -o app -g app /media
COPY . .

# The commit, shown in error reports. In the image, so that only a new version changes it.
ARG RELEASE=""
ENV DJANGO_SETTINGS_MODULE=config.settings.prod \
    MEDIA_ROOT=/media \
    RELEASE=$RELEASE
USER app
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3", "--threads", "4", \
     "--timeout", "60", "--worker-tmp-dir", "/dev/shm"]


FROM base AS dev

RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-install-project
COPY . .

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
