# ADR 004: Hosting on Hetzner with Docker Compose

Status: accepted (2026-12-04)

## Context
Low budget, one salon, EU data residency (GDPR).

## Decision
One Hetzner CX23 VPS (~35 PLN/month) running Docker Compose (app, Postgres, Redis, Caddy) with daily off-site database backups.

## Consequences
Containers keep a later move to AWS straightforward. The setup, deploys, backups and the restore are
described in `docs/deploy.md`.
