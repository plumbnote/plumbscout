"""Offline end-to-end demo on two bundled sample supplier catalogues.

``plumbscout demo`` runs the real scan engine (extraction, snapshot history,
diff, alert rules, report export). Nothing is fetched from the network and no
webhook is called: the notification payload is written to a file instead.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import List, Tuple

from .alerts import AlertRules, evaluate_diff_alerts
from .config import PlumbScoutConfig
from .diff_service import export_diff_text, run_scan_workflow
from .extraction import ValidationError
from .scheduler import build_webhook_payload, write_report
from .snapshot import SnapshotHistory

DEMO_CONFIG = {
    "schema": {"sku": "str", "name": "str", "price": "decimal"},
    "required_fields": ["sku", "name"],
    "price_fields": ["price"],
    "unique_key_fields": ["sku"],
    "alerts": {"max_price_increase_pct": 5, "max_price_decrease_pct": 10, "max_removed_count": 1},
}

_Row = Tuple[str, str, str]

LAST_WEEK: List[_Row] = [
    ("VALVE-15", "Brass Ball Valve 15mm", "€14.90"),
    ("VALVE-22", "Brass Ball Valve 22mm", "€19.40"),
    ("TRV-01", "Thermostatic Radiator Valve", "€27.50"),
    ("PIPE-15", "Copper Pipe 15mm (3m)", "€21.80"),
    ("PIPE-22", "Copper Pipe 22mm (3m)", "€34.60"),
    ("ELBOW-15", "Press-fit Elbow 15mm", "€3.25"),
    ("TEE-22", "Press-fit Tee 22mm", "€6.90"),
    ("PTFE-12", "PTFE Tape 12mm x 12m", "€0.85"),
    ("FLUX-250", "Soldering Flux 250g", "€8.40"),
    ("PUMP-60", "Circulating Pump 25-60", "€1,189.00"),
]

THIS_WEEK: List[_Row] = [
    ("VALVE-15", "Brass Ball Valve 15mm", "€16.90"),  # +13.42%: alert
    ("VALVE-22", "Brass Ball Valve 22mm", "€19.40"),
    ("TRV-01", "Thermostatic Radiator Valve", "€21.90"),  # -20.36%: alert
    ("PIPE-15", "Copper Pipe 15mm (3m)", "€22.20"),  # +1.83%: below threshold
    ("PIPE-22", "Copper Pipe 22mm (3m)", "$34.60"),  # currency switched: alert
    ("ELBOW-15", "Press-fit Elbow 15mm", "€3.25"),
    ("TEE-22", "Press-fit Tee 22mm", ""),  # price withdrawn: alert
    ("PTFE-12", "PTFE Tape 12mm x 12m", "€0.85"),
    ("PUMP-60", "Circulating Pump 25-60 (A-rated)", "€1,189.00"),  # renamed only
    ("PUMP-70", "Circulating Pump 25-70", "€1,329.00"),  # new product
]  # FLUX-250 was delisted: alert

BROKEN_PAGE = "<html><body><h1>Scheduled maintenance</h1><p>Back soon.</p></body></html>"


def catalogue_html(title: str, rows: List[_Row]) -> str:
    """Render sample rows as a supplier-style page: header row, section heading, currency symbols."""
    body = "".join(f"<tr><td>{sku}</td><td>{name}</td><td>{price}</td></tr>\n" for sku, name, price in rows)
    return (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
        f"<title>{title}</title></head><body>\n<h1>{title}</h1>\n<table>\n"
        "<thead><tr><th>SKU</th><th>Product</th><th>Unit price</th></tr></thead>\n<tbody>\n"
        "<tr><td colspan=\"3\">Heating &amp; plumbing</td></tr>\n"
        f"{body}</tbody>\n</table>\n</body></html>\n"
    )


def run_demo(out_dir: Path) -> int:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    last_week = out_dir / "supplier-last-week.html"
    this_week = out_dir / "supplier-this-week.html"
    broken = out_dir / "supplier-site-down.html"
    last_week.write_text(catalogue_html("Northfield Trade Supplies: price list (last week)", LAST_WEEK), encoding="utf-8")
    this_week.write_text(catalogue_html("Northfield Trade Supplies: price list (this week)", THIS_WEEK), encoding="utf-8")
    broken.write_text(BROKEN_PAGE, encoding="utf-8")
    (out_dir / "demo-config.json").write_text(json.dumps(DEMO_CONFIG, indent=2), encoding="utf-8")
    rules = AlertRules.from_dict(DEMO_CONFIG["alerts"])

    print("PlumbScout demo: offline, sample data, real engine. No network access, no webhook is sent.\n")
    # A throwaway history keeps the demo repeatable and away from any real snapshots.
    with tempfile.TemporaryDirectory(prefix="plumbscout-demo-") as history_dir:
        cfg = PlumbScoutConfig.from_dict({**DEMO_CONFIG, "history_dir": history_dir})
        history = SnapshotHistory(cfg.snapshot)

        first = run_scan_workflow(str(last_week), cfg)
        print(f"1. Scanned {last_week.name}: {len(first['records'])} products saved as the baseline snapshot.")

        second = run_scan_workflow(str(this_week), cfg)
        diff = second["diff"]
        print(f"2. Scanned {this_week.name} and compared it with the baseline:\n")
        print(export_diff_text(diff, cfg.extraction.price_fields))

        alerts = evaluate_diff_alerts(diff, rules)
        print(f"3. {len(alerts)} alert(s) (rise >= 5%, drop >= 10%, any removal, currency change, missing price):")
        for alert in alerts:
            print(f"   [{alert.severity.upper()}] {alert.message}")

        print("\n4. Reports written:")
        for name in ("report.html", "report.csv", "report.md", "report.json", "report.txt"):
            print(f"   {write_report(diff, out_dir / name)}")
        payload_path = out_dir / "webhook-payload.json"
        payload = build_webhook_payload(this_week.name, diff, alerts, second["snapshot_id"])
        payload_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"   {payload_path}  (what `watch --webhook URL` would POST; not sent in this demo)")

        print(f"\n5. The supplier site goes down ({broken.name}):")
        try:
            run_scan_workflow(str(broken), cfg)
        except ValidationError as exc:
            kept = len(history.list_snapshots())
            print(f"   Scan rejected: {exc}")
            print(f"   History untouched ({kept} snapshots); nothing was reported as removed.")
        else:  # the safety net is the point of this step
            print("   ERROR: a broken page was accepted as a catalogue.")
            return 3  # the bundled demo failed: an internal error, not the user's input

    print(f"\nOpen {out_dir / 'report.html'} to see the change report.")
    print("Next, track your own supplier's price list:\n"
          "  plumbscout templates named_catalogue > scout.json\n"
          "  plumbscout scan your-price-list.html --config scout.json")
    return 0
