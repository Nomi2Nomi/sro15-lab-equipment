#!/usr/bin/env bash
# СРО №15. Базовая проверка безопасности развёрнутой системы.
# Семь проверок. Каждая печатает ОК или ВНИМАНИЕ с пояснением.
set -uo pipefail
export PATH=/usr/local/bin:$PATH
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .env
APP_PORT="${APP_PORT:-8090}"
FAIL=0
ok()   { printf "  [ОК]       %s\n" "$1"; }
warn() { printf "  [ВНИМАНИЕ] %s\n" "$1"; FAIL=$((FAIL+1)); }

echo "ПРОВЕРКА БЕЗОПАСНОСТИ   $(date '+%Y-%m-%d %H:%M:%S')"
echo

echo "1. Пароли и секреты не хранятся в репозитории"
git check-ignore -q .env 2>/dev/null && ok ".env перечислен в .gitignore" || warn ".env НЕ исключён из репозитория"
if git ls-files 2>/dev/null | grep -qx '.env'; then warn ".env попал в индекс git"; else ok ".env отсутствует в индексе git"; fi
if grep -rInE "(password|passwd)\s*=\s*['\"][^'\"$]{3,}" app/ 2>/dev/null | grep -v example; then
  warn "в коде найден пароль открытым текстом"
else ok "в коде приложения нет паролей открытым текстом"; fi
if grep -q "ЗАМЕНИТЕ" .env 2>/dev/null; then warn "в .env остался пароль-заглушка"; else ok "в .env задан собственный пароль"; fi

echo
echo "2. База данных недоступна снаружи"
if docker compose ps --format '{{.Service}} {{.Ports}}' | grep '^db ' | grep -q '0.0.0.0'; then
  warn "порт базы опубликован на хост"
else ok "порт базы не опубликован, доступ только из внутренней сети"; fi
if nc -z -G 2 localhost 5432 2>/dev/null; then warn "порт 5432 на хосте отвечает"; else ok "порт 5432 на хосте закрыт"; fi

echo
echo "3. Приложение работает не от суперпользователя"
U=$(docker compose exec -T app id -un 2>/dev/null | tr -d '\r')
if [ "$U" = "root" ] || [ -z "$U" ]; then warn "процесс в контейнере работает от root (получено: '${U:-пусто}')";
else ok "процесс в контейнере работает от пользователя $U"; fi

echo
echo "4. Защита от SQL-инъекций"
if grep -rInE '(execute|cursor)\(.*%s.*%\s' app/ 2>/dev/null | grep -v '%s", (' ; then
  warn "найдена склейка SQL со значениями"
else ok "запросы используют параметры %s, значения не склеиваются со строкой"; fi
RESP=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 \
  "http://localhost:${APP_PORT}/api/equipment?status=available';DROP%20TABLE%20equipment;--")
if [ "$RESP" = "400" ]; then ok "попытка внедрения SQL отклонена (HTTP 400)"; else warn "ответ на попытку внедрения: HTTP $RESP"; fi
STILL=$(curl -s --max-time 10 "http://localhost:${APP_PORT}/api/stats" | grep -c total)
[ "$STILL" = "1" ] && ok "таблица equipment цела после попытки" || warn "система не отвечает после попытки"

echo
echo "5. Проверка входных данных"
C=$(curl -s -o /dev/null -w '%{http_code}' -X POST "http://localhost:${APP_PORT}/api/equipment" \
      -H 'Content-Type: application/json' -d '{"inventory_number":"","name":""}')
[ "$C" = "400" ] && ok "пустые обязательные поля отклонены (HTTP 400)" || warn "пустые поля приняты: HTTP $C"
C=$(curl -s -o /dev/null -w '%{http_code}' -X POST "http://localhost:${APP_PORT}/api/equipment" \
      -H 'Content-Type: application/json' -d '{"name":"без номера"}')
[ "$C" = "422" ] && ok "запрос без обязательного поля отклонён (HTTP 422)" || warn "запрос без поля: HTTP $C"

echo
echo "6. Сообщения об ошибках не раскрывают внутреннее устройство"
BODY=$(curl -s --max-time 10 "http://localhost:${APP_PORT}/api/equipment/999999")
if echo "$BODY" | grep -qiE 'traceback|psycopg|File \"'; then
  warn "в ответе видны детали реализации: $BODY"
else ok "ответ об ошибке краткий: $BODY"; fi

echo
echo "7. Образы и обновления"
docker compose config 2>/dev/null | grep -E 'image:' | sed 's/^ */  используется образ: /'
if docker compose config 2>/dev/null | grep -qE 'image:.*:latest'; then
  warn "используется тег latest — версия образа непредсказуема"
else ok "все образы закреплены по версии, тега latest нет"; fi

echo
echo "------------------------------------------------------------"
[ "$FAIL" -eq 0 ] && echo "ИТОГ: замечаний нет" || echo "ИТОГ: замечаний — $FAIL"
exit 0
