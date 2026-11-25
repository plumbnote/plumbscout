# PlumbScout

![PlumbScout — Catch changes in a catalogue](assets/logo.png)

![web-data](https://img.shields.io/badge/web--data-DBCF77?style=flat-square) ![structured-data](https://img.shields.io/badge/structured--data-DBCF77?style=flat-square) ![change-detection](https://img.shields.io/badge/change--detection-DBCF77?style=flat-square)

## Structured extraction and change detection

A supplier changes one price on a catalogue page. Extract the rows from a saved HTML table, validate the prices, and compare them with the previous snapshot.

## See it run

From the repository root, run the preview with Python 3.8 or newer. It uses the standard library and a local fixture.

```sh
python demo/run.py
```

### Preview output

```text
P-14: 24.00 EUR
  Changed: 26.00 -> 24.00 EUR
P-20: 32.50 EUR
```

## Explore the fixture

Read a saved catalogue → Check product prices → Identify a price change.

Change P-20's current price in the saved table and rerun the comparison.

[Edit the sample input](demo/fixture.json) · [Inspect the demo source](demo/run.py)

## Example: scan an example catalogue

```sh
python -m plumbscout scan example/catalogue.html --config example/plumbscout.example.json
```

This creates `.history/` snapshots under the default `.history` directory and prints the change report against the latest persisted snapshot.

## Features

- **Configurable schema mapping** – map HTML table fields to declared types (str, int, float, decimal) with optional column indexes and composite unique keys.
- **Validation** – required fields, type validation, finite non-negative prices, unique stable keys; configuration is validated before extraction or writes.
- **Permitted retrieval** – source allowlists, redirect validation via `HTTPRedirectHandler`, request pacing, disk cache, offline mode, refresh mode.
- **Snapshot history** – UUID‑based snapshots with atomic writes, latest snapshot lookup, added/changed/removed comparison using canonical Decimal encoding.
- **Export formats** – JSON and CSV exports.
- **CLI** – `init`, `extract`, `compare`, `history`, `cache`, and `scan` commands.

## Installation

PlumbScout is a standard Python package. Install from the repository root:

```sh
pip install -e .
```

## Usage

### Preview

```sh
python demo/run.py
```

### Extract

```sh
python -m plumbscout extract demo/fixture.json
```

### Scan / snapshot workflow

```sh
python -m plumbscout scan <source.html> --config <config.json> [--offline] [--refresh]
python -m plumbscout compare <fixture.json> [--previous <snapshot.json>]
python -m plumbscout history --json
python -m plumbscout history --csv
```

`scan` reads a local HTML file or an allowed URL through the retriever, extracts records, compares against the latest persisted snapshot, saves a new snapshot, and prints the change report.

### Configuration

Example configuration:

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

## Roadmap

- [x] **Configurable extraction**
- [x] **Permitted page retrieval**
- [x] **Snapshot history**
- [x] **Automated tests**
- [x] **Packaging and CI**

Built by [Plumbnote](https://plumbnote.com).
