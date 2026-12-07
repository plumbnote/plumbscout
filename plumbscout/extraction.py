"""HTML table extraction with configurable schema mapping and validation."""

import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Set

from .config import ExtractionConfig, ConfigValidationError


# ---------------------------------------------------------------------------
# Simple HTML table parser
# ---------------------------------------------------------------------------


class TableHTMLParser(HTMLParser):
    """Minimal parser that extracts rows and cells from an HTML <table>.

    Handles tbody/thead/tfoot, void tags, and nested text content inside cells.
    Header rows (inside ``<thead>`` or made only of ``<th>`` cells) are skipped,
    so real-world tables with column titles extract cleanly. Returns a list of
    rows, each row a list of cell text strings.
    """

    def __init__(self):
        super().__init__()
        self._in_table = False
        self._in_tbody = False
        self._in_tr = False
        self._in_cell = False
        self._in_thead = False
        self._row_has_td = False
        self._current_row: List[str] = []
        self._current_cell: List[str] = []
        self._rows: List[List[str]] = []

    # ------------------------------------------------------------------
    # Tag handling
    # ------------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs):  # type: ignore[override]
        tag = tag.lower()
        if tag == "table":
            self._in_table = True
        elif tag == "tbody" and self._in_table:
            self._in_tbody = True
        elif tag == "thead" and self._in_table:
            self._in_thead = True
        elif tag == "tfoot" and self._in_table:
            pass
        elif tag == "tr" and self._in_table:
            self._in_tr = True
            self._row_has_td = False
            self._current_row = []
        elif tag in ("td", "th") and self._in_tr:
            if tag == "td":
                self._row_has_td = True
            self._in_cell = True
            self._current_cell = []

    def handle_endtag(self, tag: str):  # type: ignore[override]
        tag = tag.lower()
        if tag == "table":
            self._in_table = False
        elif tag == "tbody":
            self._in_tbody = False
        elif tag == "thead":
            self._in_thead = False
        elif tag == "tr" and self._in_tr:
            self._in_tr = False
            is_header = self._in_thead or not self._row_has_td
            if self._current_row and not is_header:
                self._rows.append(self._current_row)
        elif tag in ("td", "th") and self._in_cell:
            self._in_cell = False
            cell_text = "".join(self._current_cell).strip()
            self._current_row.append(cell_text)

    # ------------------------------------------------------------------
    # Data handling
    # ------------------------------------------------------------------
    def handle_data(self, data: str):  # type: ignore[override]
        if self._in_cell:
            self._current_cell.append(data)


def parse_html_table(html: str) -> List[List[str]]:
    """Parse an HTML table string and return a list of rows (list of cell texts)."""
    parser = TableHTMLParser()
    parser.feed(html)
    return parser._rows


# ---------------------------------------------------------------------------
# Price parsing
# ---------------------------------------------------------------------------

_CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "¥": "JPY", "₹": "INR", "₽": "RUB", "₺": "TRY", "₩": "KRW"}
_PRICE_RE = re.compile(r"^(?P<pre>[^\d+\-.,]*)(?P<num>[+\-]?[\d.,' \u00a0\u202f]*\d)(?P<post>[^\d]*)$")


def parse_price(text: str) -> "tuple[Decimal, Optional[str]]":
    """Parse a catalogue price cell into ``(amount, currency)``.

    Accepts a currency symbol or 3-letter code before or after the number
    (``€24.00``, ``24,00 EUR``, ``USD 1,299.50``) and both decimal conventions.
    When ``,`` and ``.`` both appear the last one is the decimal separator. A
    lone separator followed by exactly three digits is a thousands separator
    (``1,299`` is 1299); otherwise it is the decimal separator (``12,5`` is 12.5).
    Raises ``ValueError`` when the cell is not a single unambiguous number.
    """
    match = _PRICE_RE.match(text.strip())
    if not match:
        raise ValueError(f"not a price: {text!r}")
    number = re.sub(r"[' \u00a0\u202f]", "", match.group("num"))
    last_comma, last_dot = number.rfind(","), number.rfind(".")
    if last_comma >= 0 and last_dot >= 0:
        decimal_sep = "," if last_comma > last_dot else "."
    elif last_comma >= 0 or last_dot >= 0:
        sep = "," if last_comma >= 0 else "."
        tail = number[number.rfind(sep) + 1:]
        # "1.299.000" / "1,299" are grouped thousands; a plain "24.000" stays a decimal.
        grouped = number.count(sep) > 1 or (sep == "," and len(tail) == 3)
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

    label = (match.group("pre") + " " + match.group("post")).strip()
    currency: Optional[str] = None
    if label:
        code = label.upper().rstrip(".")
        if label in _CURRENCY_SYMBOLS:
            currency = _CURRENCY_SYMBOLS[label]
        elif re.fullmatch(r"[A-Z]{3}", code):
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
        section rows, collapsed duplicate rows) are collected in ``self.warnings``.
        """
        self.warnings: List[str] = []
        rows = parse_html_table(html)
        if not rows:
            raise ValidationError("table", "", "No table rows found in HTML")

        field_names = list(self.config.schema.keys())
        records: List[Dict[str, Any]] = []
        seen: Dict[str, Dict[str, Any]] = {}

        for row_no, row_cells in enumerate(rows, start=1):
            # A single-cell row in a multi-column catalogue is a section heading (colspan), not a product.
            if len(row_cells) == 1 and len(field_names) > 1:
                self.warnings.append(f"Row {row_no} skipped: section heading '{row_cells[0][:60]}'")
                continue
            record: Dict[str, Any] = {}
            for field_idx, field_name in enumerate(field_names):
                # Determine the column index for this field (column_indexes override or positional)
                idx = self.config.column_indexes.get(field_name, field_idx)
                if idx >= len(row_cells):
                    raise ValidationError(
                        field_name,
                        f"Row has insufficient cells ({len(row_cells)})",
                        f"Row {row_no}: missing cell at index {idx} for field '{field_name}' "
                        f"(the row has {len(row_cells)} cells; has the catalogue layout changed?)",
                    )
                cell_text = row_cells[idx]
                field_type = self.config.schema[field_name]

                try:
                    value = self._validate_field(field_name, field_type, cell_text)
                except ValidationError as exc:
                    exc.message = f"Row {row_no}: {exc.message}"
                    raise
                if isinstance(value, tuple):  # price with a currency symbol or code
                    value, currency = value
                    if currency and f"{field_name}_currency" not in self.config.schema:
                        record[f"{field_name}_currency"] = currency
                record[field_name] = value

            # Required fields presence
            for req in self.config.required_fields:
                val = record.get(req)
                if val is None or val == "":
                    raise ValidationError(req, str(record.get(req, "")),
                                          f"Row {row_no}: required field '{req}' is missing or empty")

            # Unique key generation – JSON list for composite, plain value for single
            key_parts: List[str] = []
            for field in sorted(self.config.unique_key_fields):
                value = record.get(field, "")
                if value is None:
                    value = ""
                part = str(value).strip()
                if not part:
                    raise ValidationError(field, str(value),
                                          f"Row {row_no}: unique key field '{field}' is empty")
                key_parts.append(part)
            if len(key_parts) == 1:
                unique_key = key_parts[0]  # Single field: plain value
            else:
                unique_key = json.dumps(key_parts)  # Composite: JSON list, not pipe join
            if unique_key in seen:
                if seen[unique_key] == record:
                    self.warnings.append(f"Row {row_no} skipped: exact duplicate of '{unique_key}'")
                    continue
                # Two different rows for one key: picking either would report a change that never happened.
                raise ValidationError(
                    "unique_key", unique_key,
                    f"Row {row_no}: duplicate unique key '{unique_key}' with different values. "
                    f"Add another column to unique_key_fields so every product is identified uniquely.",
                )
            seen[unique_key] = dict(record)

            record["_unique_key"] = unique_key
            records.append(record)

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
                    dec, currency = parse_price(value)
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