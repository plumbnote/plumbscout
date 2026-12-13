"""HTML table extraction with configurable schema mapping and validation."""

import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional

from .config import ExtractionConfig, ConfigValidationError


# ---------------------------------------------------------------------------
# Simple HTML table parser
# ---------------------------------------------------------------------------


class _Table:
    """Row/cell state of one ``<table>``; nested tables get their own."""

    def __init__(self, depth: int) -> None:
        self.depth = depth
        self.in_tr = self.in_cell = self.in_thead = self.row_has_td = False
        self.row: List[str] = []
        self.cell: List[str] = []
        self.rows: List[List[str]] = []

    # HTML lets authors omit </td>, </tr> and </thead>; the next tag closes them.
    def close_cell(self) -> None:
        if self.in_cell:
            self.in_cell = False
            # Re-indented HTML and <br> must not turn "Widget B" into a different name.
            self.row.append(" ".join("".join(self.cell).split()))

    def close_row(self) -> None:
        self.close_cell()
        if self.in_tr:
            self.in_tr = False
            is_header = self.in_thead or not self.row_has_td
            if self.row and not is_header:
                self.rows.append(self.row)


class TableHTMLParser(HTMLParser):
    """Minimal parser that extracts rows and cells from every HTML ``<table>``.

    Handles tbody/thead/tfoot, omitted end tags, and nested text content inside
    cells. Each table, at any nesting depth, keeps its own rows; the text of a
    nested table never leaks into the outer table's cell. Header rows (inside
    ``<thead>`` or made only of ``<th>`` cells) are skipped.
    """

    def __init__(self):
        super().__init__()
        self._stack: List[_Table] = []
        self.tables: List[_Table] = []  # document order of their opening tag

    # ------------------------------------------------------------------
    # Tag handling
    # ------------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs):  # type: ignore[override]
        tag = tag.lower()
        if tag == "table":
            table = _Table(len(self._stack) + 1)
            self._stack.append(table)
            self.tables.append(table)
            return
        if not self._stack:
            return
        t = self._stack[-1]
        if tag in ("thead", "tbody", "tfoot"):
            t.close_row()
            t.in_thead = tag == "thead"
        elif tag == "tr":
            t.close_row()
            t.in_tr, t.row_has_td, t.row = True, False, []
        elif tag in ("td", "th") and t.in_tr:
            t.close_cell()
            t.row_has_td = t.row_has_td or tag == "td"
            t.in_cell, t.cell = True, []
        elif tag == "br" and t.in_cell:
            t.cell.append(" ")

    def handle_endtag(self, tag: str):  # type: ignore[override]
        tag = tag.lower()
        if not self._stack:
            return
        t = self._stack[-1]
        if tag == "table":
            t.close_row()
            self._stack.pop()
        elif tag in ("thead", "tbody", "tfoot"):
            t.close_row()
            t.in_thead = False
        elif tag == "tr":
            t.close_row()
        elif tag in ("td", "th"):
            t.close_cell()

    def close(self) -> None:  # page cut off mid-table: keep the rows that are complete
        super().close()
        for t in self._stack:
            if t.in_cell:  # a half-received cell is not data
                t.in_cell = t.in_tr = False
            t.close_row()
        self._stack = []

    # ------------------------------------------------------------------
    # Data handling
    # ------------------------------------------------------------------
    def handle_data(self, data: str):  # type: ignore[override]
        if self._stack and self._stack[-1].in_cell:
            self._stack[-1].cell.append(data)


def parse_html_table(html: str) -> List[List[str]]:
    """Rows of the page's top-level tables, concatenated (what the preview pane shows)."""
    parser = TableHTMLParser()
    parser.feed(html)
    parser.close()
    return [row for t in parser.tables if t.depth == 1 for row in t.rows]


# ---------------------------------------------------------------------------
# Price parsing
# ---------------------------------------------------------------------------

# A bare "$" is read as USD; Canadian, Australian etc. lists need the prefixed form or the ISO code.
_CURRENCY_SYMBOLS = {
    "€": "EUR", "$": "USD", "£": "GBP", "¥": "JPY", "₹": "INR", "₽": "RUB", "₺": "TRY", "₩": "KRW",
    "US$": "USD", "R$": "BRL", "C$": "CAD", "CA$": "CAD", "A$": "AUD", "AU$": "AUD",
    "HK$": "HKD", "NZ$": "NZD", "S$": "SGD", "MX$": "MXN",
}
# "5.-" / "5,-" (Swiss, German, Scandinavian lists) mean whole units with no cents.
_NO_CENTS_RE = re.compile(r"(?<=\d)[.,]-(?!.*\d)")
_PRICE_RE = re.compile(r"^(?P<pre>[^\d+\-.,]*)(?P<num>[+\-]?[\d.,' \u00a0\u202f]*\d)(?P<post>[^\d]*)$")


# ISO 4217 codes in circulation. Anything else next to a number ("12.50 net", "9 pcs") is not a price.
_ISO_4217 = frozenset(
    "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD "
    "CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD "
    "GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT "
    "LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR "
    "NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP "
    "STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF "
    "XPF YER ZAR ZMW ZWL".split()
)


def parse_price(text: str, decimal_separator: Optional[str] = None) -> "tuple[Decimal, Optional[str]]":
    """Parse a catalogue price cell into ``(amount, currency)``.

    Accepts a known currency symbol or ISO 4217 code before or after the number
    (``€24.00``, ``24,00 EUR``, ``USD 1,299.50``).

    With ``decimal_separator`` set to ``","`` or ``"."`` there is no guessing:
    the other character only groups thousands (``"1.049"`` with ``","`` is 1049).

    Without it the separator is inferred. When ``,`` and ``.`` both appear the
    last one is the decimal separator. A lone comma followed by exactly three
    digits groups thousands unless the integer part is zero (``1,299`` is 1299,
    ``0,125`` is 0.125). A lone dot is always a decimal point, so the German
    ``1.049`` is read as 1.049: set ``decimal_separator`` for such catalogues.

    Raises ``ValueError`` when the cell is not a single number.
    """
    cell = _NO_CENTS_RE.sub("", text.strip(), count=1)
    whole_units = cell != text.strip()  # "1.234,-": every remaining separator groups thousands
    match = _PRICE_RE.match(cell)
    if not match:
        raise ValueError(f"not a price: {text!r}")
    number = re.sub(r"[' \u00a0\u202f]", "", match.group("num"))
    last_comma, last_dot = number.rfind(","), number.rfind(".")
    if decimal_separator in (",", "."):
        whole = number.split(decimal_separator)[0].lstrip("+-")
        # The other character may only group thousands: "1.049" yes, "12.50" no.
        if number.count(decimal_separator) > 1 or not re.fullmatch(r"\d+|\d{1,3}([.,]\d{3})+", whole):
            raise ValueError(f"not a price: {text!r}")
        decimal_sep = decimal_separator if decimal_separator in number else ""
    elif whole_units:
        decimal_sep = ""
    elif last_comma >= 0 and last_dot >= 0:
        decimal_sep = "," if last_comma > last_dot else "."
    elif last_comma >= 0 or last_dot >= 0:
        sep = "," if last_comma >= 0 else "."
        head, _, tail = number.rpartition(sep)
        # "1.299.000" / "1,299" are grouped thousands; "0,125" and a plain "24.000" are decimals.
        grouped = number.count(sep) > 1 or (sep == "," and len(tail) == 3 and head.lstrip("+-0") != "")
        decimal_sep = "" if grouped else sep
    else:
        decimal_sep = ""
    if decimal_sep:
        whole, _, frac = number.rpartition(decimal_sep)
        number = whole.replace(",", "").replace(".", "") + "." + frac
    else:
        number = number.replace(",", "").replace(".", "")
    try:
        amount = Decimal(number)
    except InvalidOperation:
        raise ValueError(f"not a price: {text!r}") from None
    if amount == 0:
        amount = abs(amount)  # "-0" is zero, not a negative price

    label = (match.group("pre") + " " + match.group("post")).strip()
    currency: Optional[str] = None
    if label:
        code = label.upper().rstrip(".")
        if label in _CURRENCY_SYMBOLS:
            currency = _CURRENCY_SYMBOLS[label]
        elif code in _ISO_4217:
            currency = code
        else:
            raise ValueError(f"not a price: {text!r}")
    return amount, currency


# ---------------------------------------------------------------------------
# Validation errors
# ---------------------------------------------------------------------------


@dataclass
class ValidationError(Exception):
    """Raised when extraction validation fails."""
    field: str
    value: str
    message: str

    def __str__(self) -> str:
        return self.message


# ---------------------------------------------------------------------------
# Extractor
# ---------------------------------------------------------------------------


class Extractor:
    """Maps HTML table elements to declared schema with validation."""

    # Supported type strings
    VALID_TYPES = {"str", "int", "float", "decimal"}

    def __init__(self, config: ExtractionConfig) -> None:
        self.config = config
        self.warnings: List[str] = []
        self.unreadable: List[str] = []  # warnings for rows/tables that could not be read
        self._validate_config()

    # ------------------------------------------------------------------
    # Configuration validation
    # ------------------------------------------------------------------
    def _validate_config(self) -> None:
        if not self.config.schema:
            raise ConfigValidationError("Extraction schema is empty")
        for field_name, field_type in self.config.schema.items():
            if field_type not in self.VALID_TYPES:
                raise ConfigValidationError(f"Unknown type '{field_type}' for field '{field_name}'")
        for req in self.config.required_fields:
            if req not in self.config.schema:
                raise ConfigValidationError(f"Required field '{req}' not declared in schema")
        for pfield in self.config.price_fields:
            if pfield not in self.config.schema:
                raise ConfigValidationError(f"Price field '{pfield}' not declared in schema")
            if self.config.schema[pfield] not in {"int", "float", "decimal"}:
                raise ConfigValidationError(f"Price field '{pfield}' must be numeric type (int/float/decimal)")
        for kfield in self.config.unique_key_fields:
            if kfield not in self.config.schema:
                raise ConfigValidationError(f"Unique key field '{kfield}' not declared in schema")
        if not self.config.unique_key_fields:
            raise ConfigValidationError("unique_key_fields must not be empty")

    # ------------------------------------------------------------------
    # Table extraction
    # ------------------------------------------------------------------
    def extract_table(self, html: str) -> List[Dict[str, Any]]:
        """Extract records from an HTML table string.

        Returns a list of dicts keyed by schema field names. Raises
        ValidationError when the page cannot be trusted as a catalogue; an
        extraction never returns an empty list. Non-fatal findings (skipped
        header and section rows, collapsed duplicate rows, skipped tables) are
        collected in ``self.warnings``; ``self.unreadable`` lists the rows and
        tables that could not be read.

        With ``table_index`` set only that table (0-based, any nesting depth) is
        read. Otherwise every table wide enough for the column mapping is tried
        and the ones that read as a catalogue are combined.
        """
        self.warnings: List[str] = []
        self.unreadable: List[str] = []  # rows or tables that could not be read; more than last time is suspicious
        parser = TableHTMLParser()
        parser.feed(html)
        parser.close()
        tables = [t.rows for t in parser.tables]
        depths = [t.depth for t in parser.tables]
        seen: Dict[str, Dict[str, Any]] = {}
        index = self.config.table_index
        if index is not None:
            if index >= len(tables):
                raise ValidationError("table", str(index),
                                      f"table_index {index} not found: the page has {len(tables)} table(s)")
            return self._extract_rows(tables[index], seen, "")

        with_rows = [(i, rows) for i, rows in enumerate(tables) if rows]
        if not with_rows:
            raise ValidationError("table", "", "No table rows found in HTML")
        # Only tables wide enough for the column mapping can be the catalogue; a nested badge or a
        # one-column layout cell cannot. If none is, keep them all so the error names the cause.
        needed = 1 + max(self.config.column_indexes.get(n, i) for i, n in enumerate(self.config.schema))
        candidates = [(i, rows) for i, rows in with_rows if any(len(r) >= needed for r in rows)] or with_rows
        if len(candidates) == 1:
            return self._extract_rows(candidates[0][1], seen, "")

        # Several tables (navigation, layout, the price list nested inside a layout table, or a
        # catalogue split per category): keep every table that reads as a catalogue.
        # A table nested inside another one is read only when no top-level table reads as a
        # catalogue: a "SALE" badge inside a product cell is not a product.
        by_table: Dict[int, List[Dict[str, Any]]] = {}
        failures: List[ValidationError] = []
        for nested in (False, True):
            if nested and by_table:
                break
            for i, rows in candidates:
                if (depths[i] > 1) != nested:
                    continue
                prefix = f"Table {i + 1}: "
                # Rows of a table that is then rejected must not count as "already seen" for the next table.
                trial = dict(seen)
                try:
                    by_table[i] = self._extract_rows(rows, trial, prefix)
                    seen = trial
                except ValidationError as exc:
                    failures.append(exc)
                    self._unreadable(f"{prefix}skipped, not a catalogue table ({exc.message})")
        records = [r for i in sorted(by_table) for r in by_table[i]]
        if len(by_table) > 1:
            self.warnings.append(
                f"{len(by_table)} tables were read as catalogue rows (tables {', '.join(str(i + 1) for i in sorted(by_table))}); "
                "if one of them is not part of the price list, set table_index to pick the right one"
            )
        if not records:
            first = failures[0]
            first.message += (f" (the page has {len(candidates)} tables and none matched the schema; "
                              f"set table_index to pick one)")
            raise first
        return records

    def _unreadable(self, message: str) -> None:
        self.warnings.append(message)
        self.unreadable.append(message)

    def _looks_like_header(self, row_cells: List[str]) -> bool:
        """True when no numeric column of this row holds a number: column titles in <td> cells."""
        numeric = [(n, t) for n, t in self.config.schema.items() if t != "str"]
        if not numeric:
            return False
        for name, field_type in numeric:
            col = self.config.column_indexes.get(name, list(self.config.schema).index(name))
            text = row_cells[col] if col < len(row_cells) else ""
            if not text.strip():
                return False
            try:
                self._validate_field(name, field_type, text)
                return False
            except ValidationError:
                continue
        return True

    def _extract_rows(self, rows: List[List[str]], seen: Dict[str, Dict[str, Any]],
                      prefix: str) -> List[Dict[str, Any]]:
        field_names = list(self.config.schema.keys())
        records: List[Dict[str, Any]] = []
        bad_rows: List[ValidationError] = []
        first_data_row = True

        for row_no, row_cells in enumerate(rows, start=1):
            # A single-cell row in a multi-column catalogue is a section heading (colspan), not a product.
            if len(row_cells) == 1 and len(field_names) > 1:
                self._unreadable(f"{prefix}Row {row_no} skipped: section heading '{row_cells[0][:60]}'")
                continue
            if first_data_row:
                first_data_row = False
                if self._looks_like_header(row_cells):
                    # Counted as unreadable: a first product priced "POA" looks the same as a header,
                    # so a growing count must reach the rows_skipped alert.
                    self._unreadable(f"{prefix}Row {row_no} skipped: header row "
                                     f"({' | '.join(c[:20] for c in row_cells[:6])})")
                    continue
            record: Dict[str, Any] = {}
            for field_idx, field_name in enumerate(field_names):
                # Determine the column index for this field (column_indexes override or positional)
                idx = self.config.column_indexes.get(field_name, field_idx)
                if idx >= len(row_cells):
                    raise ValidationError(
                        field_name,
                        f"Row has insufficient cells ({len(row_cells)})",
                        f"{prefix}Row {row_no}: missing cell at index {idx} for field '{field_name}' "
                        f"(the row has {len(row_cells)} cells; has the catalogue layout changed?)",
                    )
                cell_text = row_cells[idx]
                field_type = self.config.schema[field_name]

                try:
                    value = self._validate_field(field_name, field_type, cell_text)
                except ValidationError as exc:
                    exc.message = f"{prefix}Row {row_no}: {exc.message}"
                    bad_rows.append(exc)
                    record = None
                    break
                if isinstance(value, tuple):  # price with a currency symbol or code
                    value, currency = value
                    if currency and f"{field_name}_currency" not in self.config.schema:
                        record[f"{field_name}_currency"] = currency
                record[field_name] = value
            if record is None:  # one unreadable value ("POA") skips that row, not the table
                self._unreadable(f"{bad_rows[-1].message}; row skipped")
                continue

            # Required fields presence
            for req in self.config.required_fields:
                val = record.get(req)
                if val is None or val == "":
                    raise ValidationError(req, str(record.get(req, "")),
                                          f"{prefix}Row {row_no}: required field '{req}' is missing or empty")

            # Unique key generation – JSON list for composite, plain value for single
            key_parts: List[str] = []
            for field in sorted(self.config.unique_key_fields):
                value = record.get(field, "")
                if value is None:
                    value = ""
                part = str(value).strip()
                if not part:
                    raise ValidationError(field, str(value),
                                          f"{prefix}Row {row_no}: unique key field '{field}' is empty")
                key_parts.append(part)
            if len(key_parts) == 1:
                unique_key = key_parts[0]  # Single field: plain value
            else:
                unique_key = json.dumps(key_parts)  # Composite: JSON list, not pipe join
            if unique_key in seen:
                if seen[unique_key] == record:
                    self.warnings.append(f"{prefix}Row {row_no} skipped: exact duplicate of '{unique_key}'")
                    continue
                # Two different rows for one key: picking either would report a change that never happened.
                raise ValidationError(
                    "unique_key", unique_key,
                    f"{prefix}Row {row_no}: duplicate unique key '{unique_key}' with different values. "
                    f"Add another column to unique_key_fields so every product is identified uniquely.",
                )
            seen[unique_key] = dict(record)

            record["_unique_key"] = unique_key
            records.append(record)

        # Unreadable rows must be a minority; otherwise the layout changed or this is not the catalogue.
        if bad_rows and len(bad_rows) >= len(records):
            raise bad_rows[0]
        if not records:
            raise ValidationError("table", "", "No product rows found in HTML table")
        return records

    # ------------------------------------------------------------------
    # Field validation & coercion
    # ------------------------------------------------------------------
    def _validate_field(self, field_name: str, field_type: str, value: str) -> Any:
        """Validate and coerce a field value according to its declared type.

        All numeric fields must be finite. Non-negativity is enforced only for
        fields declared in ``price_fields``.
        """
        is_price = field_name in self.config.price_fields

        # String type
        if field_type == "str":
            return value.strip()
        # An empty numeric cell is a missing value, not a malformed one ("required" is checked by the caller).
        if not value.strip():
            return None
        # Every price, whatever its numeric type, gets currency and separator handling.
        if is_price and field_type in ("int", "float"):
            try:
                dec, currency = parse_price(value, self.config.decimal_separator)
            except ValueError:
                raise ValidationError(field_name, value, f"Expected {field_type} price, got '{value}'")
            if dec < 0:
                raise ValidationError(field_name, value, f"Value for '{field_name}' must be non-negative")
            if field_type == "int":
                if dec != dec.to_integral_value():
                    raise ValidationError(field_name, value, f"Expected integer, got '{value}'")
                return int(dec), currency
            return float(dec), currency
        # Integer type
        if field_type == "int":
            try:
                iv = int(value)
            except ValueError:
                raise ValidationError(field_name, value,
                                      f"Expected integer, got '{value}'")
            if is_price and iv < 0:
                raise ValidationError(field_name, value,
                                      f"Value for '{field_name}' must be non-negative")
            return iv
        # Float type
        if field_type == "float":
            try:
                fv = float(value)
            except ValueError:
                raise ValidationError(field_name, value,
                                      f"Expected float, got '{value}'")
            if not math.isfinite(fv):
                raise ValidationError(field_name, value,
                                      f"Value for '{field_name}' must be finite")
            if is_price and fv < 0:
                raise ValidationError(field_name, value,
                                      f"Value for '{field_name}' must be non-negative")
            return fv
        # Decimal type
        if field_type == "decimal":
            currency: Optional[str] = None
            try:
                if is_price:
                    dec, currency = parse_price(value, self.config.decimal_separator)
                else:
                    dec = Decimal(value.strip())
            except (InvalidOperation, ValueError):
                raise ValidationError(field_name, value,
                                      f"Expected decimal, got '{value}'")
            if not dec.is_finite():
                raise ValidationError(field_name, value,
                                      f"Value for '{field_name}' must be finite")
            if is_price and dec < 0:
                raise ValidationError(field_name, value,
                                      f"Value for '{field_name}' must be non-negative")
            return (dec, currency) if is_price else dec
        raise ValidationError(field_name, value, f"Unknown type: {field_type}")


# ---------------------------------------------------------------------------
# Fixture helper (backward compatible)
# ---------------------------------------------------------------------------


def parse_fixture(html: str, schema: Dict[str, str], required: List[str],
                  price_fields: List[str], unique_key_fields: List[str],
                  column_indexes: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """Parse fixture HTML using schema; optional column_indexes mapping field->index."""
    config = ExtractionConfig(
        schema=schema,
        required_fields=set(required),
        price_fields=set(price_fields),
        unique_key_fields=set(unique_key_fields),
        column_indexes=column_indexes or {},
    )
    extractor = Extractor(config)
    return extractor.extract_table(html)