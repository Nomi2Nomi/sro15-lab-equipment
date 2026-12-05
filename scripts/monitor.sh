#!/usr/bin/env bash
# СРО №15. Анализ состояния системы и журналов.
#   ./scripts/monitor.sh [сколько_строк_журнала]
#
# Отчёт состоит из четырёх частей: состояние контейнеров, потребление ресурсов,
# разбор журнала обращений и сводка предметной области.
set -uo pipefail
export PATH=/usr/local/bin:$PATH
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .env
LINES="${1:-500}"
APP_PORT="${APP_PORT:-8090}"

line() { printf '%s\n' "------------------------------------------------------------"; }

echo "ОТЧЁТ О СОСТОЯНИИ СИСТЕМЫ   $(date '+%Y-%m-%d %H:%M:%S')"
line
echo "1. СОСТОЯНИЕ КОНТЕЙНЕРОВ"
docker compose ps --format "table {{.Name}}\t{{.Service}}\t{{.Status}}\t{{.Ports}}"

line
echo "2. ПОТРЕБЛЕНИЕ РЕСУРСОВ"
docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}" \
  $(docker compose ps -q) 2>/dev/null

line
echo "3. ПРОВЕРКИ РАБОТОСПОСОБНОСТИ"
printf "   приложение  : HTTP %s\n" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://localhost:${APP_PORT}/api/health")"
printf "   база данных : HTTP %s\n" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "http://localhost:${APP_PORT}/api/db-health")"
for s in app db; do
  ST=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}нет проверки{{end}}' \
        "$(docker compose ps -q $s)" 2>/dev/null)
  RC=$(docker inspect --format '{{.RestartCount}}' "$(docker compose ps -q $s)" 2>/dev/null)
  printf "   контейнер %-3s: healthcheck=%s, перезапусков=%s\n" "$s" "${ST:-?}" "${RC:-?}"
done

line
echo "4. РАЗБОР ЖУРНАЛА ОБРАЩЕНИЙ (последние ${LINES} строк)"
LOG=$(docker compose logs app --tail "$LINES" --no-color 2>/dev/null)
TOTAL=$(echo "$LOG" | grep -c 'HTTP/1.1' || true)
echo "   всего обращений: ${TOTAL}"
echo "   по кодам ответа:"
echo "$LOG" | grep -o 'HTTP/1.1" [0-9]\{3\}' | awk '{print $2}' | sort | uniq -c | sort -rn \
  | awk '{printf "      %s — %s раз\n", $2, $1}'
ERRORS=$(echo "$LOG" | grep -o 'HTTP/1.1" [45][0-9][0-9]' | wc -l | tr -d ' ')
echo "   ошибок (коды 4xx и 5xx): ${ERRORS}"
if [ "${TOTAL:-0}" -gt 0 ]; then
  awk -v e="$ERRORS" -v t="$TOTAL" 'BEGIN{printf "   доля ошибок: %.1f%%\n", (e/t)*100}'
fi
echo "   самые частые адреса:"
echo "$LOG" | grep -o '"[A-Z]\+ /[^ ]*' | sed 's/"//' | sort | uniq -c | sort -rn | head -5 \
  | awk '{printf "      %s %s — %s раз\n", $2, $3, $1}'
echo "   записи уровня ERROR/Traceback:"
CRIT=$(echo "$LOG" | grep -ciE 'error|traceback|exception' || true)
echo "      найдено строк: ${CRIT}"

line
echo "5. ЖУРНАЛ БАЗЫ ДАННЫХ: предупреждения и ошибки"
docker compose logs db --tail "$LINES" --no-color 2>/dev/null \
  | grep -iE 'error|fatal|warning' | tail -5 || echo "   не обнаружено"

line
echo "6. СВОДКА ПРЕДМЕТНОЙ ОБЛАСТИ"
curl -s --max-time 10 "http://localhost:${APP_PORT}/api/stats" | sed 's/^/   /'; echo
docker compose exec -T db psql -U "$DB_USER" -d "$DB_NAME" 2>/dev/null -c \
"SELECT e.inventory_number AS инв_номер, e.name AS наименование, p.full_name AS у_кого,
        to_char(h.issued_at,'DD.MM HH24:MI') AS выдано
   FROM usage_history h
   JOIN equipment e ON e.id=h.equipment_id
   JOIN persons p ON p.id=h.person_id
  WHERE h.returned_at IS NULL
  ORDER BY h.issued_at;" | sed 's/^/   /'

line
echo "7. РЕЗЕРВНЫЕ КОПИИ"
if [ -d backups ] && ls backups/*.sql >/dev/null 2>&1; then
  echo "   копий: $(ls -1 backups/*.sql | wc -l | tr -d ' ')"
  echo "   последняя: $(ls -1t backups/*.sql | head -1 | xargs basename) ($(ls -1t backups/*.sql | head -1 | xargs wc -c | awk '{print $1}') байт)"
  AGE=$(( ( $(date +%s) - $(stat -f %m "$(ls -1t backups/*.sql | head -1)" 2>/dev/null || echo 0) ) / 3600 ))
  echo "   возраст последней копии: ${AGE} ч"
  [ "$AGE" -gt 24 ] && echo "   ВНИМАНИЕ: копия старше суток, требуется новая"
else
  echo "   ВНИМАНИЕ: резервных копий нет"
fi
line
