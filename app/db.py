"""Подключение к базе и подготовка схемы."""
import os
import time

import psycopg


def dsn():
    """Строка подключения берётся из переменной окружения, а не из кода."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Переменная окружения DATABASE_URL не задана")
    return url


def connect(retries=30, delay=1.0):
    """
    Подключается к базе, повторяя попытки.

    Нужно потому, что контейнер приложения может стартовать раньше, чем СУБД
    успеет принять подключения. Без повторов приложение упало бы при запуске.
    """
    last = None
    for _ in range(retries):
        try:
            # autocommit=True принципиально важен: без него даже запрос на
            # чтение открывает транзакцию, которая висит до явного commit и
            # держит блокировки на таблицах. Из-за этого TRUNCATE в тестах и
            # любые изменения схемы ждали бы её бесконечно.
            return psycopg.connect(dsn(), connect_timeout=5, autocommit=True)
        except psycopg.OperationalError as e:      # noqa: PERF203
            last = e
            time.sleep(delay)
    raise RuntimeError(f"Не удалось подключиться к базе: {last}")


def init_schema(conn, seed=False):
    """Создаёт таблицы. При seed=True добавляет демонстрационные данные."""
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "schema.sql"), encoding="utf-8") as f:
        conn.execute(f.read())
    if seed:
        with open(os.path.join(here, "seed.sql"), encoding="utf-8") as f:
            conn.execute(f.read())
    conn.commit()
