"""CRM-2: the leads in Excel, in the owner's Google sheet format (decision 19).

One sheet per month («Dekabr 2026»): «Lid statusi» (a drop-down of the owner's statuses from the hidden
sheet «Statuslar», with the status colour as conditional fill), «Gaplashilgan sana» (a real date shown
DD.MM.YYYY), «Telefon raqami» (text), then the other case fields; the sheet «Jami» counts the leads by
status per month as ready numbers with a column chart (decision 20). The file is built in memory and
handed to the browser: JARVIS keeps no copy. Every text is written as text, so nothing in a cell
becomes a formula. No university commissions, money totals, notes or close comments.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.marker import DataPoint
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm import leads
from app.crm import service as crm
from app.db.models import CrmCase, CrmClient, CrmLeadStatus, CrmPayment
from app.memory.crypto import MemoryCipher

MONTHS = (
    "Yanvar",
    "Fevral",
    "Mart",
    "Aprel",
    "May",
    "Iyun",
    "Iyul",
    "Avgust",
    "Sentabr",
    "Oktabr",
    "Noyabr",
    "Dekabr",
)
COLUMNS = (
    ("Lid statusi", 30),
    ("Gaplashilgan sana", 18),
    ("Telefon raqami", 20),
    ("Mijoz ismi", 26),
    ("Brend", 22),
    ("Yo‘nalish", 16),
    ("Davlat", 16),
    ("Viza turi", 18),
    ("Menejer", 16),
    ("Bosqich", 30),
    ("Manba", 16),
    ("Til", 6),
    ("Narx", 12),
    ("Valyuta", 8),
    ("To‘langan (USD)", 14),
    ("Qoldiq", 12),
    ("Yopilish sababi", 20),
)
BRANDS = {"dreams": "DREAMS Visa Consulting", "goforvisa": "GO FOR VISA"}
DIRECTIONS = {"visa": "Viza", "study": "Chet elda o‘qish", "other": "Boshqa"}
SOURCES = {
    "telegram": "Telegram", "instagram": "Instagram", "facebook": "Facebook", "site": "Sayt",
    "referral": "Tavsiya bo‘yicha", "call": "Qo‘ng‘iroq", "office": "Ofisga keldi", "other": "Boshqa",
}  # fmt: skip
STAGES = {
    1: "Yangi murojaat", 2: "Maslahat belgilandi", 3: "Maslahat o‘tkazildi",
    4: "Shartnoma va oldindan to‘lov", 5: "Hujjatlar yig‘ish",
    6: "Topshirish: anketa, viza markaziga yozilish, biometriya", 7: "Qaror kutilmoqda",
    8: "Qaror olindi", 9: "Fikr va tavsiya so‘rash",
}  # fmt: skip
REASONS = {
    "expensive": "Qimmat", "competitor": "Raqobatchiga ketdi", "embassy_refusal": "Elchixona rad etdi",
    "changed_mind": "Fikridan qaytdi", "no_answer": "Javob bermayapti", "other": "Boshqa",
}  # fmt: skip
NO_STATUS = "Statussiz"
CG1_LINE = "Faqat sinov ma’lumotlari (CG-1) — только выдуманные данные"
MAX_MONTHS = 24
ROWS_WITH_LIST = 1000  # the drop-down also covers rows the owner adds by hand


DATE_FORMAT = "dd.mm.yyyy"  # Numbers shows upper case DD/YYYY literally


def month_list(start: str, end: str) -> list[tuple[int, int]]:
    """«2026-11», «2027-01» → [(2026, 11), (2026, 12), (2027, 1)]."""
    try:
        y1, m1 = (int(x) for x in start.split("-"))
        y2, m2 = (int(x) for x in end.split("-"))
        date(y1, m1, 1), date(y2, m2, 1)
    except (ValueError, TypeError):
        raise ApiError(422, "validation_error", "Enter months as YYYY-MM", {"field": "period"}) from None
    out: list[tuple[int, int]] = []
    y, m = y1, m1
    while (y, m) <= (y2, m2):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        if len(out) > MAX_MONTHS:
            raise ApiError(422, "crm_period_too_long", "At most 24 months in one file", {"field": "period"})
    if not out:
        raise ApiError(422, "validation_error", "The period ends before it starts", {"field": "period"})
    return out


def sheet_name(year: int, month: int) -> str:
    return f"{MONTHS[month - 1]} {year}"


def text(cell: Cell, value: str | None) -> None:
    """A text cell that stays text (a leading =, +, - or @ never makes it a formula)."""
    cell.value = value or ""
    cell.data_type = "s"


def money(minor: int | None, currency: str | None) -> float | None:
    if minor is None or not currency:
        return None
    return float(minor) / float(10 ** cf.EXPONENT.get(currency, 0))


async def rows_for(
    db: AsyncSession, cipher: MemoryCipher, filters: dict[str, Any]
) -> tuple[list[tuple[date, CrmCase, CrmClient]], list[CrmLeadStatus]]:
    zone = await leads.owner_zone(db)
    query = select(CrmCase)
    if not filters.get("closed"):
        query = query.where(CrmCase.closed_at.is_(None))
    if filters.get("brand"):
        query = query.where(CrmCase.brand == filters["brand"])
    if filters.get("manager_id"):
        query = query.where(CrmCase.manager_id == filters["manager_id"])
    if filters.get("lead_status_id"):
        query = query.where(CrmCase.lead_status_id == filters["lead_status_id"])
    cases = (await db.scalars(query)).all()
    clients = {c.id: c for c in (await db.scalars(select(CrmClient))).all()}
    out = [
        (leads.lead_day(case, zone), case, clients[case.client_id])
        for case in cases
        if case.client_id in clients
    ]
    out.sort(key=lambda r: (r[0], r[1].created_at))
    return out, await leads.statuses(db)


async def build(
    db: AsyncSession, cipher: MemoryCipher, start: str, end: str, filters: dict[str, Any]
) -> tuple[bytes, int]:
    months = month_list(start, end)
    rows, statuses = await rows_for(db, cipher, filters)
    by_id = {s.id: s for s in statuses}
    managers = {m.id: m.name for m in await crm.managers(db)}
    wanted = set(months)
    rows = [r for r in rows if (r[0].year, r[0].month) in wanted]

    book = Workbook()
    book.remove(book.active)
    lists = book.create_sheet("Statuslar")
    active = [s for s in statuses if not s.archived]
    for index, status in enumerate(active, start=1):
        text(lists.cell(row=index, column=1), status.name)
        text(lists.cell(row=index, column=2), status.hint)
    lists.sheet_state = "hidden"

    counts: dict[tuple[int, int], dict[str, int]] = {m: {} for m in months}
    for year, month in months:
        sheet = book.create_sheet(sheet_name(year, month))
        _header(sheet)
        line = 1
        for day, case, client in rows:
            if (day.year, day.month) != (year, month):
                continue
            line += 1
            found = by_id.get(case.lead_status_id or -1)
            name = found.name if found else NO_STATUS
            counts[(year, month)][name] = counts[(year, month)].get(name, 0) + 1
            await _row(db, cipher, sheet, line, case, client, found, managers)
        _status_list(sheet, active)
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(line, 1)}"
    _summary(book, months, counts, statuses)
    book.move_sheet("Statuslar", offset=len(book.sheetnames))  # the hidden list last
    book.active = 0
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue(), len(rows)


def _header(sheet: Worksheet) -> None:
    for column, (title, width) in enumerate(COLUMNS, start=1):
        cell = sheet.cell(row=1, column=column)
        text(cell, title)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EFEFEF")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[get_column_letter(column)].width = width


async def _row(
    db: AsyncSession,
    cipher: MemoryCipher,
    sheet: Worksheet,
    line: int,
    case: CrmCase,
    client: CrmClient,
    status: CrmLeadStatus | None,
    managers: dict[str, str],
) -> None:
    payments = (await db.scalars(select(CrmPayment).where(CrmPayment.case_id == case.id))).all()
    totals = crm.totals(case, list(payments))
    cells: list[Any] = [
        status.name if status else "",
        date.fromisoformat(case.call_date) if case.call_date else None,
        cf.format_phone(cipher.decrypt_text(client.phone_enc, client.id) or ""),
        cipher.decrypt_text(client.name_enc, client.id) or "",
        BRANDS.get(case.brand, case.brand),
        DIRECTIONS.get(case.direction, case.direction),
        case.visa_country,
        case.visa_type,
        managers.get(case.manager_id or "", ""),
        f"{case.stage}. {STAGES.get(case.stage, '')}",
        SOURCES.get(client.source, client.source),
        client.language.upper(),
        money(case.price_minor, case.price_currency),
        case.price_currency or "",
        money(totals["received_usd_minor"], "USD") if totals["received_usd_minor"] else None,
        money(totals["balance_minor"], case.price_currency),
        REASONS.get(case.close_reason or "", "") if case.closed_at else "",
    ]
    for column, value in enumerate(cells, start=1):
        cell = sheet.cell(row=line, column=column)
        if isinstance(value, str):
            text(cell, value)
        elif isinstance(value, date):
            cell.value = value
            cell.number_format = DATE_FORMAT
        else:
            cell.value = value
            if value is not None:
                cell.number_format = "#,##0.##"


def _status_list(sheet: Worksheet, statuses: list[CrmLeadStatus]) -> None:
    """The drop-down on «Lid statusi» and one fill rule per status (Excel and Google Sheets read both)."""
    column = "A"
    span = f"{column}2:{column}{ROWS_WITH_LIST}"
    if statuses:
        check = DataValidation(type="list", formula1=f"=Statuslar!$A$1:$A${len(statuses)}", allow_blank=True)
        check.error = "Ro‘yxatdan tanlang"
        check.errorTitle = "Lid statusi"
        sheet.add_data_validation(check)
        check.add(span)
    for status in statuses:
        fill, ink = cf.LEAD_COLORS.get(status.color, cf.LEAD_COLORS["gray"])
        literal = '"' + status.name.replace('"', '""') + '"'
        sheet.conditional_formatting.add(
            span,
            CellIsRule(
                operator="equal",
                formula=[literal],
                fill=PatternFill("solid", start_color=fill, end_color=fill, bgColor=fill),
                font=Font(color=ink),
            ),
        )


def _summary(
    book: Workbook,
    months: list[tuple[int, int]],
    counts: dict[tuple[int, int], dict[str, int]],
    statuses: list[CrmLeadStatus],
) -> None:
    sheet = book.create_sheet("Jami")
    text(sheet.cell(row=1, column=1), CG1_LINE)
    sheet.cell(row=1, column=1).font = Font(bold=True, color="B45F06")
    header = ["Lid statusi", *(sheet_name(y, m) for y, m in months), "Jami"]
    for column, title in enumerate(header, start=1):
        cell = sheet.cell(row=3, column=column)
        text(cell, title)
        cell.font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(column)].width = 32 if column == 1 else 14
    names = [s.name for s in statuses if not s.archived]
    used = {name for month in counts.values() for name in month}
    names += [s.name for s in statuses if s.archived and s.name in used]
    if NO_STATUS in used:
        names.append(NO_STATUS)
    colors = {s.name: s.color for s in statuses}
    line = 3
    for name in names:
        line += 1
        cell = sheet.cell(row=line, column=1)
        text(cell, name)
        if name in colors:
            fill, ink = cf.LEAD_COLORS.get(colors[name], cf.LEAD_COLORS["gray"])
            cell.fill = PatternFill("solid", fgColor=fill)
            cell.font = Font(color=ink)
        total = 0
        for column, month in enumerate(months, start=2):
            value = counts[month].get(name, 0)
            total += value
            sheet.cell(row=line, column=column, value=value)
        sheet.cell(row=line, column=len(months) + 2, value=total).font = Font(bold=True)
    line += 1
    text(sheet.cell(row=line, column=1), "Jami")
    sheet.cell(row=line, column=1).font = Font(bold=True)
    for column in range(2, len(months) + 3):
        value = sum(int(sheet.cell(row=r, column=column).value or 0) for r in range(4, line))
        sheet.cell(row=line, column=column, value=value).font = Font(bold=True)
    if names:
        chart = BarChart()
        chart.type = "bar"
        chart.title = "Lidlar statuslar bo‘yicha"
        chart.x_axis.title = "Lid statusi"  # the category axis: one bar per status, its name beside it
        chart.y_axis.title = "Lidlar soni"  # the value axis: how many leads
        chart.x_axis.delete = False  # openpyxl 3.1 hides both axes unless told otherwise
        chart.y_axis.delete = False
        chart.y_axis.majorGridlines = None
        chart.legend = None
        data = Reference(sheet, min_col=len(months) + 2, min_row=3, max_row=3 + len(names))
        labels = Reference(sheet, min_col=1, min_row=4, max_row=3 + len(names))
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(labels)
        for index, name in enumerate(names):  # each bar in its status colour, as in the table
            fill = cf.LEAD_COLORS.get(colors.get(name, "gray"), cf.LEAD_COLORS["gray"])[0]
            point = DataPoint(idx=index)
            point.graphicalProperties.solidFill = fill
            point.graphicalProperties.line.solidFill = fill
            chart.series[0].dPt.append(point)
        chart.height = max(7.5, 0.6 * len(names) + 3)
        chart.width = 18
        sheet.add_chart(chart, f"{get_column_letter(len(months) + 4)}3")
    sheet.freeze_panes = "B4"
