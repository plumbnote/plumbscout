# PlumbScout

![PlumbScout — Catch changes in a catalogue](assets/logo.png)

![web-data](https://img.shields.io/badge/web--data-DBCF77?style=flat-square) ![structured-data](https://img.shields.io/badge/structured--data-DBCF77?style=flat-square) ![change-detection](https://img.shields.io/badge/change--detection-DBCF77?style=flat-square) ![native-app](https://img.shields.io/badge/native--app-PySide6%20Qt%206-16A34A?style=flat-square) ![license](https://img.shields.io/badge/license-MIT-blue?style=flat-square)

## Structured extraction and change detection

A supplier changes one price on a catalogue page. Extract the rows from a saved HTML table or an allowlisted URL, validate the prices, and compare them against the previous snapshot.

## PlumbScout 1.0.0 Native Desktop Application

PlumbScout 1.0.0 ships as a native **PySide6 Qt 6** desktop application alongside its CLI.

### Desktop Views

1. **Schema Mapper** — Load or paste HTML, inspect raw table columns, map fields to declared types (`str`, `int`, `float`, `decimal`), set column indexes and composite unique keys, preview extracted records, and load/save JSON configs.
2. **Allowlist & Cache Scanner** — Scan local HTML files or allowlisted URLs on a background thread with redirect validation, request pacing, disk cache, offline/refresh modes, and safe cache clearing.
3. **Price Diff Table** — Review Added, Changed, and Removed rows with KPI counters, status/search filters, Decimal price deltas and % change, and formula-safe JSON/CSV export.
4. **Snapshot History & Export** — Browse atomic UUID snapshots, inspect records, compare any two snapshots, and export full history as JSON or CSV.
5. **PlumbCenter Provider Sync** — Read-only sync with `~/.plumbnote/providers.json` (`PLUMBNOTE_HOME`) surfacing the active PlumbCenter provider in the status bar without echoing secrets.

### Installation (Python 3.10+)

Install from the repository root:

```sh
pip install -e .
```

### Launch the Desktop App

```sh
plumbscout-gui
```

Or launch via Python module:

```sh
python -m plumbscout gui
```

### Build the Standalone Windows `.exe`

Package PlumbScout 1.0.0 as a standalone Windows desktop executable with PyInstaller and embedded `assets/plumbscout.ico`:

```powershell
.\build.ps1 -Clean -SmokeTest          # Build folder bundle and run offscreen launch smoke test
.\build.ps1 -Clean -OneFile -SmokeTest # Build single-file PlumbScout.exe and smoke test
```

You can also run the smoke test directly against an existing build:

```sh
python scripts/smoke_test_exe.py dist/PlumbScout/PlumbScout.exe
```

### Testing

Run the full test suite (CLI, core, diff service, packaging, and offscreen Qt 6 GUI tests):

```sh
QT_QPA_PLATFORM=offscreen pytest tests/ -v
```

## Quick Demo

Run the zero-dependency standard-library fixture preview from the repository root:

```sh
python demo/run.py
```

```text
P-14: 24.00 EUR
  Changed: 26.00 -> 24.00 EUR
P-20: 32.50 EUR
```

[Edit the sample input](demo/fixture.json) · [Inspect the demo source](demo/run.py)

## CLI Usage

```sh
python -m plumbscout init
python -m plumbscout extract demo/fixture.json
python -m plumbscout scan example/catalogue.html --config example/plumbscout.example.json
python -m plumbscout compare demo/fixture.json [--previous <snapshot.json>]
python -m plumbscout history --json
python -m plumbscout history --csv
python -m plumbscout cache --clear
```

### Example Configuration

```json
{
  "schema": {
    "sku": "str",
    "price": "decimal"
  },
  "required_fields": ["sku", "price"],
  "price_fields": ["price"],
  "unique_key_fields": ["sku"],
  "column_indexes": {},
  "allowlist": ["example.com"],
  "max_redirects": 5,
  "pacing_delay": 1.0,
  "cache_dir": ".cache",
  "history_dir": ".history",
  "export_formats": ["json", "csv"],
  "deterministic_reporting": true
}
```

## Release & License

- Release verification steps: [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md)
- Release history: [CHANGELOG.md](CHANGELOG.md)
- License: [MIT License](LICENSE)

Built by [Plumbnote](https://plumbnote.com).
