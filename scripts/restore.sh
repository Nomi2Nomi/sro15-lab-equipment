#!/usr/bin/env bash
# СРО №15. Восстановление базы в отдельный контур и проверка данных.
#   ./scripts/restore.sh [файл_копии]
# Без аргумента берётся самая свежая копия.
#
# Восстановление идёт в ОТДЕЛЬНУЮ базу, а не поверх рабочей: если копия
# окажется повреждённой, рабочие данные не пострадают.
set -uo pipefail
export PATH=/usr/local/bin:$PATH
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .env

BACKUP_DIR="./backups"
RESTORE_DB="${DB_NAME}_restore"
DUMP="${1:-$(ls -1t "${BACKUP_DIR}"/${DB_NAME}_*.sql 2>/dev/null | head -1)}"

[ -n "${DUMP:-}" ] && [ -f "$DUMP" ] || { echo "Резервная копия не найдена. Сначала ./scripts/backup.sh"; exit 1; }
echo "Восстановление из: $(basename "$DUMP")"

psql_db() { docker compose exec -T db psql -U "$DB_USER" -d "$1" -tAc "$2" 2>/dev/null; }

BEFORE=$(psql_db "$DB_NAME" "SELECT COUNT(*) FROM equipment;" || echo "?")
echo "Единиц оборудования в рабочей базе: ${BEFORE}"

docker compose exec -T db dropdb -U "$DB_USER" --if-exists "$RESTORE_DB" >/dev/null 2>&1
docker compose exec -T db createdb -U "$DB_USER" "$RESTORE_DB" >/dev/null 2>&1

START=$(date +%s)
docker compose exec -T db psql -U "$DB_USER" -d "$RESTORE_DB" -q < "$DUMP" >/dev/null 2>&1
SEC=$(( $(date +%s) - START ))

AFTER=$(psql_db "$RESTORE_DB" "SELECT COUNT(*) FROM equipment;")
HIST=$(psql_db "$RESTORE_DB" "SELECT COUNT(*) FROM usage_history;")
PERS=$(psql_db "$RESTORE_DB" "SELECT COUNT(*) FROM persons;")
MD5=$(psql_db "$RESTORE_DB" "SELECT md5(string_agg(inventory_number||name||status,'|' ORDER BY id)) FROM equipment;")

echo "Восстановлено в базу ${RESTORE_DB} за ${SEC} с:"
echo "   оборудование: ${AFTER}"
echo "   ответственные лица: ${PERS}"
echo "   записи истории: ${HIST}"
echo "   контрольная сумма оборудования: ${MD5}"
