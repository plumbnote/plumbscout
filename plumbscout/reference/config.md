# PlumbScout config reference

A config is one JSON file. `plumbscout templates ID > scout.json` writes a ready one; `plumbscout init` prints the defaults. The JSON Schema is `config.schema.json` next to this file (MCP resource `plumbscout://schema/config`).

```json
{
  "schema": {"sku": "str", "name": "str", "price": "decimal"},
  "required_fields": ["sku", "price"],
  "price_fields": ["price"],
  "unique_key_fields": ["sku"],
  "column_indexes": {"sku": 0, "name": 1, "price": 2},
  "decimal_separator": null,
  "allowlist": ["supplier.example.com"],
  "max_redirects": 5,
  "pacing_delay": 1.0,
  "cache_dir": ".cache",
  "history_dir": ".history",
  "keep_snapshots": 0,
  "table_index": null,
  "timeout": 30,
  "max_response_bytes": 10485760,
  "allow_private_hosts": false,
  "alerts": {"max_price_increase_pct": 10, "max_price_decrease_pct": 20, "max_removed_count": 1}
}
```

- `unique_key_fields` can be composite, for example `["sku", "currency"]`.
- An **empty `allowlist` blocks all network access**. Local files always work.
- Prices are parsed as `Decimal`, so there are no floating-point surprises in deltas. Percentages
  are rounded half-up to two places.
- Price cells may carry a known currency symbol or an ISO 4217 code: `€24.00`, `24,00 EUR`,
  `USD 1,299.50`. The currency is stored as `<field>_currency`; if it changes, the row is flagged
  and no percentage is calculated across currencies. Any other text in a price cell (`POA`,
  `12.50 net`) is never guessed: that row is skipped with a warning and the rest of the table is
  read. If half or more of the rows cannot be read, the scan fails (the layout probably changed).
- **Number format.** Set `"decimal_separator": ","` or `"."` when you know the supplier's
  convention; the other character then only groups thousands and anything that contradicts it is
  an error. Without it PlumbScout infers per cell, and that guess has limits: with both `,` and
  `.` the last one is the decimal separator; a lone comma before exactly three digits groups
  thousands (`1,299` is 1299) unless the whole part is zero (`0,125` is 0.125); a lone dot is
  always a decimal point, so a German `1.049` (one thousand and forty-nine) is read as 1.049.
  Set the option for any catalogue that writes thousands with a dot.
- A price field that is not in `required_fields` may be empty: the row is kept and you get a
  "price is no longer listed" alert when a price disappears.
- Relative `cache_dir` and `history_dir` are resolved against the **config file's folder**, not
  the folder you run the command from. Before 1.2.0 they followed the working directory: if you
  ran scans from another folder, PlumbScout warns and names both folders; run
  `plumbscout import-history --config F` to copy the old snapshots next to the config (or set an
  absolute path).
- `keep_snapshots` (default `0`, keep every snapshot): when set to N, each save deletes the oldest
  snapshots beyond the newest N. `scan --keep N` and `watch --keep N` override it for one run.
  PlumbScout never deletes history unless you set one of these.
- `table_index` (0-based, counting nested tables in document order) reads only that table.
- Allowlist entries are normalised: case, a trailing dot, a pasted `https://` URL or path, and
  internationalised names (`bücher.example` = `xn--bcher-kva.example`) all match.
- A bare `$` is read as USD. Prefixed dollars such as `C$`, `A$`, `R$` and `US$` map to their own
  currency codes.
- Config values are type-checked: a wrong type (`"enabled": "false"`, a list where a mapping is
  expected, a negative threshold) is an error that names the key, never silently ignored.
- Use one `history_dir` per supplier. Two catalogues sharing a history would be compared with
  each other (PlumbScout refuses that as a mass removal).
- Duplicate rows: exact repeats are collapsed with a warning. The same key with different values
  stops the scan and asks you to add a column to `unique_key_fields`.
- `timeout` (seconds) applies to each network operation and to the whole download;
  `max_response_bytes` caps its size. `allow_private_hosts` must be
  `true` to scan a server on your own network (see Security).

## Alert rules

`alerts.max_price_increase_pct` and `alerts.max_price_decrease_pct` are percentages, `max_removed_count` and `max_added_count` are numbers of products. `null` or `0` switches a rule off. A currency change, a price that disappears, and a scan in which more than half of the known products (at least 5) change price always raise an alert. The CLI flags `--max-rise`, `--max-drop`, `--max-removed` and `--max-added` override the config for one run.
