#!/bin/sh
set -eu

ENV_FILE="${ENV_FILE:-.env.production}"
COMPOSE_FILE="${COMPOSE_FILE:-compose.yaml}"
BACKUP_FILE="${1:-}"

if [ -z "$BACKUP_FILE" ] || [ ! -s "$BACKUP_FILE" ]; then
    echo "Usage: sh docker/restore-to-new-db.sh path/to/backup.dump" >&2
    exit 2
fi
if [ ! -f "$ENV_FILE" ]; then
    echo "Environment file not found: $ENV_FILE" >&2
    exit 2
fi

RESTORE_DB="araman_restore_$(date -u +%Y%m%d%H%M%S)"

ENV_FILE_PATH="$ENV_FILE" docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    sh -c 'createdb -U "$POSTGRES_USER" "$1"' sh "$RESTORE_DB"

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
ENV_FILE_PATH="$ENV_FILE"     sh -c 'pg_restore -U "$POSTGRES_USER" -d "$1" --no-owner --no-acl' sh "$RESTORE_DB" < "$BACKUP_FILE"

echo "Backup restored into a separate database: $RESTORE_DB"
echo "The active production database was not overwritten."
echo "Validate the restored database before planning any controlled cutover."
