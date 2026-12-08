# ADR 006: Uploaded files on the server's disk, served by the API

Status: accepted (2026-12-08)

## Context
Expenses get invoices as PDF files or phone photos (up to 10 MB each). They are financial data:
only people with `view_finance` in the same business may see them. One salon adds a few GB a
year at most; the budget is small.

## Decision
- Files are stored on the server's disk (`MEDIA_ROOT`, a Docker volume in production) through
  Django's storage API, under random names in `tenants/<id>/...`.
- There is no `MEDIA_URL`: nothing serves the folder directly. The API sends a file after the
  usual permission and tenant checks.
- The type is read from the file's first bytes; only PDF, JPEG, PNG and WebP are accepted.
- Removing an attachment hides it; the file stays (no hard deletes).
- The daily off-site backups (#9) include the volume.

## Consequences
No extra cost. Moving to S3-compatible storage (e.g. Hetzner Object Storage) when there are
more businesses is a `STORAGES` setting (django-storages) plus copying the files. Large files
pass through the app server, which is fine for this volume.
