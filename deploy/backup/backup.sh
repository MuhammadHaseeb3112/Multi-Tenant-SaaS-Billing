#!/bin/sh
# One PostgreSQL backup: dump, verify, upload off-server, prune old copies.
#
#   daily/   every backup, kept 7 days
#   weekly/  the Sunday backup, kept 4 weeks
#
# Needs: PGHOST PGUSER PGPASSWORD PGDATABASE (the database), and the
# off-server bucket as an rclone remote called "offsite" configured through
# RCLONE_CONFIG_OFFSITE_* variables, plus BACKUP_BUCKET (see README.md).
# Without a remote the dump is still made and kept locally, and the run
# fails so the problem is noticed.
set -eu

# Remotes come only from RCLONE_CONFIG_* variables (no config file).
export RCLONE_CONFIG="${RCLONE_CONFIG:-/dev/null}"

BACKUP_DIR="${BACKUP_DIR:-/backups}"
BACKUP_PREFIX="${BACKUP_PREFIX:-saas-billing}"
DAILY_KEEP_DAYS="${DAILY_KEEP_DAYS:-7}"
WEEKLY_KEEP_DAYS="${WEEKLY_KEEP_DAYS:-28}"
LOCAL_KEEP_DAYS="${LOCAL_KEEP_DAYS:-2}"

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] backup: $*"; }

mkdir -p "$BACKUP_DIR"
stamp="$(date -u +%Y%m%d-%H%M%S)"
file="$BACKUP_DIR/${BACKUP_PREFIX}-${stamp}.dump"

# Custom format (-Fc): compressed, and pg_restore can restore any part.
log "dumping database $PGDATABASE"
pg_dump --format=custom --compress=9 --no-owner --no-privileges \
    --file="$file.partial" "$PGDATABASE"
mv "$file.partial" "$file"

# A dump pg_restore cannot read is not a backup.
tables="$(pg_restore --list "$file" | grep -c ' TABLE DATA ' || true)"
if [ "$tables" -eq 0 ]; then
    log "ERROR: $file has no table data"
    exit 1
fi
log "dump OK: $(du -h "$file" | cut -f1), $tables tables"

# Local copies: only the last few days (the off-server copy is the backup).
find "$BACKUP_DIR" -name "${BACKUP_PREFIX}-*.dump" -mtime +"$LOCAL_KEEP_DAYS" -delete

if [ -z "${RCLONE_CONFIG_OFFSITE_TYPE:-}" ] || [ -z "${BACKUP_BUCKET:-}" ]; then
    log "ERROR: no off-server storage configured (RCLONE_CONFIG_OFFSITE_* / BACKUP_BUCKET); kept locally only"
    exit 1
fi

remote="offsite:${BACKUP_BUCKET}"

rclone copyto "$file" "$remote/daily/$(basename "$file")"
log "uploaded to $remote/daily/"

# Sunday (ISO day 7): also keep it as the weekly backup.
if [ "$(date -u +%u)" = "${WEEKLY_DAY:-7}" ]; then
    rclone copyto "$file" "$remote/weekly/$(basename "$file")"
    log "uploaded to $remote/weekly/"
fi

# Retention: 7 daily + 4 weekly.
rclone delete "$remote/daily" --min-age "${DAILY_KEEP_DAYS}d"
rclone delete "$remote/weekly" --min-age "${WEEKLY_KEEP_DAYS}d"
log "pruned: daily > ${DAILY_KEEP_DAYS}d, weekly > ${WEEKLY_KEEP_DAYS}d"

# Optional dead-man's switch (e.g. healthchecks.io): it alerts you when
# this ping stops arriving, i.e. when backups silently stop.
if [ -n "${BACKUP_HEARTBEAT_URL:-}" ]; then
    curl -fsS --max-time 10 "$BACKUP_HEARTBEAT_URL" > /dev/null || log "heartbeat ping failed"
fi

log "done"
