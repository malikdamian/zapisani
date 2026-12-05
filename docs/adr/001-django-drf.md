# ADR 001: Django + DRF for the backend

Status: accepted (2026-12-04, versions updated 2026-12-05)

## Context
Solo developer, Stage 0 must be live in about 8 weeks; the app is CRUD-heavy with permissions, reports and import/export. Expected scale is up to ~2,000 users.

## Decision
Use Django 6.1 on Python 3.14 with Django REST Framework, and PostgreSQL 18. FastAPI and Django Ninja were considered.

Python 3.15 and PostgreSQL 19 are not used yet: they are too new for library support and for a production start in January 2027.

## Consequences
- Admin, auth, permissions, migrations and import/export come built in.
- Django 6.1 gets security fixes until about December 2027. Upgrade to Django 6.2 LTS (expected April 2027) after Stage 0.
- Background jobs and scheduled reminders use Celery + celery-beat, not Django's built-in tasks framework (it has no production worker or scheduling in core).
