"""CSV parsing + row validation. Pure functions; no database access."""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date as Date, datetime
from decimal import Decimal, InvalidOperation

from app.models import PaymentMethod
from app.services.sanitize import clean_text

MAX_BYTES = 2_000_000
MAX_ROWS = 2000
MAX_AMOUNT = Decimal("10000000")

ALIASES = {
    "date": ["date", "transaction date", "txn date", "posted date", "value date"],
    "amount": ["amount", "debit", "withdrawal", "value", "amt"],
    "merchant": ["merchant", "payee", "vendor", "name", "narration", "store"],
    "description": ["description", "memo", "notes", "details", "remarks", "note"],
    "payment_method": ["payment_method", "payment method", "method", "mode", "payment mode"],
}
DATE_FORMATS = {"iso": ["%Y-%m-%d"], "dmy": ["%d/%m/%Y", "%d-%m-%Y"], "mdy": ["%m/%d/%Y", "%m-%d-%Y"]}
PAYMENT_ALIASES = {"credit card": "card", "debit card": "card", "card": "card", "cash": "cash",
                   "upi": "upi", "gpay": "upi", "phonepe": "upi", "paytm": "upi",
                   "bank_transfer": "bank_transfer", "bank transfer": "bank_transfer",
                   "neft": "bank_transfer", "imps": "bank_transfer", "netbanking": "bank_transfer"}


class CsvError(ValueError):
    pass


@dataclass
class ParsedRow:
    line: int
    date: Date | None = None
    amount: Decimal | None = None
    merchant: str = ""
    description: str = ""
    payment_method: PaymentMethod = PaymentMethod.other
    errors: list[str] = field(default_factory=list)


_CURRENCY = re.compile(r"(?i)\b(?:rs|inr|usd|eur|gbp)\b\.?|[\u20b9$\u20ac\u00a3]")
_NUMBER = re.compile(r"[-+(]?\s*(?:\d[\d,]*(?:\.\d+)?|\.\d+)\)?")


def parse_amount(raw: str) -> Decimal:
    s = _CURRENCY.sub("", raw).strip()
    if not s:
        raise ValueError("amount is empty")
    if not _NUMBER.fullmatch(s):  # reject junk like "12abc34" instead of guessing
        raise ValueError(f"'{raw}' is not a valid amount")
    if s[0] in "-(":
        raise ValueError("amount must be greater than 0 (credits and refunds are not supported)")
    v = Decimal(s.lstrip("+").replace(",", "").strip())
    if v <= 0:
        raise ValueError("amount must be greater than 0")
    if v > MAX_AMOUNT:
        raise ValueError("amount is too large")
    if v != v.quantize(Decimal("0.01")):
        raise ValueError("amount has more than 2 decimal places")
    return v


def parse_date(raw: str, date_format: str) -> Date:
    raw = raw.strip()
    for fmt in DATE_FORMATS[date_format]:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    hint = {"iso": "YYYY-MM-DD", "dmy": "DD/MM/YYYY", "mdy": "MM/DD/YYYY"}[date_format]
    raise ValueError(f"'{raw}' is not a valid date (expected {hint})")


def parse_csv(content: bytes, date_format: str = "iso") -> list[ParsedRow]:
    if date_format not in DATE_FORMATS:
        raise CsvError("date_format must be one of: iso, dmy, mdy")
    if len(content) > MAX_BYTES:
        raise CsvError("File is larger than 2 MB")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvError("File must be UTF-8 encoded text")
    try:
        sample = text[:4096]
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample.strip() else csv.excel
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        header = next(reader)
    except StopIteration:
        raise CsvError("File is empty")
    cols = [h.strip().lower() for h in header]
    idx: dict[str, int] = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in cols:
                idx[key] = cols.index(n)
                break
    missing = [k for k in ("date", "amount") if k not in idx]
    if missing or ("merchant" not in idx and "description" not in idx):
        raise CsvError("Missing required columns. Need: date, amount, and merchant (or description). "
                       f"Found: {', '.join(c for c in cols if c)}")

    rows: list[ParsedRow] = []
    for line_no, rec in enumerate(reader, start=2):
        if not any(c.strip() for c in rec):
            continue
        if len(rows) >= MAX_ROWS:
            raise CsvError(f"File has more than {MAX_ROWS} rows. Split it into smaller files.")
        get = lambda k: rec[idx[k]] if k in idx and idx[k] < len(rec) else ""
        row = ParsedRow(line=line_no)
        try:
            row.date = parse_date(get("date"), date_format)
        except ValueError as e:
            row.errors.append(str(e))
        try:
            row.amount = parse_amount(get("amount"))
        except ValueError as e:
            row.errors.append(str(e))
        row.description = clean_text(get("description"), 300)
        row.merchant = clean_text(get("merchant"), 120) or clean_text(row.description, 40)
        if not row.merchant:
            row.errors.append("merchant or description is required")
        pm = PAYMENT_ALIASES.get(get("payment_method").strip().lower(), "other")
        row.payment_method = PaymentMethod(pm)
        rows.append(row)
    if not rows:
        raise CsvError("No data rows found")
    return rows
