"""
СРО №15, вариант 23. Веб-слой информационной системы учёта лабораторного оборудования.

Веб-слой только принимает запросы и отдаёт ответы. Все правила учёта живут в service.py.
"""
import logging
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import db, service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = FastAPI(title="Учёт лабораторного оборудования", version="1.0")
_conn = None


def conn():
    global _conn
    if _conn is None or _conn.closed:
        _conn = db.connect()
    return _conn


@app.on_event("startup")
def startup():
    c = conn()
    db.init_schema(c, seed=os.environ.get("SEED_DATA", "1") == "1")


# ----------------------------------------------------------- модели запросов
class EquipmentIn(BaseModel):
    inventory_number: str
    name: str
    category: str | None = None
    purchase_date: str | None = None


class PersonIn(BaseModel):
    full_name: str
    position: str | None = None
    department: str | None = None


class IssueIn(BaseModel):
    person_id: int
    note: str | None = None


class StatusIn(BaseModel):
    status: str


# ------------------------------------------------- обработка ошибок учёта
@app.exception_handler(service.AccountingError)
def accounting_error(request, exc):
    return JSONResponse(status_code=400, content={"error": str(exc)})


@app.exception_handler(service.NotFoundError)
def not_found(request, exc):
    return JSONResponse(status_code=404, content={"error": str(exc)})


# ------------------------------------------------------------------ служебное
@app.get("/api/health")
def health():
    """Живость самого приложения, к базе не обращается."""
    return {"status": "ok", "service": "equipment-accounting"}


@app.get("/api/db-health")
def db_health():
    """Доступность базы. Используется в healthcheck контейнера."""
    try:
        with conn().cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return {"status": "ok", "database": "reachable"}
    except Exception as e:
        raise HTTPException(
            status_code=503, detail=f"database unreachable: {type(e).__name__}"
        ) from e


@app.get("/api/stats")
def stats():
    return service.stats(conn())


# ---------------------------------------------------------------- оборудование
@app.get("/api/equipment")
def api_list_equipment(status: str | None = None):
    return service.list_equipment(conn(), status)


@app.get("/api/equipment/{equipment_id}")
def api_get_equipment(equipment_id: int):
    return service.get_equipment(conn(), equipment_id)


@app.post("/api/equipment", status_code=201)
def api_add_equipment(item: EquipmentIn):
    return service.add_equipment(
        conn(), item.inventory_number, item.name, item.category, item.purchase_date
    )


@app.put("/api/equipment/{equipment_id}/status")
def api_set_status(equipment_id: int, body: StatusIn):
    return service.set_status(conn(), equipment_id, body.status)


# ------------------------------------------------------------ ответственные лица
@app.get("/api/persons")
def api_list_persons():
    return service.list_persons(conn())


@app.post("/api/persons", status_code=201)
def api_add_person(p: PersonIn):
    return service.add_person(conn(), p.full_name, p.position, p.department)


# --------------------------------------------------------- выдача и возврат
@app.post("/api/equipment/{equipment_id}/issue", status_code=201)
def api_issue(equipment_id: int, body: IssueIn):
    return service.issue(conn(), equipment_id, body.person_id, body.note)


@app.post("/api/equipment/{equipment_id}/return")
def api_return(equipment_id: int):
    return service.return_back(conn(), equipment_id)


@app.get("/api/history")
def api_history(equipment_id: int | None = None):
    return service.history(conn(), equipment_id)


# ------------------------------------------------------------------ интерфейс
def _dt(value):
    """Дата-время в читаемом виде; для невозвращённого оборудования — пометка."""
    if not value:
        return "<b>на руках</b>"
    return value[:16].replace("T", " ")


@app.get("/", response_class=HTMLResponse)
def index():
    """Простая страница для демонстрации: список оборудования и история."""
    s = service.stats(conn())
    items = service.list_equipment(conn())
    persons = service.list_persons(conn())
    hist = service.history(conn())[:10]

    colors = {"available": "#2e7d32", "in_use": "#e07b00",
              "maintenance": "#2a6fb0", "written_off": "#9b2c22"}

    rows = "".join(
        f"<tr><td>{i['inventory_number']}</td><td>{i['name']}</td><td>{i['category'] or '—'}</td>"
        f"<td><span class='tag' style='background:{colors.get(i['status'], '#888')}'>"
        f"{i['status_ru']}</span></td></tr>"
        for i in items
    )
    hrows = "".join(
        f"<tr><td>{h['inventory_number']}</td><td>{h['equipment_name']}</td>"
        f"<td>{h['person']}</td><td>{_dt(h['issued_at'])}</td>"
        f"<td>{_dt(h['returned_at'])}</td></tr>"
        for h in hist
    ) or "<tr><td colspan='5' style='color:#777'>Записей пока нет</td></tr>"

    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<link rel="icon" href="data:,"><title>Учёт лабораторного оборудования</title>
<style>
 body{{font-family:system-ui,Arial;margin:0;background:#f4f6f8;color:#1f2933}}
 header{{background:#1f3b57;color:#fff;padding:18px 24px}}
 header h1{{margin:0;font-size:21px}} header p{{margin:5px 0 0;font-size:13.5px;opacity:.85}}
 main{{max-width:1000px;margin:0 auto;padding:20px 24px 40px}}
 .kpis{{display:flex;gap:12px;margin-bottom:22px;flex-wrap:wrap}}
 .kpi{{background:#fff;border-radius:8px;padding:12px 18px;flex:1;min-width:140px;
       box-shadow:0 1px 3px #0002}}
 .kpi b{{display:block;font-size:26px;color:#1f3b57}} .kpi span{{font-size:12.5px;color:#5a6673}}
 h2{{font-size:16px;color:#1f3b57;margin:24px 0 8px}}
 table{{width:100%;border-collapse:collapse;background:#fff;font-size:13.5px;
        box-shadow:0 1px 3px #0002;border-radius:8px;overflow:hidden}}
 th,td{{padding:9px 12px;text-align:left;border-bottom:1px solid #e6ebf0}}
 th{{background:#eef2f6;font-weight:600}}
 .tag{{color:#fff;padding:2px 9px;border-radius:11px;font-size:12px;white-space:nowrap}}
 footer{{max-width:1000px;margin:0 auto;padding:0 24px 30px;font-size:12.5px;color:#6b7280}}
 code{{background:#eef2f6;padding:1px 5px;border-radius:4px}}
</style></head><body>
<header><h1>Информационная система учёта лабораторного оборудования</h1>
<p>СРО №15, вариант 23 &middot; оборудование, ответственные лица
 и история использования</p></header>
<main>
 <div class="kpis">
  <div class="kpi"><b>{s['total']}</b><span>единиц на учёте</span></div>
  <div class="kpi"><b>{s['by_status']['available']}</b><span>доступно</span></div>
  <div class="kpi"><b>{s['by_status']['in_use']}</b><span>выдано</span></div>
  <div class="kpi"><b>{s['by_status']['maintenance']}</b><span>в ремонте</span></div>
  <div class="kpi"><b>{s['by_status']['written_off']}</b><span>списано</span></div>
  <div class="kpi"><b>{len(persons)}</b><span>ответственных лиц</span></div>
 </div>

 <h2>Оборудование</h2>
 <table><tr><th>Инв. номер</th><th>Наименование</th><th>Категория</th><th>Статус</th></tr>
 {rows}</table>

 <h2>История использования (последние 10)</h2>
 <table><tr><th>Инв. номер</th><th>Наименование</th><th>Ответственный</th>
 <th>Выдано</th><th>Возвращено</th></tr>{hrows}</table>
</main>
<footer>API: <code>/api/equipment</code>, <code>/api/persons</code>, <code>/api/history</code>,
 <code>/api/stats</code>. Документация: <code>/docs</code>.</footer>
</body></html>"""
