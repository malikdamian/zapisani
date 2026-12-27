# The same major version as the database: pg_dump refuses a newer server.
FROM postgres:18-alpine

RUN apk add --no-cache restic
COPY backup.sh restore.sh /usr/local/bin/
# 01:30 UTC is 2:30 or 3:30 at night in Poland.
RUN echo '30 1 * * * backup.sh > /proc/1/fd/1 2>&1' > /etc/crontabs/root

ENTRYPOINT []
CMD ["crond", "-f"]
