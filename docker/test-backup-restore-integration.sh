#!/bin/sh
set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
PROJECT="araman-backup-restore-test-$$"
ENV_FILE="$TMP/.env"
COMPOSE_FILE="$ROOT/compose.yaml"

cleanup() {
    COMPOSE_PROJECT_NAME="$PROJECT" docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" down -v --remove-orphans >/dev/null 2>&1 || true
    rm -rf "$TMP"
}
trap cleanup EXIT HUP INT TERM

cp "$ROOT/.env.production.example" "$ENV_FILE"
# This disposable password is used only by the isolated CI database container.
sed -i 's/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef/' "$ENV_FILE"
printf '\nCOMPOSE_PROJECT_NAME=%s\n' "$PROJECT" >> "$ENV_FILE"
export COMPOSE_PROJECT_NAME="$PROJECT"
export ENV_FILE_PATH="$ENV_FILE"

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d db

attempt=0
until docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db pg_isready -U araman -d araman >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
        docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" logs db >&2
        echo "Disposable PostgreSQL did not become ready." >&2
        exit 1
    fi
    sleep 2
done

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    psql -v ON_ERROR_STOP=1 -U araman -d araman \
    -c 'CREATE TABLE araman_backup_probe (id integer PRIMARY KEY, payload text NOT NULL)' \
    -c "INSERT INTO araman_backup_probe (id, payload) VALUES (1, 'restore-verification-ok')"

ENV_FILE="$ENV_FILE" COMPOSE_FILE="$COMPOSE_FILE" BACKUP_DIR="$TMP/backups" \
    sh "$ROOT/docker/backup.sh"

BACKUP_FILE="$(find "$TMP/backups" -maxdepth 1 -type f -name 'araman-*.dump' -print -quit)"
[ -n "$BACKUP_FILE" ]
sha256sum -c "$BACKUP_FILE.sha256"

ENV_FILE="$ENV_FILE" COMPOSE_FILE="$COMPOSE_FILE" \
    sh "$ROOT/docker/restore-to-new-db.sh" "$BACKUP_FILE"

RESTORE_DB="$(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    psql -At -U araman -d postgres \
    -c "SELECT datname FROM pg_database WHERE datname LIKE 'araman_restore_%' ORDER BY datname DESC LIMIT 1" | tr -d '\r')"
[ -n "$RESTORE_DB" ]

ACTIVE_VALUE="$(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    psql -At -U araman -d araman -c 'SELECT payload FROM araman_backup_probe WHERE id = 1' | tr -d '\r')"
RESTORED_VALUE="$(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T db \
    psql -At -U araman -d "$RESTORE_DB" -c 'SELECT payload FROM araman_backup_probe WHERE id = 1' | tr -d '\r')"

[ "$ACTIVE_VALUE" = "restore-verification-ok" ]
[ "$RESTORED_VALUE" = "restore-verification-ok" ]

echo "Real PostgreSQL backup/restore integration passed; restored into $RESTORE_DB and the active database remained intact."
