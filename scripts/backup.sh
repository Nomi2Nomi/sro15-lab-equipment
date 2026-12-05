#!/usr/bin/env bash
# СРО №15. Резервное копирование базы данных.
#   ./scripts/backup.sh
set -uo pipefail
export PATH=/usr/local/bin:$PATH
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .env

BACKUP_DIR="./backups"
RETENTION_DAYS=30                       # регламент: хранить копии не менее 30 дней
DATE=$(date +"%Y-%m-%d_%H-%M-%S")
# К метке времени добавлен номер процесса: иначе два запуска в одну секунду
# получили бы одинаковое имя и затёрли друг друга
FILE="${BACKUP_DIR}/${DB_NAME}_${DATE}_$$.sql"
LOG="${BACKUP_DIR}/backup.log"

mkdir -p "$BACKUP_DIR"

START=$(date +%s)
if docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" > "$FILE" 2>/dev/null; then
    SIZE=$(wc -c < "$FILE" | tr -d ' ')
    SEC=$(( $(date +%s) - START ))
    MSG="$(date '+%Y-%m-%d %H:%M:%S') УСПЕХ: $(basename "$FILE"), ${SIZE} байт, ${SEC} с"
    echo "$MSG" | tee -a "$LOG"
else
    echo "$(date '+%Y-%m-%d %H:%M:%S') ОШИБКА: дамп не создан" | tee -a "$LOG" >&2
    rm -f "$FILE"          # неполный файл не оставляем: из него нельзя восстановиться
    exit 1
fi

# Ротация: копии старше RETENTION_DAYS удаляются
DELETED=$(find "$BACKUP_DIR" -name "${DB_NAME}_*.sql" -mtime +${RETENTION_DAYS} -print -delete 2>/dev/null | wc -l | tr -d ' ')
[ "${DELETED:-0}" -gt 0 ] && echo "РОТАЦИЯ: удалено устаревших копий: $DELETED" | tee -a "$LOG"

echo "Копий в хранилище: $(ls -1 "$BACKUP_DIR"/${DB_NAME}_*.sql 2>/dev/null | wc -l | tr -d ' ')"
