# ADR 005: SMSAPI behind a provider interface

Status: accepted (2026-12-04)

## Context
Reminders, post-visit messages and promotions by SMS in Poland.

## Decision
Use SMSAPI (Polish provider, prepaid, sender name) through an SmsProvider interface.

## Consequences
Another provider, such as an Android SIM gateway for reminders, can be added without changing business logic.
