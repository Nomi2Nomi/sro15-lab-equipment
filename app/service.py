"""
СРО №15, вариант 23. Бизнес-логика учёта лабораторного оборудования.

Весь контроль корректности учёта собран здесь, отдельно от веб-слоя.
Так правила можно проверить автотестами, не поднимая HTTP-сервер.

Правила учёта, которые проверяются:
  1. Инвентарный номер уникален.
  2. Выдать можно только оборудование со статусом «доступно».
     Списанное или находящееся в ремонте выдать нельзя.
  3. Нельзя выдать то, что уже выдано (открытая запись в истории).
  4. Нельзя вернуть то, что не выдавалось.
  5. Выдача переводит статус в «выдано», возврат — обратно в «доступно».
  6. У каждой единицы оборудования не больше одной открытой записи выдачи.
"""
import logging
from datetime import datetime

# Отдельный журнал хозяйственных операций. Нужен для разбора журналов:
# по строкам вида «УЧЁТ: выдано ...» видно, что происходило с оборудованием,
# а не только какие HTTP-коды вернул сервер.
log = logging.getLogger("accounting")

# Допустимые статусы единицы оборудования
STATUS_AVAILABLE = "available"
STATUS_IN_USE = "in_use"
STATUS_MAINTENANCE = "maintenance"
STATUS_WRITTEN_OFF = "written_off"

STATUS_RU = {
    STATUS_AVAILABLE: "доступно",
    STATUS_IN_USE: "выдано",
    STATUS_MAINTENANCE: "в ремонте",
    STATUS_WRITTEN_OFF: "списано",
}


class AccountingError(Exception):
    """Нарушено правило учёта. Веб-слой превращает это в ответ 400."""


class NotFoundError(Exception):
    """Запрошенной записи не существует. Веб-слой превращает это в ответ 404."""


# --------------------------------------------------------------- оборудование
def add_equipment(conn, inventory_number, name, category=None, purchase_date=None):
    """Ставит на учёт новую единицу оборудования."""
    inventory_number = (inventory_number or "").strip()
    name = (name or "").strip()
    if not inventory_number:
        raise AccountingError("Инвентарный номер обязателен")
    if not name:
        raise AccountingError("Наименование обязательно")

    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM equipment WHERE inventory_number = %s", (inventory_number,))
        if cur.fetchone():
            raise AccountingError(f"Инвентарный номер {inventory_number} уже используется")

        cur.execute(
            """INSERT INTO equipment (inventory_number, name, category, purchase_date)
               VALUES (%s, %s, %s, %s)
               RETURNING id, inventory_number, name, category, status, purchase_date""",
            (inventory_number, name, category, purchase_date),
        )
        row = cur.fetchone()
    conn.commit()
    log.info("УЧЁТ: поставлено на учёт %s (%s)", inventory_number, name)
    return _equipment_row(row)


def list_equipment(conn, status=None):
    """Список оборудования, при необходимости отфильтрованный по статусу."""
    sql = """SELECT id, inventory_number, name, category, status, purchase_date
             FROM equipment"""
    params = ()
    if status:
        if status not in STATUS_RU:
            raise AccountingError(f"Неизвестный статус: {status}")
        sql += " WHERE status = %s"
        params = (status,)
    sql += " ORDER BY inventory_number"

    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [_equipment_row(r) for r in cur.fetchall()]


def get_equipment(conn, equipment_id):
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id, inventory_number, name, category, status, purchase_date
               FROM equipment WHERE id = %s""",
            (equipment_id,),
        )
        row = cur.fetchone()
    if not row:
        raise NotFoundError(f"Оборудование с id={equipment_id} не найдено")
    return _equipment_row(row)


def set_status(conn, equipment_id, status):
    """Меняет статус вручную: отправить в ремонт, вернуть из ремонта, списать."""
    if status not in STATUS_RU:
        raise AccountingError(f"Неизвестный статус: {status}")

    item = get_equipment(conn, equipment_id)
    if item["status"] == STATUS_IN_USE and status != STATUS_IN_USE:
        raise AccountingError(
            "Оборудование выдано. Сначала оформите возврат, затем меняйте статус"
        )

    with conn.cursor() as cur:
        cur.execute("UPDATE equipment SET status = %s WHERE id = %s", (status, equipment_id))
    conn.commit()
    log.info("УЧЁТ: статус %s изменён на «%s»", item["inventory_number"], STATUS_RU[status])
    return get_equipment(conn, equipment_id)


# ------------------------------------------------------------ ответственные лица
def add_person(conn, full_name, position=None, department=None):
    full_name = (full_name or "").strip()
    if not full_name:
        raise AccountingError("ФИО обязательно")
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO persons (full_name, position, department)
               VALUES (%s, %s, %s) RETURNING id, full_name, position, department""",
            (full_name, position, department),
        )
        row = cur.fetchone()
    conn.commit()
    return {"id": row[0], "full_name": row[1], "position": row[2], "department": row[3]}


def list_persons(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT id, full_name, position, department FROM persons ORDER BY full_name")
        return [
            {"id": r[0], "full_name": r[1], "position": r[2], "department": r[3]}
            for r in cur.fetchall()
        ]


def _person_exists(conn, person_id):
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM persons WHERE id = %s", (person_id,))
        return cur.fetchone() is not None


# ------------------------------------------------------- выдача и возврат
def issue(conn, equipment_id, person_id, note=None):
    """
    Выдаёт оборудование ответственному лицу.

    Проверки: оборудование существует, лицо существует, статус «доступно»,
    нет открытой записи выдачи.
    """
    item = get_equipment(conn, equipment_id)

    if not _person_exists(conn, person_id):
        raise NotFoundError(f"Ответственное лицо с id={person_id} не найдено")

    if item["status"] == STATUS_WRITTEN_OFF:
        raise AccountingError(
            f"{item['inventory_number']} списано, выдача невозможна"
        )
    if item["status"] == STATUS_MAINTENANCE:
        raise AccountingError(
            f"{item['inventory_number']} находится в ремонте, выдача невозможна"
        )
    if item["status"] == STATUS_IN_USE or _open_record_id(conn, equipment_id) is not None:
        raise AccountingError(f"{item['inventory_number']} уже выдано")

    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO usage_history (equipment_id, person_id, note)
               VALUES (%s, %s, %s) RETURNING id, issued_at""",
            (equipment_id, person_id, note),
        )
        rec_id, issued_at = cur.fetchone()
        cur.execute(
            "UPDATE equipment SET status = %s WHERE id = %s", (STATUS_IN_USE, equipment_id)
        )
    conn.commit()
    log.info("УЧЁТ: выдано %s лицу id=%s", item["inventory_number"], person_id)
    return {
        "record_id": rec_id,
        "equipment_id": equipment_id,
        "person_id": person_id,
        "issued_at": issued_at.isoformat(),
        "returned_at": None,
    }


def return_back(conn, equipment_id):
    """Оформляет возврат: закрывает открытую запись и возвращает статус «доступно»."""
    item = get_equipment(conn, equipment_id)

    rec_id = _open_record_id(conn, equipment_id)
    if rec_id is None:
        raise AccountingError(
            f"{item['inventory_number']} не выдавалось, возврат невозможен"
        )

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE usage_history SET returned_at = %s WHERE id = %s RETURNING returned_at",
            (datetime.now(), rec_id),
        )
        returned_at = cur.fetchone()[0]
        cur.execute(
            "UPDATE equipment SET status = %s WHERE id = %s", (STATUS_AVAILABLE, equipment_id)
        )
    conn.commit()
    log.info("УЧЁТ: возвращено %s", item["inventory_number"])
    return {
        "record_id": rec_id,
        "equipment_id": equipment_id,
        "returned_at": returned_at.isoformat(),
    }


def history(conn, equipment_id=None):
    """История использования: вся или по одной единице оборудования."""
    sql = """SELECT h.id, e.inventory_number, e.name, p.full_name,
                    h.issued_at, h.returned_at, h.note
             FROM usage_history h
             JOIN equipment e ON e.id = h.equipment_id
             JOIN persons   p ON p.id = h.person_id"""
    params = ()
    if equipment_id is not None:
        sql += " WHERE h.equipment_id = %s"
        params = (equipment_id,)
    sql += " ORDER BY h.issued_at DESC, h.id DESC"

    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [
            {
                "id": r[0],
                "inventory_number": r[1],
                "equipment_name": r[2],
                "person": r[3],
                "issued_at": r[4].isoformat(),
                "returned_at": r[5].isoformat() if r[5] else None,
                "note": r[6],
            }
            for r in cur.fetchall()
        ]


def stats(conn):
    """Сводка по статусам — для главной страницы и мониторинга."""
    with conn.cursor() as cur:
        cur.execute("SELECT status, COUNT(*) FROM equipment GROUP BY status")
        by_status = {row[0]: row[1] for row in cur.fetchall()}
        cur.execute("SELECT COUNT(*) FROM usage_history WHERE returned_at IS NULL")
        open_records = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM persons")
        persons_count = cur.fetchone()[0]
    return {
        "total": sum(by_status.values()),
        "by_status": {k: by_status.get(k, 0) for k in STATUS_RU},
        "open_records": open_records,
        "persons": persons_count,
    }


# --------------------------------------------------------------- служебное
def _open_record_id(conn, equipment_id):
    """Идентификатор незакрытой записи выдачи, если такая есть."""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id FROM usage_history
               WHERE equipment_id = %s AND returned_at IS NULL
               ORDER BY id DESC LIMIT 1""",
            (equipment_id,),
        )
        row = cur.fetchone()
    return row[0] if row else None


def _equipment_row(row):
    return {
        "id": row[0],
        "inventory_number": row[1],
        "name": row[2],
        "category": row[3],
        "status": row[4],
        "status_ru": STATUS_RU.get(row[4], row[4]),
        "purchase_date": row[5].isoformat() if row[5] else None,
    }
