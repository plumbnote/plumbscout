---
name: plumbscout
description: Read and compare supplier price lists with PlumbScout. Use when the user asks what changed between two saved price lists (HTML pages or CSV files), wants the products and prices from a saved supplier page, or asks about a tracked supplier's price history.
---

# PlumbScout

PlumbScout reads supplier price lists (saved HTML pages with a table, or CSV files), and reports
which products were added, removed or changed, by how much, and which alert rules fired.

## MCP tools (server `plumbscout`)

- `extract_prices(path, config?)`: the products and prices in one saved price list, plus the rows
  it could not read. Use it first on a new supplier file, to check the columns are mapped right.
- `compare_price_lists(old, new, config?)`: added, removed and changed products with old and new
  prices, amounts and percentages, and the alerts. Use it for "what changed" between two files.
- `show_history(config, limit?)`: the latest stored snapshots of a tracked list and what changed
  between them. Read-only.
- `run_demo()`: runs the offline demo in a new temp folder and returns the paths of two sample
  price lists and their config. Use it to show what PlumbScout does, or to try the other tools.
- `get_reference(topic, example?)`: the config guide, the config JSON Schema, this skill, the
  step-by-step guide, or an example config (`topic: "example"`). The same text is also served as
  the resources `plumbscout://docs/config`, `plumbscout://schema/config` and `plumbscout://examples/{name}`.

Without `config`, column 0 is the SKU and column 1 the price. For other layouts, write a config
(see `plumbscout templates`) and pass its path. A config's `alerts` block sets the alert rules.

## Reading the results

- Prices are decimal strings. `price_deltas` holds the amount and percent per price field.
- `currency_changed: true` means no percentage is given: 24.00 EUR to 24.00 USD is not "0%".
- `unreadable_rows` are rows that could not be read; a "removed" product may only be unreadable.
  Say so to the user instead of reporting it as delisted.
- Quote amounts and product keys exactly as returned. Do not invent prices.

## The same from the command line

- `plumbscout demo` - offline walkthrough with sample data.
- `plumbscout templates named_catalogue > scout.json` - a config for SKU, name, price columns.
- `plumbscout diff old.html new.html --config scout.json` - compare two files.
- `plumbscout scan supplier.html --config scout.json` - compare with the last snapshot and save one.
- `plumbscout history --config scout.json` - list stored snapshots.

## Never

- Never fetch a supplier's website or URL for the user through PlumbScout; the tools take local
  files only. If the user wants live tracking, tell them to run `plumbscout scan` or `watch`
  themselves.
- Never send webhooks, emails or messages about price changes.
- Never write to, prune or delete a snapshot history, and never edit the user's config file
  unless they ask you to.
- Never present a price, product or alert that a tool did not return.
