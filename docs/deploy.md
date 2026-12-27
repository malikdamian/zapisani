# The production server

One Hetzner server runs everything with Docker Compose (ADR 004): Caddy (HTTPS, both frontends),
the backend, Celery, PostgreSQL, Redis and the backups. The files:

| File | What it is |
| --- | --- |
| `docker-compose.prod.yml` | the services |
| `frontend/Caddyfile` | the two hosts, HTTPS and security headers |
| `deploy/env.example` | the list of settings and secrets; the real ones are in `.env` on the server only |
| `deploy/deploy.sh` | puts the newest `main` on the server |
| `deploy/backup/` | the daily backup and the restore |

## What you need first

- A domain with two subdomains, one for the staff (`app.`) and one for clients (`umow.`).
- A Hetzner Cloud account and a CX23 server with Ubuntu 24.04, in the EU, with your SSH key.
- An S3 bucket in the EU for the backups. Not in the same Hetzner account: if that is lost, the
  server and the backups would go together. No object lock or old versions kept in the bucket, or
  removed clients stay in it longer than 30 days.
- Brevo with the domain confirmed (SPF, DKIM), for e-mails.
- SMSAPI (ADR 005) and Cloudflare Turnstile (ADR 017). The app works without them, but sends no SMS
  and no booking codes.
- Sentry with its data in the EU region, for error reports. Optional.

Hetzner, Brevo, SMSAPI, Cloudflare, Sentry and the storage provider hold personal data of clients, so each
needs a data processing agreement.

## First installation

1. Hetzner firewall: let in only TCP 22, 80 and 443 and UDP 443. Docker opens its ports past `ufw`,
   so a firewall on the server itself does not protect them.
2. DNS: an A record of both subdomains with the server's IPv4 address. No AAAA record: through
   Docker every IPv6 visitor would come from the same address, and one person's wrong passwords
   would lock the login for all of them. In Cloudflare use "DNS only": with its proxy on, Caddy
   would see Cloudflare's address instead of the visitor's.
3. On the server, [install Docker](https://docs.docker.com/engine/install/ubuntu/) and add swap,
   because building the frontend needs memory while the app is running:

   ```bash
   fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
   echo '/swapfile none swap sw 0 0' >> /etc/fstab
   ```

4. Get the code and fill in the settings:

   ```bash
   git clone https://github.com/malikdamian/zapisani.git /opt/zapisani && cd /opt/zapisani
   cp deploy/env.example .env && chmod 600 .env && nano .env
   ```

   Save `RESTIC_PASSWORD` and `DJANGO_SECRET_KEY` in a password manager too. Without the first no
   backup can be opened. Without the second the app no longer recognises removed clients in an
   import.
5. Start it with `deploy/deploy.sh`. Caddy gets the certificates in about a minute.
6. Create the business and open the printed link to set the owner's password:

   ```bash
   docker compose exec backend python manage.py create_tenant "Mój salon" owner@example.com
   ```

7. Check that:
   - `https://app.<domain>/api/health/` answers "ok" and the booking page opens on its own address;
   - after one login with a wrong password, this command shows **your** address, not one that starts
     with `172.`: `docker compose exec redis redis-cli -n 1 --scan --pattern '*login-fail-ip*'`;
   - `docker compose run --rm backup restic snapshots` lists the first backup;
   - a restore works (below). Do this before real data comes in.

## A new version

```bash
/opt/zapisani/deploy/deploy.sh
```

It downloads `main`, builds the images, makes a backup, runs the migrations and restarts what
changed. The app is away for a few seconds. When a step fails, the script stops there; before the
last step the old version is still running.

To go back, revert the change on `main` and deploy again. A migration that has already run stays.

## Daily work

- Logs: `docker compose logs --tail 100 backend` (also `worker`, `beat`, `web`, `backup`).
  They are in the system journal, so they stay after a deploy:
  `journalctl CONTAINER_NAME=zapisani-prod-backend-1 --since "3 days ago"`.
- With `SMS_PROVIDER=console` the messages, with names and numbers, are written to the log. Do not
  use it with real clients.
- The Django admin is not reachable from the internet: its login has no limit of wrong passwords.
- The API documentation (`/api/docs/`, `/api/schema/`) exists only in development.
- Changed something in `.env`? `docker compose up -d`.

## Error reports

Unexpected errors go to Sentry: the kind of error, the place in the code, the route or the task, and
the version. Request data, variables, accounts and the log are never sent, e-mail addresses and long
numbers in an error's text are masked, and the text of a database error is left out, because it quotes
the row. From the browser the page goes without ids and without what follows `?` or `#`.
`backend/core/error_reports.py` and `frontend/src/lib/sentry.ts` list what may go; a new field there
needs a thought about clients' health data. A name inside the text of another error cannot be recognised.

In the Sentry project also switch on "Prevent Storing of IP Addresses" (Security & Privacy).

## Backups

Every night at 01:30 UTC the `backup` container sends the database and the uploaded files to the
bucket, encrypted (restic). Backups older than 30 days are deleted. Set `BACKUP_PING_URL` (for example
from healthchecks.io), or nobody will notice that they have stopped.

```bash
docker compose run --rm backup backup.sh         # a backup now
docker compose run --rm backup restic snapshots  # the list
```

### Restore

What was saved after the backup is lost: everything since the night before, in the worst case.

1. If the old database still works, save the list of removed clients:

   ```bash
   docker compose exec -T backend python manage.py client_removals export > removals.jsonl
   ```

   If not, see `docs/client-data-removal.md`.
2. Stop the app, so that nobody can use it:

   ```bash
   docker compose stop web backend worker beat
   ```

   On a new server do steps 1–4 of the installation instead, with the **same** `.env`, and then
   `docker compose build`.
3. Restore the newest backup (for an older one add `restore.sh <id>` to the first command):

   ```bash
   docker compose run --rm restore
   docker compose run --rm migrate
   ```

4. Repeat the removals:

   ```bash
   docker compose run --rm -v ./removals.jsonl:/tmp/removals.jsonl:ro migrate \
     python manage.py client_removals repeat /tmp/removals.jsonl
   ```

5. Start the app with `docker compose up -d` and check it. The outbox does not know what was sent
   after the backup, so some reminders and e-mails can go out a second time.
6. The database from before the restore is kept as `zapisani_before_<time>`. Delete it when all is
   well; it still has the data of removed clients:

   ```bash
   docker compose exec db dropdb -U zapisani zapisani_before_<time>
   ```

Tested on 2026-12-27 on a developer's computer, with a copy of the development data: clients, visits,
sales and an uploaded file came back. **Not tested yet on the server with the real bucket.** Write the
date here when it is, and repeat it every few months.
