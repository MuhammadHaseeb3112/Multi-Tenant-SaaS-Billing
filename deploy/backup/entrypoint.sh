#!/bin/sh
# Run backup.sh every day at BACKUP_TIME (HH:MM, container time zone TZ).
set -eu

BACKUP_TIME="${BACKUP_TIME:-02:30}"
hour="${BACKUP_TIME%%:*}"
minute="${BACKUP_TIME##*:}"

# busybox crond: output goes to the container log (docker compose logs backup).
echo "$minute $hour * * * /usr/local/bin/backup.sh >> /proc/1/fd/1 2>&1" > /etc/crontabs/root
echo "Backups scheduled daily at $BACKUP_TIME (${TZ:-UTC})."

exec crond -f -l 8
