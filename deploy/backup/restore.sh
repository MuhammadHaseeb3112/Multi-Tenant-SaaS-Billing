#!/bin/sh
# Restore a backup made by backup.sh.
#
#   restore.sh --list                     list off-server backups
#   restore.sh latest --into restore_test  newest backup into a NEW database
#   restore.sh daily/saas-billing-20261212-023000.dump --into restore_test
#   restore.sh latest --replace --yes      over the live database (!)
#
# --into NAME   creates database NAME and restores there (safe: use it to
#               test backups, or to copy rows back by hand).
# --replace     drops and recreates every object in $PGDATABASE. Stop the
#               web, celery and celery-beat containers first.
# A path that exists locally (e.g. /backups/x.dump) is used as is;
# otherwise it is downloaded from the off-server bucket.
set -eu

# Remotes come only from RCLONE_CONFIG_* variables (no config file).
export RCLONE_CONFIG="${RCLONE_CONFIG:-/dev/null}"

log() { echo "[restore] $*"; }

remote="offsite:${BACKUP_BUCKET:-}"
source=""
target=""
replace=false
assume_yes=false

while [ $# -gt 0 ]; do
    case "$1" in
        --list)
            rclone lsl "$remote" --include "*.dump" | sort -k2,3
            exit 0 ;;
        --into) target="$2"; shift ;;
        --replace) replace=true ;;
        --yes) assume_yes=true ;;
        *) source="$1" ;;
    esac
    shift
done

if [ -z "$source" ]; then
    echo "usage: restore.sh <latest|daily/FILE|weekly/FILE|/local/file.dump> (--into NEW_DB | --replace)" >&2
    exit 2
fi

if [ -z "$target" ] && [ "$replace" = false ]; then
    echo "Choose --into NEW_DB (safe) or --replace (overwrites $PGDATABASE)." >&2
    exit 2
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -f "$source" ]; then
    file="$source"
else
    if [ "$source" = "latest" ]; then
        source="daily/$(rclone lsf "$remote/daily" --include "*.dump" | sort | tail -n 1)"
        [ "$source" = "daily/" ] && { log "no backups found in $remote/daily"; exit 1; }
    fi
    log "downloading $remote/$source"
    file="$work/$(basename "$source")"
    rclone copyto "$remote/$source" "$file"
fi

pg_restore --list "$file" > /dev/null
log "backup file OK: $file"

if [ "$replace" = true ]; then
    if [ "$assume_yes" != true ]; then
        printf 'This REPLACES all data in database "%s". Type the database name to continue: ' "$PGDATABASE"
        read -r answer
        [ "$answer" = "$PGDATABASE" ] || { log "cancelled"; exit 1; }
    fi
    target="$PGDATABASE"
    log "restoring over $target"
    pg_restore --clean --if-exists --no-owner --no-privileges \
        --single-transaction --dbname="$target" "$file"
else
    log "creating database $target"
    createdb "$target"
    pg_restore --no-owner --no-privileges --single-transaction \
        --dbname="$target" "$file"
fi

# Quick sanity check: row counts of the main tables.
psql --dbname="$target" -At -c "
    SELECT 'organizations', count(*) FROM tenants_organization
    UNION ALL SELECT 'users', count(*) FROM accounts_user
    UNION ALL SELECT 'invoices', count(*) FROM invoices_invoice
    UNION ALL SELECT 'payments', count(*) FROM invoices_payment;" \
    | sed 's/|/: /; s/^/[restore]   /'

log "restore into $target finished"
