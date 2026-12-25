"""finances-svc: movimientos de gastos e ingresos (app del móvil, web y bot)."""

import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from svc_common import create_service
from svc_common.auth import require_user_id

from contextlib import asynccontextmanager

from . import categories, config, monefy, notify, payroll, planning
from . import settings as st
from . import finance as fin
from .tools import authorize, prompt_context, registry, visible

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

SERVICE_NAME = "finances"
VERSION = "0.1.0"


def _user(user_id: str = Depends(require_user_id)) -> str:
    fin.require_user(user_id)
    return user_id


api = APIRouter(dependencies=[Depends(_user)])


class TxnIn(BaseModel):
    id: str
    date: str
    type: str
    category: str
    cents: int
    note: str = ""
    debt_id: str | None = None      # deuda que paga este gasto; sin enviar = no tocar el enlace
    goal_id: str | None = None      # elemento de la bucket list al que suma este ahorro; sin enviar = no tocar
    split_pending: bool | None = None   # a repartir y con la cifra final por poner; sin enviar = no tocar


class UpsertBody(BaseModel):
    transactions: list[TxnIn] = Field(max_length=2000)


class DeleteBody(BaseModel):
    ids: list[str] = Field(max_length=2000)


class ImportBody(BaseModel):
    csv: str = Field(max_length=5_000_000)


@api.get("/categories")
async def get_categories() -> dict:
    return {"categories": [{"id": c, "name": n, "type": k} for c, n, _, k in categories.ALL]}


@api.get("/transactions")
async def get_transactions(date_from: str | None = None, date_to: str | None = None) -> dict:
    """Todos los movimientos (o un rango). La app los guarda en el móvil para funcionar sin conexión."""
    items = await run_in_threadpool(fin.store.list, date_from, date_to)
    return {"transactions": items, "today": fin.today().isoformat()}


@api.post("/transactions")
async def upsert_transactions(body: UpsertBody) -> dict:
    """Crea o actualiza por ID (idempotente: la cola sin conexión puede reenviar sin duplicar)."""
    items = [fin.validate(t.model_dump(exclude_unset=True)) for t in body.transactions]
    saved = await run_in_threadpool(fin.store.upsert, items, "app")
    notify.check_alerts_async(items)
    return {"saved": saved}


@api.post("/transactions/delete")
async def delete_transactions(body: DeleteBody) -> dict:
    deleted = await run_in_threadpool(fin.store.delete, body.ids)
    return {"deleted": deleted}


@api.get("/export/monefy")
async def export_monefy() -> dict:
    """Todos los movimientos en el formato CSV de Monefy (la web lo descarga como fichero)."""
    items = await run_in_threadpool(fin.store.list)
    return {"csv": monefy.export(items), "filename": f"vbh-movimientos-{fin.today().isoformat()}.csv", "count": len(items)}


@api.post("/import/monefy")
async def import_monefy(body: ImportBody) -> dict:
    """Importa un CSV de Monefy sin duplicar lo que ya esté (se puede reimportar)."""
    items = monefy.parse(body.csv)
    imported, skipped = await run_in_threadpool(fin.store.import_dedup, items, "monefy")
    return {"read": len(items), "imported": imported, "skipped": skipped}


class PlanBody(BaseModel):
    kind: str
    key: str
    cents: int
    valid_from: str = ""


class IdBody(BaseModel):
    id: str


class DebtBody(BaseModel):
    id: str | None = None
    creditor: str
    initial_cents: int
    note: str = ""


class PaymentBody(BaseModel):
    id: str | None = None
    debt_id: str
    date: str
    cents: int
    note: str = ""


class GoalBody(BaseModel):
    id: str | None = None
    name: str
    price_cents: int = 0
    saved_cents: int = 0
    done: bool = False


@api.get("/plan")
async def get_plan() -> dict:
    return await run_in_threadpool(planning.get_plan)


@api.post("/plan")
async def set_plan(body: PlanBody) -> dict:
    """Cambia un presupuesto, gasto fijo u objetivo desde un mes (por defecto el actual)."""
    return await run_in_threadpool(planning.set_plan, body.kind, body.key, body.cents, body.valid_from)


@api.get("/debts")
async def get_debts() -> dict:
    return {"debts": await run_in_threadpool(planning.get_debts)}


@api.post("/debts")
async def save_debt(body: DebtBody) -> dict:
    return {"debts": await run_in_threadpool(planning.save_debt, body.model_dump())}


@api.post("/debts/delete")
async def delete_debt(body: IdBody) -> dict:
    await run_in_threadpool(planning.store.delete_debt, body.id)
    return {"debts": await run_in_threadpool(planning.get_debts)}


@api.post("/debts/payments")
async def save_payment(body: PaymentBody) -> dict:
    return {"debts": await run_in_threadpool(planning.save_payment, body.model_dump())}


@api.post("/debts/payments/delete")
async def delete_payment(body: IdBody) -> dict:
    await run_in_threadpool(planning.store.delete_payment, body.id)
    return {"debts": await run_in_threadpool(planning.get_debts)}


@api.get("/goals")
async def get_goals() -> dict:
    return {"goals": await run_in_threadpool(planning.store.goals)}


@api.post("/goals")
async def save_goal(body: GoalBody) -> dict:
    return {"goals": await run_in_threadpool(planning.save_goal, body.model_dump())}


@api.post("/goals/delete")
async def delete_goal(body: IdBody) -> dict:
    await run_in_threadpool(planning.store.delete_goal, body.id)
    return {"goals": await run_in_threadpool(planning.store.goals)}


class PayslipBody(BaseModel):
    id: str | None = None
    date: str
    kind: str = "month"
    payer: str
    gross_cents: int
    ss_cents: int
    irpf_cents: int
    received_cents: int
    note: str = ""
    transaction_id: str | None = None   # ingreso ya apuntado con el que se enlaza
    create_income: bool = False         # o crear uno nuevo con lo recibido


class PayslipDeleteBody(BaseModel):
    id: str
    delete_income: bool = False


class SalaryBody(BaseModel):
    id: str | None = None
    valid_from: str
    payer: str = ""
    annual_cents: int
    payments: int = 12
    card: bool = False          # la empresa da tarjeta de empleado y descuenta lo gastado


class TaxYearBody(BaseModel):
    year: int
    data: dict


@api.get("/payroll")
async def get_payroll(year: int = Query(0, description="0 = año actual")) -> dict:
    """Nóminas, previsión y estimación de la renta de un año."""
    return await run_in_threadpool(payroll.view, year)


@api.get("/payslips/match")
async def match_payslip(date: str, exclude: str = "") -> dict:
    return {"incomes": await run_in_threadpool(payroll.match, date, exclude)}


@api.post("/payslips")
async def save_payslip(body: PayslipBody) -> dict:
    return {"id": await run_in_threadpool(payroll.save_payslip, body.model_dump())}


@api.post("/payslips/delete")
async def delete_payslip(body: PayslipDeleteBody) -> dict:
    return {"deleted": await run_in_threadpool(fin.store.delete_payslip, body.id, body.delete_income)}


@api.post("/salaries")
async def save_salary(body: SalaryBody) -> dict:
    return {"id": await run_in_threadpool(payroll.save_salary, body.model_dump())}


@api.post("/salaries/delete")
async def delete_salary(body: IdBody) -> dict:
    return {"deleted": await run_in_threadpool(fin.store.delete_salary, body.id)}


@api.post("/tax-years")
async def save_tax_year(body: TaxYearBody) -> dict:
    return {"data": await run_in_threadpool(payroll.save_tax_year, body.year, body.data)}


@api.get("/dashboard")
async def get_dashboard(month: str = Query("", description="YYYY-MM; vacío = mes actual"),
                        months: int = Query(12, ge=3, le=60)) -> dict:
    return await run_in_threadpool(planning.dashboard, month, months)


@api.get("/digest")
async def get_digest() -> dict:
    """Bloque de Finanzas para el resumen diario de Telegram."""
    return await run_in_threadpool(planning.digest)


@api.get("/history")
async def get_history(month_from: str = Query("", alias="from", description="YYYY-MM; vacío = desde el primer movimiento"),
                      month_to: str = Query("", alias="to", description="YYYY-MM; vacío = mes actual"),
                      categories: str = Query("", description="IDs separados por comas"),
                      group: str = Query("type", description="type | category")) -> dict:
    return await run_in_threadpool(planning.history, month_from, month_to, categories.split(","), group)


@api.get("/summary")
async def get_summary(month: str = Query("", description="YYYY-MM; vacío = mes actual")) -> dict:
    return await run_in_threadpool(fin.summary, month)


@api.get("/settings")
async def get_settings() -> dict:
    """Alertas de presupuesto, recordatorio de apuntar y categorías (nombres y casillas de la app)."""
    return {"settings": await run_in_threadpool(st.get), "default_names": categories.DEFAULT_NAMES,
            "expense": [c for c, _, _ in categories.EXPENSE], "income": [c for c, _, _ in categories.INCOME],
            "set_aside": [c for c, _, _ in categories.SET_ASIDE]}


@api.post("/settings")
async def save_settings(body: dict) -> dict:
    await run_in_threadpool(st.update, body)
    return await get_settings()


@asynccontextmanager
async def lifespan(_app):
    st.load()
    await run_in_threadpool(notify.baseline)
    # Sin BOT_URL (desarrollo y tests) no hay a quién avisar: no se arranca el hilo.
    scheduler = notify.Scheduler() if config.BOT_URL else None
    if scheduler:
        scheduler.start()
    yield
    if scheduler:
        scheduler.stop()


app = create_service(
    SERVICE_NAME,
    VERSION,
    registry=registry,
    authorize=authorize,
    visible=visible,
    prompt_context=prompt_context,
    routers=[api],
    lifespan=lifespan,
)
