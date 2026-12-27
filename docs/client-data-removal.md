# Removing a client's data (RODO)

A client can ask the salon to delete her data or to give her a copy. The salon has one month to
answer. Both are in the menu of the client card. What is removed and what stays:
`DECISIONS.md`, "Clients". Signed forms and treatment records also have a retention time:
`DECISIONS.md`, "Consent forms and treatment records".

## Backups

A backup made before the removal still holds her data, so:

- Backups older than 30 days are deleted (`deploy/backup/backup.sh`).
- After a backup is restored, the removals made since that backup are repeated **before anyone
  uses the app**. The same goes for forms and records deleted after their retention time.

## Repeating the removals after a restore

1. **Before the restore**, if the old database still works, save the list of removals. It has ids
   and dates only, no personal data:

   ```bash
   docker compose exec -T backend python manage.py client_removals export > removals.jsonl
   ```

   The file also has a line for each deletion of forms and records, with their ids.

   If the old database is lost, take the ids from the server log ("Client data removed: tenant 1,
   clients [5, 8]") and the request dates from the clients' letters or e-mails, and write the file
   by hand, one line per client:

   ```json
   {"tenant": 1, "client": 5, "requested_on": "2027-01-10", "removed_at": "2027-01-12T09:30:00+01:00"}
   ```

   The deleted forms and records are in the log too ("Health data deleted: tenant 1, client 5,
   forms [12], records [7, 9]"):

   ```json
   {"tenant": 1, "client": 5, "forms": [12], "records": [7, 9], "erased_at": "2027-01-12T09:30:00+01:00"}
   ```

2. Restore the backup and run the migrations (`docs/deploy.md`, "Restore"). Leave the app stopped.
3. Repeat the removals:

   ```bash
   docker compose run --rm -v ./removals.jsonl:/tmp/removals.jsonl:ro migrate \
     python manage.py client_removals repeat /tmp/removals.jsonl
   ```

   This also deletes the files of the forms, if the backup brought them back. A form of a removed
   client that is still inside its time is sealed again.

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
