# Scan a supplier page and keep a history

`week1.html` and `week2.html` are the same supplier page saved a week apart (euro prices, a header
row). `scout.json` keeps snapshots in `history/` next to it and alerts on a rise of 10% or more.

```sh
plumbscout scan week1.html --config scout.json
plumbscout scan week2.html --config scout.json --report out/changes.md
plumbscout history --config scout.json
```

The first scan saves the baseline (`No previous snapshot found - this is the first snapshot.`). The
second compares with it, saves a new snapshot and raises the alert:

```text
1 changed, 0 added, 0 removed, 4 unchanged (5 products in this scan)
  CHANGED  CU-15  price 21.80 -> 24.90 (+3.10, +14.22%)
ALERT [critical] CU-15.price increased by +14.22% (threshold: >= +10.0%)
```

`history` lists both snapshots, newest first. Scanning `week2.html` again saves nothing
(`No changes since snapshot ...`). For a live supplier, replace the file with its `https://` URL
and add the domain to `"allowlist"` in `scout.json`. Delete `history/` to start over.
