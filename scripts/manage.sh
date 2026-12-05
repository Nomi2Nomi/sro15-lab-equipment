#!/usr/bin/env bash
# СРО №15. Управление инфраструктурой одной командой.
#   ./scripts/manage.sh up | down | ps | logs | stats | restart | test | fail-demo
set -uo pipefail
export PATH=/usr/local/bin:$PATH
cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker info >/dev/null 2>&1 || { echo "Docker не запущен. Откройте Docker Desktop."; exit 1; }
[ -f .env ] || { echo "Нет файла .env. Скопируйте .env.example в .env и задайте пароль."; exit 1; }

APP_PORT=$(grep -E '^APP_PORT=' .env | cut -d= -f2)
APP_PORT=${APP_PORT:-8090}

ждать() {
  for _ in $(seq 1 90); do
    curl -sf --max-time 2 "http://localhost:${APP_PORT}/api/health" >/dev/null 2>&1 && return 0
  done
  return 1
}

case "${1:-ps}" in
  up)
    docker compose up -d --build
    if ждать; then echo "Готово: http://localhost:${APP_PORT}"; else echo "Приложение не ответило"; fi
    ;;
  down)
    docker compose down
    echo "Контейнеры удалены. Том с данными сохранён (ключ -v удалил бы и его)."
    ;;
  ps)      docker compose ps ;;
  logs)    docker compose logs --tail "${2:-40}" ;;
  stats)   docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.NetIO}}" ;;
  restart) docker compose restart; ждать && echo "Перезапущено" ;;

  test)
    # Тесты работают с ОТДЕЛЬНОЙ базой ${DB_NAME}_test, а не с рабочей.
    # Фикстура перед каждым тестом выполняет TRUNCATE: направленная на рабочую
    # базу, она стёрла бы настоящие данные учёта. Проверено на практике.
    NET=$(docker network ls --format '{{.Name}}' | grep lab-net | head -1)
    source .env
    TEST_DB="${DB_NAME}_test"
    docker compose exec -T db psql -U "$DB_USER" -d "$DB_NAME" -tAc \
      "SELECT 1 FROM pg_database WHERE datname='${TEST_DB}'" 2>/dev/null | grep -q 1 \
      || docker compose exec -T db createdb -U "$DB_USER" "$TEST_DB"
    echo "тесты выполняются в базе ${TEST_DB} (рабочая база не затрагивается)"
    docker run --rm --network "$NET" -v "$PWD:/code" -w /code \
      -e DATABASE_URL="postgresql://${DB_USER}:${DB_PASSWORD}@db:5432/${TEST_DB}" \
      sro15-test python -m pytest -q
    ;;

  build-test-image)
    # Образ с заранее установленными зависимостями: прогон тестов занимает
    # секунды вместо нескольких минут на установку пакетов при каждом запуске.
    docker build -t sro15-test -f- . <<'DOCKERFILE'
FROM python:3.12-slim
COPY requirements.txt requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
WORKDIR /code
DOCKERFILE
    echo "образ sro15-test собран"
    ;;

  fail-demo)
    echo "== Моделирование отказа: останавливаем базу данных =="
    docker compose stop db
    echo "-- приложение живо, проверка живости не обращается к базе:"
    curl -s --max-time 10 "http://localhost:${APP_PORT}/api/health"; echo
    echo "-- но работа с данными невозможна:"
    curl -s -o /dev/null -w "   /api/db-health -> HTTP %{http_code}\n" --max-time 20 \
      "http://localhost:${APP_PORT}/api/db-health"
    echo "== Восстановление =="
    docker compose start db
    ждать && echo "-- система вернулась в рабочее состояние"
    curl -s --max-time 10 "http://localhost:${APP_PORT}/api/db-health"; echo
    ;;

  *) echo "использование: $0 {up|down|ps|logs|stats|restart|test|build-test-image|fail-demo}" ;;
esac
