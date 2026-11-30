"""Built-in visual selector templates for common supplier HTML catalogue tables."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .config import ExtractionConfig


@dataclass(frozen=True)
class SelectorTemplate:
    """Reusable HTML table extraction schema with sample catalogue HTML."""

    id: str
    name: str
    category: str
    description: str
    schema: Dict[str, str]
    required_fields: Tuple[str, ...]
    price_fields: Tuple[str, ...]
    unique_key_fields: Tuple[str, ...]
    column_indexes: Dict[str, int]
    sample_html: str

    def to_extraction_config(self) -> ExtractionConfig:
        """Convert this template into a validated ExtractionConfig."""
        return ExtractionConfig(
            schema=dict(self.schema),
            required_fields=set(self.required_fields),
            price_fields=set(self.price_fields),
            unique_key_fields=set(self.unique_key_fields),
            column_indexes=dict(self.column_indexes),
        )


BUILT_IN_TEMPLATES: Tuple[SelectorTemplate, ...] = (
    SelectorTemplate(
        id="basic_sku_price",
        name="Standard SKU & Price",
        category="General",
        description="Two-column supplier table with product SKU (col 0) and Decimal unit price (col 1).",
        schema={"sku": "str", "price": "decimal"},
        required_fields=("sku", "price"),
        price_fields=("price",),
        unique_key_fields=("sku",),
        column_indexes={"sku": 0, "price": 1},
        sample_html=(
            "<table>"
            "<tr><td>P-14</td><td>24.00</td></tr>"
            "<tr><td>P-20</td><td>32.50</td></tr>"
            "</table>"
        ),
    ),
    SelectorTemplate(
        id="named_catalogue",
        name="Named Product Catalogue",
        category="General",
        description="Three-column catalogue mapping SKU (col 0), Product Name (col 1), and Price (col 2).",
        schema={"sku": "str", "name": "str", "price": "decimal"},
        required_fields=("sku", "name", "price"),
        price_fields=("price",),
        unique_key_fields=("sku",),
        column_indexes={"sku": 0, "name": 1, "price": 2},
        sample_html=(
            "<table>"
            "<tr><td>VALVE-15</td><td>Brass Ball Valve 15mm</td><td>14.90</td></tr>"
            "<tr><td>PIPE-22</td><td>Copper Pipe 22mm (2m)</td><td>29.50</td></tr>"
            "</table>"
        ),
    ),
    SelectorTemplate(
        id="multi_currency",
        name="Multi-Currency Price Sheet",
        category="International",
        description="Composite unique key (sku + currency) for regional supplier price lists.",
        schema={"sku": "str", "currency": "str", "price": "decimal"},
        required_fields=("sku", "currency", "price"),
        price_fields=("price",),
        unique_key_fields=("sku", "currency"),
        column_indexes={"sku": 0, "currency": 1, "price": 2},
        sample_html=(
            "<table>"
            "<tr><td>P-14</td><td>EUR</td><td>24.00</td></tr>"
            "<tr><td>P-14</td><td>USD</td><td>26.50</td></tr>"
            "<tr><td>P-20</td><td>EUR</td><td>32.50</td></tr>"
            "</table>"
        ),
    ),
    SelectorTemplate(
        id="inventory_tiered",
        name="Inventory & Tiered Wholesale",
        category="Wholesale",
        description="Tracks integer stock levels alongside both retail unit_price and wholesale_price.",
        schema={
            "sku": "str",
            "stock": "int",
            "unit_price": "decimal",
            "wholesale_price": "decimal",
        },
        required_fields=("sku", "unit_price", "wholesale_price"),
        price_fields=("unit_price", "wholesale_price"),
        unique_key_fields=("sku",),
        column_indexes={"sku": 0, "stock": 1, "unit_price": 2, "wholesale_price": 3},
        sample_html=(
            "<table>"
            "<tr><td>W-100</td><td>48</td><td>18.00</td><td>14.50</td></tr>"
            "<tr><td>W-200</td><td>12</td><td>45.00</td><td>38.00</td></tr>"
            "</table>"
        ),
    ),
    SelectorTemplate(
        id="hardware_bom",
        name="Hardware BOM Parts Table",
        category="Engineering",
        description="Bill-of-materials table mapping part_number, manufacturer, qty, and unit_cost.",
        schema={
            "part_number": "str",
            "manufacturer": "str",
            "qty": "int",
            "unit_cost": "decimal",
        },
        required_fields=("part_number", "unit_cost"),
        price_fields=("unit_cost",),
        unique_key_fields=("part_number",),
        column_indexes={"part_number": 0, "manufacturer": 1, "qty": 2, "unit_cost": 3},
        sample_html=(
            "<table>"
            "<tr><td>PN-8801</td><td>AcmeFlow</td><td>100</td><td>1.75</td></tr>"
            "<tr><td>PN-8802</td><td>NordPipe</td><td>25</td><td>9.40</td></tr>"
            "</table>"
        ),
    ),
)


def list_templates() -> List[SelectorTemplate]:
    """Return all built-in selector templates."""
    return list(BUILT_IN_TEMPLATES)


def get_template(template_id: str) -> Optional[SelectorTemplate]:
    """Return a built-in template by ID, or None if not found."""
    wanted = (template_id or "").strip().lower()
    for tmpl in BUILT_IN_TEMPLATES:
        if tmpl.id.lower() == wanted:
            return tmpl
    return None
