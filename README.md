# Zapisani

Management app for appointment-based service businesses: clients, services, staff schedules,
stations/rooms, bookings with conflict checks, payroll, finance, SMS/e-mail reminders.

Status: Stage 0 (foundation + Finance module) in progress.

See [`docs/DECISIONS.md`](docs/DECISIONS.md), [`docs/adr/`](docs/adr/) and
[`CONTRIBUTING.md`](CONTRIBUTING.md).

## Run locally

Requirements: Docker with Compose. For frontend checks on the host: Node 24.

```bash
docker compose up --build
```

| What | URL |
| --- | --- |
| App (Vite dev server) | http://localhost:5173 |
| Booking page for clients (switch it on in Ustawienia first) | http://localhost:5174/<address of the salon> |
| API health check | http://localhost:5173/api/health/ |
| Django admin | http://localhost:5173/admin/ |
| API docs (development only) | http://localhost:5173/api/docs/ |
| E-mails sent in development (Mailpit) | http://localhost:8025 |

Create a business and its owner, then open the printed link to set the owner's password:

```bash
docker compose exec backend python manage.py create_tenant "Mój salon" you@example.com
```

For the Django admin, create an admin account:
`docker compose exec backend python manage.py createsuperuser`.

E-mails (password reset, invitations) are not sent to real addresses in development: Mailpit
catches them all, and you can read them and click their links at http://localhost:8025.

Compose also starts PostgreSQL 18 (host port 5433), Redis, Mailpit, a Celery worker and Celery
beat. Change host ports with `POSTGRES_PORT`, `REDIS_PORT`, `BACKEND_PORT`, `FRONTEND_PORT`,
`BOOKING_PORT` or `MAILPIT_PORT`.

The production server is described in [`docs/deploy.md`](docs/deploy.md).

### Open the app on a phone

The QR code of a consent form needs an address that the phone can reach. On a network you trust,
start the app with the address of the computer (here `192.168.1.20`):

```bash
FRONTEND_BIND=0.0.0.0 FRONTEND_URL=http://192.168.1.20:5173 \
  DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,backend,192.168.1.20 docker compose up
```

Everyone in that network can then open the development app. Without these variables it answers only
on the computer itself.

### Checks

```bash
# Backend (in Docker)
docker compose exec backend pytest
docker compose exec backend ruff check .
docker compose exec backend ruff format --check .
docker compose exec backend mypy

# Frontend (on the host)
cd frontend && npm ci
npm run lint && npm run typecheck && npm run format:check && npm test && npm run build
```

Git hooks run most of these before each commit (see `CONTRIBUTING.md`).

### API client

The frontend calls the API through TanStack Query hooks that orval generates from the OpenAPI
schema in `backend/openapi.yaml`. After changing an endpoint, update both and commit them:

```bash
docker compose exec backend python manage.py spectacular --lang en --file openapi.yaml
docker compose exec backend python manage.py spectacular --lang en --file openapi-public.yaml \
  --custom-settings online.schema.PUBLIC_SCHEMA
cd frontend && npm run api:generate
```

`openapi-public.yaml` describes only the public booking page (ADR 016). The page lives in
`frontend/booking/` with its own build, texts and API client. `npm run build` fails when it gets
too big for a phone (`booking/checkSize.mjs`).

Do not edit `frontend/src/api/generated/` or `frontend/booking/api/generated/` by hand. CI fails when either is out of date.

### Dependencies

- Backend: `cd backend && uv add <package>`, then `docker compose up -d --build`.
- Frontend: `cd frontend && npm install <package>`, then `docker compose up -d --build -V frontend`
  (`-V` refreshes the `node_modules` volume).

### Translations

The UI language is Polish. Frontend texts live in `frontend/src/i18n/locales/pl.json`
(react-i18next; keys are type-checked). Backend messages are written in English with `gettext`
and translated in `backend/locale/pl/LC_MESSAGES/django.po`. After changing messages, run on the
host (needs GNU gettext, `brew install gettext`; the Docker image does not include it):

```bash
cd backend
uv run python manage.py makemessages -l pl --ignore=.venv --settings=config.settings.test
# edit the new msgstr entries, then:
uv run python manage.py compilemessages -l pl --ignore=.venv --settings=config.settings.test
```
