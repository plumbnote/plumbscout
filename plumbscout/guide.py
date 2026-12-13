"""Guided tours of PlumbScout: one source for the desktop app's ? guide and `plumbscout guide`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    command: str = ""  # the same step from the command line, when there is one


@dataclass(frozen=True)
class Tour:
    id: str
    title: str
    tab: Optional[int]  # main-window tab the tour opens (0 Schema .. 3 History); None: stay put
    steps: Tuple[Step, ...]


TOURS: Tuple[Tour, ...] = (
    Tour("start", "Getting started", None, (
        Step("What PlumbScout does",
             "PlumbScout reads a supplier's price list (a web page with a table, or a CSV file), saves a "
             "snapshot of it, and tells you what was added, removed or changed since the last snapshot. "
             "Alert rules flag big price rises, drops and delistings."),
        Step("Try it with sample data",
             "Click Run demo comparison on the Schema page (or File > Run demo comparison): PlumbScout "
             "scans this week's and next week's sample price lists and shows a price rise, a drop, a "
             "removed and a new product, with the alerts they trip. Demo data stays in its own "
             "workspace; Leave demo brings your own history folder back. Nothing goes over the network.",
             "plumbscout demo"),
        Step("The four screens",
             "1. Schema maps the table's columns to fields. 2. Scanner reads a list and saves a snapshot. "
             "3. Price diff shows what changed and the alerts. 4. History lists every snapshot. "
             "Each has its own tour in this guide."),
        Step("Keys worth knowing",
             "? or F1 opens this guide. Ctrl+K opens the command palette, Ctrl+R runs a scan, "
             "F5 refreshes the history, Ctrl+O opens a saved page, Ctrl+S saves the config."),
    )),
    Tour("schema", "1. Schema: map the columns", 0, (
        Step("Load a price list",
             "Click Open HTML file for a saved supplier page or CSV, or Load Demo for sample data. "
             "The page appears under HTML Source.",
             "plumbscout templates"),
        Step("Pick the table",
             "Click Inspect table to see the table PlumbScout found in Raw HTML Table Preview. "
             "Column Layouts... offers ready-made layouts for common supplier tables.",
             "plumbscout templates named_catalogue > scout.json"),
        Step("Map fields to columns",
             "Under Schema Mapping, Add field for each column you want (for example sku, name, price), "
             "give it a type and its column number. Set Decimal separator if prices use commas."),
        Step("Check the result",
             "Run extraction preview shows the rows as PlumbScout reads them; Validation says which rows "
             "could not be read and why. Undo and Redo step through your edits."),
        Step("Save the config",
             "Save config JSON writes the mapping to a file the command line and scheduled scans can use.",
             "plumbscout scan catalogue.html --config scout.json"),
    )),
    Tour("scanner", "2. Scanner: read and save a snapshot", 1, (
        Step("Choose the source",
             "Type a saved file path or an https:// address in Source path/URL, or click Browse…."),
        Step("Allow the supplier's site",
             "Web addresses are only fetched from domains in the Allowlist: Add domain for each supplier. "
             "Pacing Delay waits between requests so the site is not hammered."),
        Step("Preview before saving",
             "Dry-run preview reads the list and shows the changes without saving anything.",
             "plumbscout diff old.html new.html --config scout.json"),
        Step("Scan and save",
             "Scan & save snapshot (Ctrl+R) compares with the last snapshot and saves a new one. "
             "A scan where more than half the products vanish is refused unless Accept mass removal is on.",
             "plumbscout scan catalogue.html --config scout.json"),
        Step("Scan on a schedule",
             "Auto-scan every N minutes keeps scanning while the app is open. "
             "From the command line, watch does the same and can call a webhook.",
             "plumbscout watch https://supplier.example.com/prices --config scout.json --every 6h"),
    )),
    Tour("diff", "3. Price diff: what changed", 2, (
        Step("Read the counts",
             "Added, Changed, Removed and Total sum up the last comparison. "
             "Filter the table with Status and Search."),
        Step("Set the alert rules",
             "With Alert rules on, Max rise and Max drop are percentages and Max removed is a number of "
             "products. Alerts lists every rule that fired.",
             "plumbscout scan catalogue.html --config scout.json --max-rise 5 --fail-on-alert"),
        Step("Export a report",
             "Export JSON, CSV, Markdown or HTML saves the comparison to share or archive.",
             "plumbscout diff old.html new.html --config scout.json --report changes.html --report junit.xml"),
    )),
    Tour("history", "4. History: every snapshot", 3, (
        Step("Browse snapshots",
             "Snapshots lists every saved scan, newest first. Select one to see its records. "
             "Refresh (F5) reloads the list.",
             "plumbscout history --config scout.json"),
        Step("Compare any two",
             "Select two snapshots and click Compare selected; the result opens in Price diff."),
        Step("Export",
             "Export JSON or CSV writes every snapshot to one file.",
             "plumbscout history --config scout.json --csv"),
        Step("Older history",
             "If you used a version before 1.2.0, Copy old history here copies its snapshots next to the "
             "config. Nothing is moved or deleted.",
             "plumbscout import-history --config scout.json"),
    )),
)


def get_tour(tour_id: str) -> Optional[Tour]:
    return next((t for t in TOURS if t.id == tour_id), None)


def render_text(tour: Optional[Tour] = None) -> str:
    """The guide as plain text: one tour, or all of them."""
    lines = []
    for t in [tour] if tour else TOURS:
        lines += [t.title, "=" * len(t.title)]
        for n, step in enumerate(t.steps, 1):
            lines.append(f"{n}. {step.title}")
            lines.append(f"   {step.text}")
            if step.command:
                lines.append(f"   $ {step.command}")
        lines.append("")
    return "\n".join(lines)
