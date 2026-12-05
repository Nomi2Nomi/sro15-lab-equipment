"""
СРО №15, вариант 23. Автоматическая проверка корректности учёта оборудования.

Каждый тест проверяет одно правило. Тесты работают с настоящей базой PostgreSQL:
в CI её поднимает сервис-контейнер, локально — docker compose.
Перед каждым тестом таблицы очищаются, поэтому тесты не влияют друг на друга.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, service  # noqa: E402


@pytest.fixture(scope="session")
def connection():
    conn = db.connect()
    db.init_schema(conn, seed=False)
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def clean(connection):
    """Чистая база перед каждым тестом."""
    with connection.cursor() as cur:
        cur.execute("TRUNCATE usage_history, equipment, persons RESTART IDENTITY CASCADE")
    connection.commit()
    yield


@pytest.fixture
def person(connection):
    return service.add_person(connection, "Иванов Иван", "лаборант", "Кафедра физики")


@pytest.fixture
def item(connection):
    return service.add_equipment(connection, "INV-100", "Микроскоп", "Оптика")


# ------------------------------------------------- постановка на учёт
def test_новое_оборудование_доступно(connection):
    eq = service.add_equipment(connection, "INV-001", "Осциллограф", "Измерительное")
    assert eq["status"] == service.STATUS_AVAILABLE
    assert eq["inventory_number"] == "INV-001"


def test_инвентарный_номер_уникален(connection, item):
    with pytest.raises(service.AccountingError, match="уже используется"):
        service.add_equipment(connection, "INV-100", "Другой прибор")


def test_пустой_инвентарный_номер_отклоняется(connection):
    with pytest.raises(service.AccountingError, match="Инвентарный номер обязателен"):
        service.add_equipment(connection, "   ", "Прибор")


def test_пустое_наименование_отклоняется(connection):
    with pytest.raises(service.AccountingError, match="Наименование обязательно"):
        service.add_equipment(connection, "INV-777", "")


# ------------------------------------------------------------ выдача
def test_выдача_меняет_статус(connection, item, person):
    rec = service.issue(connection, item["id"], person["id"])
    assert rec["returned_at"] is None
    assert service.get_equipment(connection, item["id"])["status"] == service.STATUS_IN_USE


def test_нельзя_выдать_дважды(connection, item, person):
    service.issue(connection, item["id"], person["id"])
    with pytest.raises(service.AccountingError, match="уже выдано"):
        service.issue(connection, item["id"], person["id"])


def test_нельзя_выдать_списанное(connection, item, person):
    service.set_status(connection, item["id"], service.STATUS_WRITTEN_OFF)
    with pytest.raises(service.AccountingError, match="списано"):
        service.issue(connection, item["id"], person["id"])


def test_нельзя_выдать_из_ремонта(connection, item, person):
    service.set_status(connection, item["id"], service.STATUS_MAINTENANCE)
    with pytest.raises(service.AccountingError, match="в ремонте"):
        service.issue(connection, item["id"], person["id"])


def test_нельзя_выдать_несуществующему_лицу(connection, item):
    with pytest.raises(service.NotFoundError, match="Ответственное лицо"):
        service.issue(connection, item["id"], 9999)


def test_нельзя_выдать_несуществующее_оборудование(connection, person):
    with pytest.raises(service.NotFoundError, match="не найдено"):
        service.issue(connection, 9999, person["id"])


# ------------------------------------------------------------ возврат
def test_возврат_освобождает_оборудование(connection, item, person):
    service.issue(connection, item["id"], person["id"])
    rec = service.return_back(connection, item["id"])
    assert rec["returned_at"] is not None
    assert service.get_equipment(connection, item["id"])["status"] == service.STATUS_AVAILABLE


def test_нельзя_вернуть_невыданное(connection, item):
    with pytest.raises(service.AccountingError, match="не выдавалось"):
        service.return_back(connection, item["id"])


def test_нельзя_вернуть_дважды(connection, item, person):
    service.issue(connection, item["id"], person["id"])
    service.return_back(connection, item["id"])
    with pytest.raises(service.AccountingError, match="не выдавалось"):
        service.return_back(connection, item["id"])


def test_после_возврата_можно_выдать_снова(connection, item, person):
    service.issue(connection, item["id"], person["id"])
    service.return_back(connection, item["id"])
    rec = service.issue(connection, item["id"], person["id"])
    assert rec["returned_at"] is None


# ------------------------------------------------------------ статусы
def test_нельзя_менять_статус_выданного(connection, item, person):
    service.issue(connection, item["id"], person["id"])
    with pytest.raises(service.AccountingError, match="Сначала оформите возврат"):
        service.set_status(connection, item["id"], service.STATUS_MAINTENANCE)


def test_неизвестный_статус_отклоняется(connection, item):
    with pytest.raises(service.AccountingError, match="Неизвестный статус"):
        service.set_status(connection, item["id"], "сломано")


# ------------------------------------------------------------ история
def test_история_фиксирует_выдачу_и_возврат(connection, item, person):
    service.issue(connection, item["id"], person["id"], note="для практикума")
    service.return_back(connection, item["id"])

    rows = service.history(connection, item["id"])
    assert len(rows) == 1
    assert rows[0]["person"] == "Иванов Иван"
    assert rows[0]["note"] == "для практикума"
    assert rows[0]["returned_at"] is not None


def test_у_единицы_не_больше_одной_открытой_записи(connection, item, person):
    """Ключевое правило учёта: оборудование не может быть на руках у двоих сразу."""
    service.issue(connection, item["id"], person["id"])
    with pytest.raises(service.AccountingError):
        service.issue(connection, item["id"], person["id"])

    with connection.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM usage_history WHERE equipment_id = %s AND returned_at IS NULL",
            (item["id"],),
        )
        assert cur.fetchone()[0] == 1


# ------------------------------------------------------------ сводка
def test_сводка_считает_по_статусам(connection, person):
    a = service.add_equipment(connection, "INV-201", "Прибор A")
    service.add_equipment(connection, "INV-202", "Прибор B")
    service.issue(connection, a["id"], person["id"])

    s = service.stats(connection)
    assert s["total"] == 2
    assert s["by_status"]["in_use"] == 1
    assert s["by_status"]["available"] == 1
    assert s["open_records"] == 1


def test_фильтр_по_статусу(connection, person):
    a = service.add_equipment(connection, "INV-301", "Прибор A")
    service.add_equipment(connection, "INV-302", "Прибор B")
    service.issue(connection, a["id"], person["id"])

    assert len(service.list_equipment(connection, service.STATUS_IN_USE)) == 1
    assert len(service.list_equipment(connection, service.STATUS_AVAILABLE)) == 1
    with pytest.raises(service.AccountingError):
        service.list_equipment(connection, "чепуха")
