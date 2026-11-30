"""Header-row handling: real supplier tables carry <thead>/<th> column titles."""

from __future__ import annotations

from plumbscout.config import ExtractionConfig
from plumbscout.extraction import Extractor, parse_html_table


def test_thead_rows_are_skipped():
    html = (
        "<table><thead><tr><th>SKU</th><th>Price</th></tr></thead>"
        "<tbody><tr><td>P-14</td><td>24.00</td></tr></tbody></table>"
    )
    assert parse_html_table(html) == [["P-14", "24.00"]]


def test_all_th_rows_outside_thead_are_skipped():
    html = "<table><tr><th>SKU</th><th>Price</th></tr><tr><td>P-14</td><td>24.00</td></tr></table>"
    assert parse_html_table(html) == [["P-14", "24.00"]]


def test_thead_with_td_cells_is_still_treated_as_header():
    html = (
        "<table><thead><tr><td>SKU</td><td>Price</td></tr></thead>"
        "<tr><td>P-14</td><td>24.00</td></tr></table>"
    )
    assert parse_html_table(html) == [["P-14", "24.00"]]


def test_row_header_th_with_td_cells_is_kept():
    html = "<table><tr><th>P-14</th><td>24.00</td></tr><tr><th>P-20</th><td>32.50</td></tr></table>"
    assert parse_html_table(html) == [["P-14", "24.00"], ["P-20", "32.50"]]


def test_header_only_table_extracts_nothing_and_reports_it():
    import pytest

    from plumbscout.extraction import ValidationError

    cfg = ExtractionConfig(
        schema={"sku": "str", "price": "decimal"},
        required_fields={"sku", "price"},
        price_fields={"price"},
        unique_key_fields={"sku"},
        column_indexes={},
    )
    with pytest.raises(ValidationError):
        Extractor(cfg).extract_table("<table><tr><th>SKU</th><th>Price</th></tr></table>")


def test_extractor_handles_typical_supplier_table_with_header():
    cfg = ExtractionConfig(
        schema={"sku": "str", "name": "str", "price": "decimal"},
        required_fields={"sku", "price"},
        price_fields={"price"},
        unique_key_fields={"sku"},
        column_indexes={"sku": 0, "name": 1, "price": 2},
    )
    html = (
        "<table><thead><tr><th>SKU</th><th>Product</th><th>Price (EUR)</th></tr></thead>"
        "<tbody><tr><td>VALVE-15</td><td>Brass Ball Valve</td><td>14.90</td></tr>"
        "<tr><td>PIPE-22</td><td>Copper Pipe</td><td>34.60</td></tr></tbody></table>"
    )
    records = Extractor(cfg).extract_table(html)
    assert [r["sku"] for r in records] == ["VALVE-15", "PIPE-22"]
