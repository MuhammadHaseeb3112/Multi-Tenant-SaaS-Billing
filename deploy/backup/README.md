# Database backups

The `backup` service (deploy/compose.prod.yml) dumps PostgreSQL every night
and copies the dump **off the server** to S3-compatible object storage
(Oracle Object Storage works; so do AWS S3, Backblaze B2, Cloudflare R2).

| What | Where | Kept |
| --- | --- | --- |
| every nightly dump | `daily/` | 7 days |
| the Sunday dump | `weekly/` | 4 weeks |
| local copy | `backup_data` volume | 2 days |

Each dump is `pg_dump --format=custom` (compressed) and is checked with
`pg_restore --list` before it is uploaded.

## 1. Set up Oracle Object Storage (free tier: 20 GB)

1. OCI console → **Storage → Buckets → Create bucket**, name `saas-billing-backups`
   (Standard tier, private).
2. Profile → **My profile → Customer secret keys → Generate secret key**.
   Copy the secret now (it is shown once) and the **Access key**.
3. Note your **namespace** (Tenancy details) and **region** (e.g. `me-dubai-1`).
4. In `deploy/.env.prod` add:

```
BACKUP_BUCKET=saas-billing-backups
RCLONE_CONFIG_OFFSITE_TYPE=s3
RCLONE_CONFIG_OFFSITE_PROVIDER=Other
RCLONE_CONFIG_OFFSITE_ACCESS_KEY_ID=<access key>
RCLONE_CONFIG_OFFSITE_SECRET_ACCESS_KEY=<secret key>
RCLONE_CONFIG_OFFSITE_REGION=me-dubai-1
RCLONE_CONFIG_OFFSITE_ENDPOINT=https://<namespace>.compat.objectstorage.me-dubai-1.oraclecloud.com
RCLONE_CONFIG_OFFSITE_NO_CHECK_BUCKET=true
# optional: daily time (server TZ below) and a dead-man's switch
BACKUP_TIME=02:30
BACKUP_TZ=Asia/Karachi
BACKUP_HEARTBEAT_URL=https://hc-ping.com/<uuid>
```

`BACKUP_HEARTBEAT_URL` (e.g. a free healthchecks.io check, period 1 day)
emails you when a night's backup does **not** arrive.

5. Restart the service: `docker compose -f deploy/compose.prod.yml -f deploy/compose.shared-caddy.yml --env-file deploy/.env.prod up -d backup`

## 2. Run a backup now / check it

```
C="docker compose -f deploy/compose.prod.yml -f deploy/compose.shared-caddy.yml --env-file deploy/.env.prod"
$C exec backup backup.sh          # one backup now
$C exec backup restore.sh --list  # what is stored off-server
$C logs backup                    # nightly runs
```

## 3. Restore

**Test a backup (safe, do this monthly):** restore into a new database and
look at the row counts it prints.

```
$C exec backup restore.sh latest --into restore_check
$C exec postgres dropdb -U "$DB_USER" restore_check   # clean up
```

**Recover the live database** (replaces all data):

```
$C stop web celery celery-beat
$C exec backup restore.sh latest --replace            # asks you to type the DB name
#   or a specific one:  restore.sh weekly/saas-billing-20261206-023000.dump --replace
$C start web celery celery-beat
```

A dump file copied to the server can be restored the same way:
`restore.sh /backups/saas-billing-20261212-023000.dump --into restore_check`.

## How this was tested

`backup.sh` and `restore.sh` were run against a seeded database with a
local rclone remote: retention removed a 10-day-old daily and a 40-day-old
weekly copy and kept a 20-day-old weekly; `--into` restored every table with
identical row counts; `--replace` brought back rows deleted after the
backup.
