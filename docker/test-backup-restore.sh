#!/bin/sh
set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT HUP INT TERM

mkdir -p "$TMP/bin" "$TMP/backups"
ENV_FILE="$ROOT/.env.production.example"
COMPOSE_FILE="$ROOT/compose.yaml"
DOCKER_CALL_LOG="$TMP/docker-calls.log"

cat > "$TMP/bin/docker" <<'FAKE_DOCKER'
#!/bin/sh
printf '%s|%s\n' "${ENV_FILE_PATH:-}" "$*" >> "$FAKE_DOCKER_LOG"
case "$*" in
    *pg_dump*) printf 'fake-postgres-backup-payload\n' ;;
esac
FAKE_DOCKER
chmod 700 "$TMP/bin/docker"

export PATH="$TMP/bin:$PATH"
export FAKE_DOCKER_LOG="$DOCKER_CALL_LOG"

ENV_FILE="$ENV_FILE" COMPOSE_FILE="$COMPOSE_FILE" BACKUP_DIR="$TMP/backups" \
    sh "$ROOT/docker/backup.sh"

BACKUP_FILE="$(find "$TMP/backups" -maxdepth 1 -type f -name 'araman-*.dump' -print -quit)"
[ -n "$BACKUP_FILE" ]
[ -s "$BACKUP_FILE" ]
sha256sum -c "$BACKUP_FILE.sha256"

ENV_FILE="$ENV_FILE" COMPOSE_FILE="$COMPOSE_FILE" \
    sh "$ROOT/docker/restore-to-new-db.sh" "$BACKUP_FILE"

[ "$(wc -l < "$DOCKER_CALL_LOG" | tr -d ' ')" -eq 3 ]
[ "$(grep -F -c "$ENV_FILE|" "$DOCKER_CALL_LOG")" -eq 3 ]
grep -Fq "pg_dump" "$DOCKER_CALL_LOG"
grep -Fq "createdb" "$DOCKER_CALL_LOG"
grep -Fq "pg_restore" "$DOCKER_CALL_LOG"

echo "Backup/restore command wiring passed with a fake Docker CLI; no real database was touched."
