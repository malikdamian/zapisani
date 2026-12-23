# Removing a client's data (RODO)

A client can ask the salon to delete her data or to give her a copy. The salon has one month to
answer. Both are in the menu of the client card. What is removed and what stays:
`DECISIONS.md`, "Clients".

## Backups

A backup made before the removal still holds her data, so:

- Backups older than 30 days are deleted (part of the server setup, #9).
- After a backup is restored, the removals made since that backup are repeated **before anyone
  uses the app**.

## Repeating the removals after a restore

1. **Before the restore**, if the old database still works, save the list of removals. It has ids
   and dates only, no personal data:

   ```bash
   docker compose exec -T backend python manage.py client_removals export > removals.jsonl
   ```

   If the old database is lost, take the ids from the server log ("Client data removed: tenant 1,
   clients [5, 8]") and the request dates from the clients' letters or e-mails, and write the file
   by hand, one line per client:

   ```json
   {"tenant": 1, "client": 5, "requested_on": "2027-01-10", "removed_at": "2027-01-12T09:30:00+01:00"}
   ```

2. Restore the backup and run the migrations.
3. Repeat the removals:

   ```bash
   docker compose cp removals.jsonl backend:/tmp/removals.jsonl
   docker compose exec -T backend python manage.py client_removals repeat /tmp/removals.jsonl
   ```

   Clients already removed are left as they are, so the command can run twice. It ends with an
   error that lists the clients it could not remove. "Client 5 is not in this database" means the
   client was added after the backup, so there is nothing to remove.
4. In the calendar, cancel the visits of "Klientka usunięta" that the old backup brought back as
   planned.

## Limits

- The hash that stops a second import uses `DJANGO_SECRET_KEY`. When the key changes, keep the old
  one in `SECRET_KEY_FALLBACKS`.
- An import row without a Beautymanago code cannot be recognised as a removed client. The same goes
  for her name in "Polecona przez" of another client: delete it from the file first.
