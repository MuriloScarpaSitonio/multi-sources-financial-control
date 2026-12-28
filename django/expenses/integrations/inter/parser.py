"""Read Inter's BRL card CSV and checking OFX without consulting the database."""

import csv
import datetime as dt
import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from html import unescape
from io import StringIO

from dateutil.relativedelta import relativedelta
from rest_framework.exceptions import ValidationError

from expenses.choices import CREDIT_CARD_SOURCE, PIX_SOURCE

DEBIT_SOURCE = "Cartão de débito"
CARD_HEADER = ["Data", "Lançamento", "Categoria", "Tipo", "Valor"]
INVESTMENTS = {
    "credito b3",
    "credito b3 btb",
    "credito evento b3",
    "vencimento renda fixa",
    "vencimento eventos rf",
    "resgate",
    "debito b3",
    "debito b3 btb",
    "debito online td",
    "debito renda fixa",
    "debito conta global de inv",
    "debito iof conta global de inv",
}
BILL = "Pagamento da fatura"
CREDIT = "Entrada ou estorno"


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


@dataclass(frozen=True)
class Entry:
    file: str
    external_id: str
    date: dt.date
    original: str
    amount: Decimal
    source: str
    name: str
    reason: str = ""
    hint: str = ""
    number: int = 1
    count: int = 1

    @property
    def merchant(self) -> str:
        return normalize(self.name)

    @property
    def expense_date(self) -> dt.date:
        return self.date + relativedelta(months=self.number - 1)

    @property
    def installments(self) -> int:
        return self.count if self.number == 1 else 1


def _decode(raw: bytes) -> str:
    if b"\x00" in raw:
        raise ValidationError("Formato de arquivo inválido.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise ValidationError("Não foi possível ler o arquivo do Inter.") from exc


def _card_name(original: str) -> str:
    # Inter pads the merchant to 23 columns before adding the city and state/country.
    name = original
    if len(original) in (39, 40) and re.search(r" [A-Za-z]{2,3}$", original):
        name = original[:23]
    name = re.sub(r"\b\d{1,2}[A-Za-z]{3} \d{1,2}h\d{2}min\b", "", name)
    return " ".join(name.split()) or original


def parse_card(raw: bytes) -> list[Entry]:
    reader = csv.reader(StringIO(_decode(raw)), strict=True)
    entries: list[Entry] = []
    occurrences: Counter[str] = Counter()
    try:
        if next(reader, None) != CARD_HEADER:
            raise ValidationError({"card": "Selecione o CSV da fatura. Para o extrato, use OFX."})
        for row in reader:
            if not row:
                continue
            day, original, hint, kind, value = (field.strip() for field in row)
            purchased = dt.datetime.strptime(day, "%d/%m/%Y").date()
            value = "".join(value.split()).replace("R$", "")
            if (
                not original
                or len(original) > 300
                or len(value) > 25
                or not re.fullmatch(r"-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}", value)
            ):
                raise ValueError
            amount = Decimal(value.replace(".", "").replace(",", "."))
            number = count = 1
            match = re.fullmatch(r"Parcela (\d{1,3})/(\d{1,3})", kind, re.I)
            if match:
                number, count = map(int, match.groups())
                if not 1 <= number <= count or count < 2:
                    raise ValueError
                if purchased.year * 12 + purchased.month + count - 1 > dt.date.max.year * 12 + 12:
                    raise ValueError
            elif "parcela" in normalize(kind):
                raise ValueError
            label = normalize(original)
            # Inter can export automatic bill payments with either sign.
            reason = ""
            if label == "pagto debito automatico":
                reason = BILL
            elif amount <= 0:
                reason = CREDIT
            identity = f"{purchased}|{amount}|{number}/{count}|{label}"
            occurrences[identity] += 1
            key = hashlib.sha256(f"{identity}|{occurrences[identity]}".encode()).hexdigest()
            entries.append(
                Entry(
                    file="card",
                    external_id=f"card:{key}",
                    date=purchased,
                    original=original,
                    amount=amount,
                    source=CREDIT_CARD_SOURCE,
                    name=_card_name(original),
                    reason=reason,
                    hint=hint,
                    number=number,
                    count=count,
                )
            )
    except (ValueError, csv.Error) as exc:
        raise ValidationError({"card": f"Fatura inválida na linha {reader.line_num}."}) from exc
    if not entries:
        raise ValidationError({"card": "Fatura sem lançamentos."})
    return entries


def _checking_fields(memo: str, amount: Decimal) -> tuple[str, str, str]:
    prefix, _, detail = memo.partition(":")
    label = normalize(prefix)
    name = detail.strip().strip('"') or memo
    if amount >= 0:
        return "", name, "Investimento" if label in INVESTMENTS else CREDIT
    if label in INVESTMENTS:
        return "", name, "Investimento"
    if label == "pagamento efetuado" and "fatura cartao inter" in normalize(detail):
        return "", name, BILL
    if label == "pix enviado":
        name = re.sub(r"^(?:Cp\s*:\s*\d+\s*-\s*|[\d ]+\s+)", "", name, flags=re.I)
        return PIX_SOURCE, name or memo, ""
    if label == "compra no debito":
        return DEBIT_SOURCE, re.sub("^No estabelecimento ", "", name, flags=re.I) or memo, ""
    return "", name, ""


def parse_checking(raw: bytes) -> list[Entry]:
    # OFX 1.02 uses SGML. Field values can end at the next tag without a closing tag.
    text = _decode(raw)
    if (
        not re.search(r"<BANKID>\s*0?77\s*<", text)
        or not re.search(r"<CURDEF>\s*BRL\s*<", text)
        or text.count("<BANKTRANLIST>") != 1
        or "</OFX>" not in text
    ):
        raise ValidationError({"checking": "Selecione o extrato OFX do Inter em reais."})
    entries: list[Entry] = []
    seen: set[str] = set()
    for index, block in enumerate(text.split("<STMTTRN>")[1:], 1):
        fields, close, _ = block.partition("</STMTTRN>")
        info = dict(re.findall(r"<(\w+)>\s*([^<]*)", fields))
        key = info.get("FITID", "").strip()
        memo = unescape(info.get("MEMO", "").strip())
        value = info.get("TRNAMT", "").strip()
        if (
            not close
            or not key
            or len(key) > 255
            or key.startswith("card:")
            or key in seen
            or not memo
            or len(memo) > 1000
            or "\x00" in memo
            or not re.fullmatch(r"-?\d{1,16}(?:\.\d{1,2})?", value)
        ):
            raise ValidationError({"checking": f"Lançamento OFX inválido ou repetido ({index})."})
        seen.add(key)
        try:
            posted = dt.datetime.strptime(info.get("DTPOSTED", "")[:8], "%Y%m%d").date()
        except ValueError as exc:
            raise ValidationError({"checking": f"Data inválida no lançamento {index}."}) from exc
        amount = Decimal(value)
        source, name, reason = _checking_fields(memo, amount)
        entries.append(
            Entry(
                file="checking",
                external_id=key,
                date=posted,
                original=memo,
                amount=-amount,
                source=source,
                name=name[:300],
                reason=reason,
            )
        )
    if not entries:
        raise ValidationError({"checking": "Extrato sem lançamentos."})
    return entries
