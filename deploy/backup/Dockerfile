# Nightly PostgreSQL backups to off-server object storage (see README.md).
# Same major version as the database image, so pg_dump matches the server.
FROM postgres:16-alpine

RUN apk add --no-cache rclone tzdata curl

COPY backup.sh restore.sh entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/restore.sh /usr/local/bin/entrypoint.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
