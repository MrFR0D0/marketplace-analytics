"""Pages of the interface.

A link to a calculation or to a form opens in the side panel: HTMX asks for it and gets only a fragment.
The same address opened directly (a bookmark, a new tab, JavaScript switched off) gives a full page.
"""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from functools import partial
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BeforeValidator
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketplace_analytics.core.database import Database
from marketplace_analytics.core.exceptions import DomainError
from marketplace_analytics.core.settings import Settings
from marketplace_analytics.demo import REPORT_END, REPORT_START
from marketplace_analytics.integrations.clients import MockClient
from marketplace_analytics.integrations.models import OperationStatus, RawOperation, SyncRun
from marketplace_analytics.integrations.sync import sync_sales
from marketplace_analytics.inventory.models import ExpenseKind, Marketplace, Product
from marketplace_analytics.inventory.service import NewReceipt, SaleData, add_product, add_receipt, save_sale
from marketplace_analytics.reporting import service as reports
from marketplace_analytics.reporting.service import ReportFilter
from marketplace_analytics.web import formatting, views
from marketplace_analytics.web.forms import NEW_PRODUCT, Form

router = APIRouter(include_in_schema=False, default_response_class=HTMLResponse)

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters.update(
    money=formatting.format_money,
    number=formatting.format_number,
    percent=formatting.format_percent,
    day=formatting.format_date,
    pretty_json=formatting.format_json,
)
templates.env.globals.update(EXPENSE_NAMES=views.EXPENSE_NAMES, NEW_PRODUCT=NEW_PRODUCT)


def _empty_to_none(value: object) -> object:
    """An empty field of an HTML form arrives as an empty string."""
    return None if value == "" else value


type Optional[T] = Annotated[T | None, BeforeValidator(_empty_to_none)]


def get_filters(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    product_id: Optional[int] = None,
    marketplace_code: Optional[str] = None,
) -> ReportFilter:
    """Read the filter from the address. Dates in the wrong order are swapped."""
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from
    return ReportFilter(date_from=date_from, date_to=date_to, product_id=product_id, marketplace_code=marketplace_code)


def get_database(request: Request) -> Database:
    """Return the database of the application."""
    database: Database = request.app.state.database
    return database


def get_settings(request: Request) -> Settings:
    """Return the settings of the application."""
    settings: Settings = request.app.state.settings
    return settings


def get_read_session(database: Annotated[Database, Depends(get_database)]) -> Iterator[Session]:
    """Give a request a session for reading."""
    with database.read() as session:
        yield session


Filters = Annotated[ReportFilter, Depends(get_filters)]
ReadSession = Annotated[Session, Depends(get_read_session)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _is_fragment(request: Request) -> bool:
    return "HX-Request" in request.headers and "HX-History-Restore-Request" not in request.headers


def _render(request: Request, template: str, filters: ReportFilter, status_code: int = 200, **data: Any) -> Response:
    settings: Settings = request.app.state.settings
    context = {
        "filters": filters,
        "url": partial(views.build_url, filters=filters),
        "presets": views.get_presets(settings.today()),
        "period": formatting.describe_period(filters),
        "fragment": _is_fragment(request),
        **data,
    }
    response = templates.TemplateResponse(request, template, context, status_code=status_code)
    response.headers["Vary"] = "HX-Request"
    return response


def _go_to(request: Request, address: str) -> Response:
    """Open another page after a form was saved."""
    if _is_fragment(request):
        return Response(headers={"HX-Redirect": address})
    return RedirectResponse(address, status_code=303)


async def _read_form(request: Request) -> Form:
    data = await request.form()
    return Form({name: value for name, value in data.items() if isinstance(value, str)})


SubmittedForm = Annotated[Form, Depends(_read_form)]


def _get_choices(session: Session) -> dict[str, Any]:
    return {
        "products": session.scalars(select(Product).order_by(Product.name)).all(),
        "marketplaces": session.scalars(select(Marketplace).order_by(Marketplace.name)).all(),
    }


@router.get("/")
def show_overview(request: Request, session: ReadSession, filters: Filters) -> Response:
    """Show the morning summary: profit, products, expenses and stock."""
    # The page is about the whole company, so only the period is taken from the address.
    filters = ReportFilter(date_from=filters.date_from, date_to=filters.date_to)
    report = reports.get_profit_report(session, filters)
    stock = reports.summarize_stock(reports.get_batches(session, filters.date_to))
    return _render(
        request,
        "overview.html",
        filters,
        report=report,
        steps=views.build_steps(report.total),
        largest_expense=views.find_largest_expense(report.total),
        stock=stock,
        stock_value=sum(row.value for row in stock),
    )


@router.get("/explain/stock")
def explain_stock(request: Request, session: ReadSession, filters: Filters) -> Response:
    """Show the batches that make up the cost of stock."""
    batches = [row for row in reports.get_batches(session, filters.date_to, filters.product_id) if row.remaining]
    return _render(request, "explain_stock.html", filters, batches=batches)


@router.get("/explain/{metric}")
def explain_metric(request: Request, session: ReadSession, filters: Filters, metric: str) -> Response:
    """Show the sales that make up a figure, with the calculation for every sale."""
    if metric not in views.METRICS:
        raise HTTPException(404, "Такого показателя нет.")
    title, formula = views.METRICS[metric]
    product = session.get(Product, filters.product_id) if filters.product_id else None
    marketplace = session.get(Marketplace, filters.marketplace_code) if filters.marketplace_code else None
    return _render(
        request,
        "explain_metric.html",
        filters,
        metric=metric,
        title=title,
        formula=formula,
        scope=[item.name for item in (product, marketplace) if item],
        total=reports.get_profit_report(session, filters).total,
        sales=reports.get_sales(session, filters),
        parts=reports.get_cost_parts(session, filters),
    )


@router.get("/sales")
def show_sales(request: Request, session: ReadSession, filters: Filters, added: int | None = None) -> Response:
    """Show the list of sales."""
    new_sale = reports.get_sales(session, ReportFilter(sale_id=added)) if added else []
    return _render(
        request,
        "sales.html",
        filters,
        sales=reports.get_sales(session, filters),
        total=reports.get_profit_report(session, filters).total,
        added=new_sale[0] if new_sale else None,
        **_get_choices(session),
    )


@router.get("/sales/new")
def show_sale_form(request: Request, session: ReadSession, settings: SettingsDep) -> Response:
    """Show an empty form of a sale."""
    form = Form({"sold_on": settings.today().isoformat(), "quantity": "1"})
    return _render(request, "sale_form.html", ReportFilter(), form=form, **_get_choices(session))


@router.post("/sales")
def create_sale(request: Request, database: DatabaseDep, settings: SettingsDep, form: SubmittedForm) -> Response:
    """Save a sale and recalculate the figures."""
    with database.read() as session:
        choices = _get_choices(session)
    product_id = form.choice("product_id", {str(item.id) for item in choices["products"]}, "Выберите товар.")
    marketplace_code = form.choice(
        "marketplace_code", {item.code for item in choices["marketplaces"]}, "Выберите площадку."
    )
    sold_on = form.day("sold_on", settings.today())
    quantity = form.quantity("quantity")
    unit_price = form.money("unit_price")
    expenses = form.expenses()
    if not form.errors:
        try:
            with database.write() as session:
                sale = save_sale(
                    session,
                    SaleData(
                        product_id=int(product_id),
                        marketplace_code=marketplace_code,
                        sold_on=sold_on,
                        quantity=quantity,
                        unit_price=unit_price,
                        expenses=expenses,
                    ),
                )
            return _go_to(request, f"/sales?added={sale.id}")
        except DomainError as error:
            form.errors["form"] = str(error)
    return _render(request, "sale_form.html", ReportFilter(), 422, form=form, **choices)


@router.get("/sales/{sale_id}")
def show_sale(request: Request, session: ReadSession, sale_id: int) -> Response:
    """Show the calculation of one sale and the history of what the marketplace reported about it."""
    filters = ReportFilter(sale_id=sale_id)
    found = reports.get_sales(session, filters)
    if not found:
        raise HTTPException(404, "Такой продажи нет.")
    sale = found[0]
    versions = session.scalars(
        select(RawOperation)
        .where(
            RawOperation.marketplace_code == sale.marketplace_code,
            RawOperation.external_id == sale.external_id,
        )
        .order_by(RawOperation.version.desc())
    ).all()
    return _render(
        request,
        "sale.html",
        ReportFilter(),
        sale=sale,
        parts=reports.get_cost_parts(session, filters).get(sale_id, []),
        versions=versions,
    )


@router.get("/receipts")
def show_receipts(request: Request, session: ReadSession, filters: Filters, added: int | None = None) -> Response:
    """Show the list of receipts of the period with what is left of them now."""
    batches = reports.get_batches(session, product_id=filters.product_id)
    start, end = filters.date_from or date.min, filters.date_to or date.max
    return _render(
        request,
        "receipts.html",
        replace(filters, marketplace_code=None),
        batches=[row for row in reversed(batches) if start <= row.received_on <= end],
        added=next((row for row in reports.get_batches(session) if row.receipt_id == added), None),
        **_get_choices(session),
    )


@router.get("/receipts/new")
def show_receipt_form(request: Request, session: ReadSession, settings: SettingsDep) -> Response:
    """Show an empty form of a receipt."""
    form = Form({"received_on": settings.today().isoformat()})
    return _render(request, "receipt_form.html", ReportFilter(), form=form, **_get_choices(session))


@router.post("/receipts")
def create_receipt(request: Request, database: DatabaseDep, settings: SettingsDep, form: SubmittedForm) -> Response:
    """Save a receipt and recalculate the figures."""
    with database.read() as session:
        choices = _get_choices(session)
    allowed = {str(item.id) for item in choices["products"]} | {NEW_PRODUCT}
    product_id = form.choice("product_id", allowed, "Выберите товар.")
    name = form.text("product_name")
    if product_id == NEW_PRODUCT and not 0 < len(name) <= 200:
        form.errors["product_name"] = "Введите название, не длиннее 200 символов."
    received_on = form.day("received_on", settings.today())
    quantity = form.quantity("quantity")
    unit_cost = form.money("unit_cost")
    if not form.errors:
        try:
            with database.write() as session:
                receipt = add_receipt(
                    session,
                    NewReceipt(
                        product_id=add_product(session, name).id if product_id == NEW_PRODUCT else int(product_id),
                        received_on=received_on,
                        quantity=quantity,
                        unit_cost=unit_cost,
                    ),
                )
            return _go_to(request, f"/receipts?added={receipt.id}")
        except DomainError as error:
            form.errors["form"] = str(error)
    return _render(request, "receipt_form.html", ReportFilter(), 422, form=form, **choices)


@router.get("/stock")
def show_stock(request: Request, session: ReadSession, filters: Filters) -> Response:
    """Show the stock of every product and the batches it consists of."""
    filters = ReportFilter(date_to=filters.date_to)
    batches = reports.get_batches(session, filters.date_to)
    return _render(request, "stock.html", filters, stock=reports.summarize_stock(batches), batches=batches)


@router.get("/imports")
def show_imports(request: Request, session: ReadSession) -> Response:
    """Show the journal of imports and the operations that could not be applied."""
    # A rejected operation may have a newer version, so only the last one of each is shown.
    raw = session.scalars(select(RawOperation).order_by(RawOperation.version)).all()
    latest = {(item.marketplace_code, item.external_id): item for item in raw}
    return _render(
        request,
        "imports.html",
        ReportFilter(),
        runs=session.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(50)).all(),
        rejected=[item for item in latest.values() if item.status == OperationStatus.REJECTED],
        names={item.code: item.name for item in session.scalars(select(Marketplace))},
    )


@router.post("/imports")
def run_import(request: Request, database: DatabaseDep, form: SubmittedForm) -> Response:
    """Import sales from both marketplaces. An error in one of them does not stop the other."""
    scenario = form.text("scenario")
    if scenario not in {"initial", "corrected"}:
        raise HTTPException(422, "Неизвестный вариант отчёта.")
    for code in ("ozon", "wb"):
        with database.write() as session:
            sync_sales(session, MockClient(code, scenario), REPORT_START, REPORT_END)
    return _go_to(request, "/imports")


api = APIRouter(prefix="/api", tags=["Отчёты"])


@api.get("/health")
def check_health(session: ReadSession) -> dict[str, str]:
    """Say that the service works and the database answers."""
    session.execute(select(1))
    return {"status": "ok"}


@api.get("/summary")
def get_summary(session: ReadSession, filters: Filters) -> dict[str, Any]:
    """Return the main figures for other modules. Money is in kopecks."""
    total = reports.get_profit_report(session, filters).total
    batches = reports.get_batches(session, filters.date_to, filters.product_id)
    return {
        "revenue": total.revenue,
        "cost": total.cost,
        **{kind.value: getattr(total, kind.value) for kind in ExpenseKind},
        "expenses": total.expenses,
        "profit": total.profit,
        "margin": total.margin,
        "stock_value": sum(row.remaining_value for row in batches),
    }
