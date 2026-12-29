from collections import defaultdict
from io import BytesIO

from pydantic import ValidationError
from pypdf import PageObject, PdfReader
from pypdf.errors import PyPdfError

from ..trades.schemas import Trade
from .schemas import InterConfirmation, InterPage, InterTrade

_COLUMNS = {field.alias for field in InterTrade.model_fields.values()}


class InterParserError(ValueError):
    pass


def _read_page(page: PageObject) -> InterPage:
    # pypdf supplies the cells separately. Group by baseline, then use this
    # page's headings to identify the cells, regardless of column order.
    rows = defaultdict(list)

    def collect(text, cm, tm, font, size):
        if cell := " ".join(text.split()):
            x, y = tm[4:6]
            rows[round(y, 1)].append((x, cell))

    text = " ".join(page.extract_text(visitor_text=collect).split())
    header = {}
    trades = []
    for _, cells in sorted(rows.items(), reverse=True):
        labels = {value for _, value in cells}
        if len(labels & _COLUMNS) >= 2:
            if not labels.issuperset(_COLUMNS):
                raise ValueError("Incomplete header")
            header = dict(cells)
            continue
        if not header:
            if labels & {"Buy", "Sell"}:
                raise ValueError("No header for execution")
            continue
        row = {}
        for x, value in cells:
            column = header[min(header, key=lambda left: abs(left - x))]
            if column in _COLUMNS:
                if column in row:
                    raise ValueError("Ambiguous cell")
                row[column] = value
        # Notes and charge lines do not contain a trade action or ticker.
        if "Action" in row or ("Symbol" in row and len(row) > 1):
            trades.append(row)
    if header and not trades:
        raise ValueError("Empty trade table")
    return InterPage.model_validate({"text": text, "trades": trades})


def parse_confirmation(pdf: bytes) -> list[Trade]:
    if not pdf.startswith(b"%PDF-"):
        raise InterParserError("Envie uma confirmação de negociação do Inter em PDF.")
    try:
        pages = PdfReader(BytesIO(pdf)).pages
        extracted = []
        for number, page in enumerate(pages, 1):
            try:
                extracted.append(_read_page(page))
            except ValueError:
                raise InterParserError(
                    f"Não foi possível identificar as negociações na página {number}."
                ) from None
    except InterParserError:
        raise
    except (PyPdfError, ValueError, OSError, KeyError, IndexError) as exc:
        raise InterParserError("Não foi possível ler o PDF do Inter.") from exc

    try:
        confirmation = InterConfirmation(pages=extracted)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        raise InterParserError(error["msg"]) from None
    return [trade for page in confirmation.pages for trade in page.trades]
