# ADR 002: Multi-tenancy with a tenant column

Status: accepted (2026-12-04)

## Context
One salon today, SaaS for many businesses later.

## Decision
Single database; every business table has a tenant FK; filtering in base managers and view mixins. Postgres Row Level Security may be added in the SaaS phase. Schema-per-tenant (django-tenants) rejected as too complex for this scale.

## Consequences
Every query and test must respect tenant isolation.
