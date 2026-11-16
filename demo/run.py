"""Compare a saved catalogue table with a previous price snapshot."""
import json
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

fixture = json.loads(Path(__file__).with_name("fixture.json").read_text())
table = ElementTree.fromstring(fixture["table"])
for row in table.findall("tr"):
    sku, raw_price = [cell.text for cell in row.findall("td")]
    price = Decimal(raw_price)
    if not price.is_finite() or price < 0:
        raise ValueError(f"Invalid price for {sku}")
    previous = Decimal(fixture["previous"][sku])
    print(f"{sku}: {price:.2f} EUR")
    if price != previous:
        print(f"  Changed: {previous:.2f} -> {price:.2f} EUR")
