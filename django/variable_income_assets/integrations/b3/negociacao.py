from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import ValidationError

from ..trades.schemas import Trade
from ._workbook import WorkbookSource, open_workbook
from .parser import PROJECT_ROOT, B3ParserError
from .schemas import COMPRA_VENDA_LABELS, B3StockPosition, B3Trade

ACOES_SHEET = "Acoes"
FII_SHEET = "Fundo de Investimento"
ETF_SHEET = "ETF"
NEGOCIACAO_SHEET = "Negociação"
NEGOCIACAO_GLOB_PATTERN = "negociacao-*.xlsx"

POSICAO_REQUIRED_HEADERS = (
    "Produto",
    "Código de Negociação",
    "Tipo",
    "Quantidade",
    "Preço de Fechamento",
    "Valor Atualizado",
)

NEGOCIACAO_REQUIRED_HEADERS = tuple(field.alias for field in B3Trade.model_fields.values())


def resolve_negociacao_path(source: WorkbookSource | None) -> WorkbookSource:
    if isinstance(source, bytes):
        return source
    if source is not None:
        return Path(source)
    candidates = sorted(
        PROJECT_ROOT.glob(NEGOCIACAO_GLOB_PATTERN),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise B3ParserError(f"no {NEGOCIACAO_GLOB_PATTERN} found in {PROJECT_ROOT}")
    return candidates[0]


def _is_blank(value) -> bool:
    if value is None:
        return True
    return bool(isinstance(value, str) and value.strip() in ("", "-"))


def _to_optional_str(value) -> str | None:
    if _is_blank(value):
        return None
    return str(value).strip()


def _to_required_str(value, *, column: str, row_index: int) -> str:
    if _is_blank(value):
        raise B3ParserError(f"row {row_index}: required column {column!r} is blank")
    return str(value).strip()


def _to_required_decimal(value, *, column: str, row_index: int) -> Decimal:
    if _is_blank(value):
        raise B3ParserError(f"row {row_index}: required column {column!r} is blank")
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise B3ParserError(
            f"row {row_index}: could not parse decimal in {column!r}: {value!r}"
        ) from exc


def _to_optional_decimal(value) -> Decimal | None:
    if _is_blank(value):
        return None
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None


def _build_header_index(header_row: tuple, *, required: tuple[str, ...]) -> dict[str, int]:
    index: dict[str, int] = {}
    for i, cell in enumerate(header_row):
        if cell is None:
            continue
        index[str(cell).strip()] = i

    for header in required:
        if header not in index:
            raise B3ParserError(f"missing column: {header}")

    return index


def _parse_positions_sheet(
    path: WorkbookSource, *, sheet_name: str, asset_type: str, required_tipo: str | None = None
) -> list[B3StockPosition]:
    workbook = open_workbook(path)
    try:
        if sheet_name not in workbook.sheetnames:
            if sheet_name == ETF_SHEET:
                return []
            raise B3ParserError(f"sheet {sheet_name!r} not found")

        sheet = workbook[sheet_name]
        rows = sheet.iter_rows(values_only=True)
        try:
            header_row = next(rows)
        except StopIteration as exc:
            raise B3ParserError(f"empty sheet {sheet_name!r}") from exc

        h = _build_header_index(header_row, required=POSICAO_REQUIRED_HEADERS)
        positions: list[B3StockPosition] = []
        for row_index, row in enumerate(rows, start=2):
            produto = row[h["Produto"]] if h["Produto"] < len(row) else None
            if _is_blank(produto):
                continue

            tipo = _to_optional_str(row[h["Tipo"]])
            if required_tipo is not None and tipo != required_tipo:
                continue

            positions.append(
                B3StockPosition(
                    type=asset_type,
                    code=_to_required_str(
                        row[h["Código de Negociação"]],
                        column="Código de Negociação",
                        row_index=row_index,
                    ),
                    description=_to_required_str(
                        produto, column="Produto", row_index=row_index
                    ),
                    tipo=tipo,
                    quantity=_to_required_decimal(
                        row[h["Quantidade"]], column="Quantidade", row_index=row_index
                    ),
                    closing_price=_to_optional_decimal(row[h["Preço de Fechamento"]]),
                    current_value=_to_optional_decimal(row[h["Valor Atualizado"]]),
                )
            )
        return positions
    finally:
        workbook.close()


def parse_stock_positions(path: WorkbookSource, *, asset_type: str) -> list[B3StockPosition]:
    return _parse_positions_sheet(path, sheet_name=ACOES_SHEET, asset_type=asset_type)


def parse_fii_positions(path: WorkbookSource, *, asset_type: str) -> list[B3StockPosition]:
    return _parse_positions_sheet(path, sheet_name=FII_SHEET, asset_type=asset_type)


def parse_international_etf_positions(
    path: WorkbookSource, *, asset_type: str
) -> list[B3StockPosition]:
    return _parse_positions_sheet(
        path, sheet_name=ETF_SHEET, asset_type=asset_type, required_tipo="Internacional"
    )


def parse_negotiations(path: WorkbookSource) -> list[Trade]:
    workbook = open_workbook(path)
    try:
        if NEGOCIACAO_SHEET not in workbook.sheetnames:
            raise B3ParserError(f"sheet {NEGOCIACAO_SHEET!r} not found")

        sheet = workbook[NEGOCIACAO_SHEET]
        rows = sheet.iter_rows(values_only=True)

        try:
            header_row = next(rows)
        except StopIteration as exc:
            raise B3ParserError(f"empty sheet {NEGOCIACAO_SHEET!r}") from exc

        h = _build_header_index(header_row, required=NEGOCIACAO_REQUIRED_HEADERS)
        negotiations: list[Trade] = []

        for row_index, row in enumerate(rows, start=2):
            cells = {
                name: row[h[name]] for name in NEGOCIACAO_REQUIRED_HEADERS if h[name] < len(row)
            }
            if _is_blank(cells.get("Código de Negociação")):
                continue
            label = str(cells.get("Tipo de Movimentação") or "").strip()
            if label not in COMPRA_VENDA_LABELS:
                continue
            try:
                negotiations.append(B3Trade.model_validate(cells))
            except ValidationError as exc:
                column = exc.errors(include_input=False)[0]["loc"][0]
                raise B3ParserError(f"row {row_index}: invalid value in {column!r}") from None

        return negotiations
    finally:
        workbook.close()
