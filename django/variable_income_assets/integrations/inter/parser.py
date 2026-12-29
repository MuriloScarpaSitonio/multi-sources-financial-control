import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from ..b3.schemas import B3FixedIncomeAction, B3StockNegotiation

_HEADER = (
    "Symbol Security A/CType Action Execution Time Quantity Price Trade Date Settle Date Capacity"
)
_PAGE = re.compile(r"\bPage (\d+) of (\d+)\b")
_EXECUTION = re.compile(r"\b(?:Buy|Sell) \d{1,2}:\d{2}:\d{2} [AP]M\b")
_NET = re.compile(r"Net Amount \(?\$[\d,.]+\)?")


class InterParserError(ValueError):
    pass


def extract_pages(pdf: bytes) -> list[str]:
    if not pdf.startswith(b"%PDF-"):
        raise InterParserError("Envie uma confirmação de negociação do Inter em PDF.")
    try:
        return [page.extract_text() for page in PdfReader(BytesIO(pdf)).pages]
    except (PyPdfError, ValueError, OSError, KeyError, IndexError) as exc:
        raise InterParserError("Não foi possível ler o PDF do Inter.") from exc


def _fill(lines: list[str]) -> B3StockNegotiation:
    # Security descriptions may wrap. Read the execution columns from the right.
    if len(_EXECUTION.findall(" ".join(lines))) != 1:
        raise ValueError
    action, _, _, qty, price, trade_date, _, _ = lines[-8:]
    quantity = Decimal(qty.replace(",", ""))
    unit_price = Decimal(price.replace(",", ""))
    if (
        len(lines) < 10
        or not re.fullmatch(r"[A-Z0-9.\-/]+", lines[0])
        or not quantity.is_finite()
        or not unit_price.is_finite()
        or not quantity
        or unit_price <= 0
        or (action == "Buy" and quantity < 0)
    ):
        raise ValueError
    return B3StockNegotiation(
        code=lines[0],
        action={"Buy": B3FixedIncomeAction.BUY, "Sell": B3FixedIncomeAction.SELL}[action],
        operation_date=datetime.strptime(trade_date, "%m/%d/%Y").date(),
        quantity=abs(quantity),
        price=unit_price,
    )


def parse_pages(pages: list[str]) -> list[B3StockNegotiation]:
    # pypdf may put each cell on its own line or join an entire table row.
    pages = [" ".join(page.split()) for page in pages]
    text = " ".join(pages)
    if not all(
        label in text for label in ("Inter Securities", "DriveWealth", "Transaction Confirmation")
    ):
        raise InterParserError("O PDF não é uma confirmação de negociação do Inter.")
    fills = []
    numbered = _PAGE.search(text)
    for page, table in enumerate(pages, 1):
        if not table or (numbered and _PAGE.findall(table) != [(str(page), str(len(pages)))]):
            raise InterParserError(f"Página {page} ausente, ilegível ou fora de sequência.")
        if (
            not _EXECUTION.search(table)
            and "Symbol Security" not in table
            and "Principal Amount" not in table
        ):
            continue
        try:
            body = _PAGE.split(table.split(_HEADER, 1)[1], maxsplit=1)[0].strip()
            *rows, remainder = _NET.split(body)
            if not rows or remainder.strip():
                raise ValueError
            for row in rows:
                execution, _ = row.split("Principal Amount")
                fills.append(_fill(execution.split()))
        except (ValueError, KeyError, IndexError, InvalidOperation) as exc:
            raise InterParserError(
                f"Não foi possível identificar as negociações na página {page}."
            ) from exc
    if not fills:
        raise InterParserError("Nenhuma negociação encontrada no PDF do Inter.")
    return fills


def parse_confirmation(pdf: bytes) -> list[B3StockNegotiation]:
    return parse_pages(extract_pages(pdf))
