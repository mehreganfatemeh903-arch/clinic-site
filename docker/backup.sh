#!/bin/sh
set -eu

ENV_FILE="${ENV_FILE:-.env.production}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
COMPOSE_FILE="${COMPOSE_FILE:-compose.yaml}"

if [ ! -f "$ENV_FILE" ]; then
    echo "Environment file not found: $ENV_FILE" >&2
    exit 2
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET="$BACKUP_DIR/araman-$STAMP.dump"
TEMP="$TARGET.tmp"

cleanup() {
    rm -f "$TEMP"
}
trap cleanup EXIT HUP INT TERM

ENV_FILE_PATH="$ENV_FILE" docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$TEMP"

if [ ! -s "$TEMP" ]; then
    echo "Backup file is empty; refusing to publish it." >&2
    exit 1
fi

mv "$TEMP" "$TARGET"
sha256sum "$TARGET" > "$TARGET.sha256"
chmod 600 "$TARGET" "$TARGET.sha256"
echo "Backup created: $TARGET"
echo "Store this file and its checksum in encrypted off-site storage."
