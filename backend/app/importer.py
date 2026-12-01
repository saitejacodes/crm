"""Bringing in the members the gym already has: from an Excel/CSV copy of the register, or typed in.

Two steps, always: `check` (a dry run that changes nothing and says what would happen, row by row),
then `commit` (all rows or none). Imported plans carry no money: the cash was taken before the app,
so they never count as revenue.
"""
import base64
import binascii
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .schemas import _clean_phone

MAX_ROWS = 1000
MAX_B64 = 3_000_000  # about 2 MB of file

TEMPLATE_COLUMNS = [
    "name*", "phone*", "machine_user_id", "plan*", "paid_till*", "joined_on", "sex", "father_or_husband_name",
    "dob", "height_cm", "weight_kg", "address", "preferred_timing", "purpose", "last_amount_paid", "notes",
]

# what people actually write at the top of a register column -> our field
HEADER_ALIASES = {
    "name": ["name", "member name", "member", "full name", "customer name", "naam"],
    "phone": ["phone", "mobile", "mobile number", "mobile no", "phone number", "phone no", "cell", "contact",
              "contact number", "whatsapp", "ph no"],
    "machine_user_id": ["machine user id", "machine id", "user id", "userid", "biometric id", "enroll id",
                        "enrollment id", "emp id", "pin", "id on machine", "finger id"],
    "plan": ["plan", "package", "membership", "plan name", "duration", "months"],
    "paid_till": ["paid till", "valid till", "valid upto", "valid up to", "expiry", "expiry date", "end date",
                  "due date", "expires on", "till", "renewal date"],
    "joined_on": ["joined on", "joining date", "date of joining", "doj", "join date", "start date", "admission date"],
    "sex": ["sex", "gender"],
    "father_or_husband_name": ["father or husband name", "father husband name", "father name", "husband name",
                               "guardian", "guardian name", "s o", "w o", "c o"],
    "dob": ["dob", "date of birth", "birth date", "birthday"],
    "height_cm": ["height cm", "height"],
    "weight_kg": ["weight kg", "weight"],
    "address": ["address", "residence", "area"],
    "preferred_timing": ["preferred timing", "timing", "timings", "batch", "slot", "time"],
    "purpose": ["purpose", "goal", "reason"],
    "last_amount_paid": ["last amount paid", "amount paid", "amount", "fee", "fees", "paid", "last paid"],
    "notes": ["notes", "note", "remarks", "remark", "comments"],
}
_HEADER = {alias: f for f, aliases in HEADER_ALIASES.items() for alias in aliases}

# plan words -> plan length in days (matched to the gym's plan of that length)
PLAN_ALIASES = {
    30: ["monthly", "month", "1 month", "1 months", "1m", "1 mon", "one month", "30 days"],
    90: ["quarterly", "quarter", "3 months", "3 month", "3m", "3 mon", "three months", "90 days"],
    180: ["half yearly", "half-yearly", "halfyearly", "half year", "6 months", "6 month", "6m", "six months",
          "180 days"],
    365: ["yearly", "annual", "annually", "year", "1 year", "12 months", "12 month", "12m", "one year", "365 days"],
}
_PLAN_DAYS = {a: d for d, aliases in PLAN_ALIASES.items() for a in aliases}


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def header_field(h) -> str | None:
    n = _norm(str(h).replace("*", ""))
    return n.replace(" ", "_") if n.replace(" ", "_") in HEADER_ALIASES else _HEADER.get(n)


# ---------------- cell parsing ----------------

EXCEL_EPOCH = date(1899, 12, 30)
DATE_FORMATS = ["%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y", "%d.%m.%y",
                "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d %b %y", "%d %B %Y", "%d-%B-%Y"]


def parse_date(v) -> date | None:
    """Indian registers write the day first: 05-03-2026 is 5 March. Accepts Excel dates and serials too.
    Raises ValueError if there is something there that isn't a date."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if isinstance(v, (int, float)) or re.fullmatch(r"\d{5}(\.0+)?", s):
        n = int(float(s))
        if 20000 <= n <= 80000:  # Excel day number (1954 - 2119)
            return EXCEL_EPOCH + timedelta(days=n)
        raise ValueError(f"'{s}' is not a date")
    s = re.sub(r"\s+", " ", s.split(" 00:00")[0])
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{s}' is not a date (write it like 31-12-2026)")


def parse_phone(v) -> str:
    """10 digits. Copes with +91 / 0 prefixes, spaces, and Excel turning 9876543210 into 9.87654E+09
    or 9876543210.0."""
    if v is None:
        return ""
    if isinstance(v, float):
        v = f"{v:.0f}"
    s = str(v).strip()
    if re.fullmatch(r"\d(\.\d+)?[eE]\+?\d+", s):
        s = f"{float(s):.0f}"  # precision may already be lost; the 10-digit check below still applies
    s = re.sub(r"\.0+$", "", s)
    s = _clean_phone(s)
    return s[1:] if len(s) == 11 and s.startswith("0") else s


def clean_name(v) -> str:
    s = " ".join(str(v or "").split())[:120]
    # registers are often all capitals; leave mixed case ("McDonald", "D'Souza") as written
    return s.title() if s.isupper() or s.islower() else s


def _text(v, n: int) -> str | None:
    s = " ".join(str(v).split()) if v is not None else ""
    return s[:n] or None


def _int(v) -> int | None:
    if v is None or str(v).strip() == "":
        return None
    s = re.sub(r"[^\d.]", "", str(v))
    if not s:
        raise ValueError(f"'{v}' is not a number")
    return int(float(s))


def _pin(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        v = f"{v:.0f}"
    return re.sub(r"\.0+$", "", str(v).strip())


# ---------------- reading the file ----------------

class FileProblem(ValueError):
    pass


def read_file(filename: str, content_b64: str) -> list[dict]:
    """Rows of {field: raw value}, keyed by our field names. Unknown columns are dropped."""
    if len(content_b64) > MAX_B64:
        raise FileProblem("The file is too big. Keep it under 2 MB (save just the members sheet).")
    try:
        data = base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError):
        raise FileProblem("Couldn't read the file. Try choosing it again.")
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")) or data[:2] == b"PK":
        table = _xlsx_rows(data)
    elif name.endswith(".xls"):
        raise FileProblem("Old .xls files can't be read. In Excel: File, Save As, choose .xlsx or CSV.")
    else:
        table = _csv_rows(data)
    # the header is the first row that names a name and a phone column
    for i, row in enumerate(table[:20]):
        fields = [header_field(c) if c is not None else None for c in row]
        if "name" in fields and "phone" in fields:
            break
    else:
        raise FileProblem("Couldn't find the header row. The first row needs columns called name and phone.")
    out = []
    for row in table[i + 1:]:
        if all(c is None or str(c).strip() == "" for c in row):
            continue
        rec = {}
        for f, c in zip(fields, row):
            if f and f not in rec:
                rec[f] = c
        out.append(rec)
        if len(out) > MAX_ROWS:
            raise FileProblem(f"More than {MAX_ROWS} members in one file. Split it into two files.")
    return out


def _csv_rows(data: bytes) -> list[list]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [[c if c.strip() else None for c in r] for r in csv.reader(io.StringIO(text), dialect)]


def _xlsx_rows(data: bytes) -> list[list]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise FileProblem("Couldn't open this Excel file. Save it again as .xlsx or CSV and retry.")
    ws = wb.worksheets[0]
    rows = []
    for r in ws.iter_rows(values_only=True):
        rows.append(list(r))
        if len(rows) > MAX_ROWS + 25:
            break
    wb.close()
    return rows


# ---------------- one row ----------------

@dataclass
class Row:
    row: int
    raw: dict
    name: str = ""
    phone: str = ""
    machine_user_id: str = ""
    plan_id: int | None = None
    plan_name: str | None = None
    paid_till: date | None = None
    joined_on: date | None = None
    extra: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    action: str = "add"  # add | update
    member_id: int | None = None
    keep_dates: bool = False  # the owner already corrected this member's end date in the app
    machine_name: str | None = None


def match_plan(raw, plans) -> tuple[int | None, str | None]:
    n = _norm(raw)
    if not n:
        return None, None
    for p in plans:
        if _norm(p.name) == n:
            return p.id, p.name
    days = _PLAN_DAYS.get(n)
    if days is None and (m := re.fullmatch(r"(\d{1,2}) ?(m|mo|mon|month|months)", n)):
        months = int(m.group(1))
        for p in plans:  # a month plan of that length first ("2 months" -> a 2-month plan)
            if getattr(p, "duration_months", None) == months:
                return p.id, p.name
        days = {1: 30, 3: 90, 6: 180, 12: 365}.get(months)
    for p in plans:
        if days and p.duration_days == days:
            return p.id, p.name
    return None, None


GENDERS = {"m": "male", "male": "male", "f": "female", "female": "female", "o": "other", "other": "other"}


def parse_row(i: int, raw: dict, plans) -> Row:
    r = Row(row=i, raw={k: (str(v) if v is not None else "") for k, v in raw.items()})
    r.name = clean_name(raw.get("name"))
    if len(r.name) < 2:
        r.errors.append("Name is missing")
    r.phone = parse_phone(raw.get("phone"))
    if not r.phone:
        r.errors.append("Phone is missing")
    elif not re.fullmatch(r"[6-9]\d{9}", r.phone):
        r.errors.append(f"Phone '{raw.get('phone')}' is not a 10-digit mobile number")
    r.machine_user_id = _pin(raw.get("machine_user_id"))
    if r.machine_user_id and not re.fullmatch(r"[A-Za-z0-9]{1,20}", r.machine_user_id):
        r.errors.append(f"Machine ID '{r.machine_user_id}' can only have letters and numbers")
    r.plan_id, r.plan_name = match_plan(raw.get("plan"), plans)
    if not str(raw.get("plan") or "").strip():
        r.errors.append("Plan is missing")
    elif r.plan_id is None:
        r.errors.append(f"Plan '{raw.get('plan')}' doesn't match any plan. Use Monthly, Quarterly, Half-yearly or Yearly")
    born_note = None
    for key, label in (("paid_till", "Paid till"), ("joined_on", "Joined on"), ("dob", "Date of birth")):
        try:
            d = parse_date(raw.get(key))
        except ValueError as e:
            if key == "dob":  # optional, and registers often have only the year: keep the row, note what was written
                raw_dob = str(raw.get(key)).strip()
                r.warnings.append(f"Date of birth '{raw_dob}' isn't a full date. Kept in notes.")
                born_note = f"Born {raw_dob} (from the register)"
            else:
                r.errors.append(f"{label}: {e}")
            continue
        if key == "paid_till":
            r.paid_till = d
        elif key == "joined_on":
            r.joined_on = d
        elif d:
            r.extra["dob"] = d
    if r.paid_till is None and not any(e.startswith("Paid till") for e in r.errors):
        r.errors.append("Paid till date is missing")
    sex = _norm(raw.get("sex"))
    if sex:
        if sex in GENDERS:
            r.extra["gender"] = GENDERS[sex]
        else:
            r.warnings.append(f"Sex '{raw.get('sex')}' not understood, left blank")
    for key, col, n in (("father_or_husband_name", "guardian_name", 120), ("address", "address", 300),
                        ("preferred_timing", "preferred_timings", 60), ("purpose", "purpose", 200)):
        if (v := _text(raw.get(key), n)) is not None:
            r.extra[col] = v
    for key, col in (("height_cm", "height_cm"), ("weight_kg", "weight_kg")):
        try:
            if (v := _int(raw.get(key))) is not None:
                r.extra[col] = v
        except ValueError:
            r.warnings.append(f"{key.split('_')[0].title()} '{raw.get(key)}' is not a number, left blank")
    notes = [x for x in (_text(raw.get("notes"), 500), born_note) if x]
    try:
        if (amt := _int(raw.get("last_amount_paid"))) is not None:
            notes.append(f"Last paid ₹{amt} (from the register)")
    except ValueError:
        r.warnings.append(f"Amount '{raw.get('last_amount_paid')}' is not a number, left out")
    if notes:
        r.extra["notes"] = " · ".join(notes)
    return r
