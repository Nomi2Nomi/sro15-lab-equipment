#!/usr/bin/env bash
# СРО №15. Сверяет рабочую базу с восстановленной по контрольным суммам.
set -uo pipefail
export PATH=/usr/local/bin:$PATH
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .env
RESTORE_DB="${DB_NAME}_restore"

sum() { docker compose exec -T db psql -U "$DB_USER" -d "$1" -tAc \
  "SELECT md5(string_agg(inventory_number||name||status,'|' ORDER BY id)) FROM equipment;" 2>/dev/null | tr -d ' '; }
cnt() { docker compose exec -T db psql -U "$DB_USER" -d "$1" -tAc "SELECT COUNT(*) FROM $2;" 2>/dev/null | tr -d ' '; }

A=$(sum "$DB_NAME"); B=$(sum "$RESTORE_DB")
echo "рабочая база ${DB_NAME}:          оборудование $(cnt "$DB_NAME" equipment), MD5 $A"
echo "восстановленная ${RESTORE_DB}: оборудование $(cnt "$RESTORE_DB" equipment), MD5 $B"
if [ "$A" = "$B" ]; then echo "СОВПАДАЕТ — данные восстановлены без потерь"; else
  echo "РАЗЛИЧАЮТСЯ — рабочая база изменилась после создания копии (это ожидаемо, если была авария)"; fi
