# Compare two saved price lists

`old.csv` and `new.csv` are two exports of the same supplier's price list. `scout.json` maps the
columns (SKU, name, price) and sets the alert rules: a rise of 10% or more, a drop of 20% or more,
or any removed product.

```sh
plumbscout diff old.csv new.csv --config scout.json --report out/changes.html
```

Output:

```text
3 changed, 1 added, 1 removed, 2 unchanged (6 products in this scan)
  CHANGED  PIPE-15   price 21.80 -> 22.20 (+0.40, +1.83%)
  CHANGED  TRV-01    price 27.50 -> 21.90 (-5.60, -20.36%)
  CHANGED  VALVE-15  price 14.90 -> 16.90 (+2.00, +13.42%)
  ADDED    PUMP-70   name=Circulator Pump 70W, price=189.00, sku=PUMP-70
  REMOVED  FLUX-250  name=Soldering Flux 250g, price=7.95, sku=FLUX-250
Wrote report to out/changes.html
ALERT [critical] 1 item(s) removed (threshold: >= 1): FLUX-250
ALERT [warning] TRV-01.price dropped by -20.36% (threshold: <= -20.0%)
ALERT [critical] VALVE-15.price increased by +13.42% (threshold: >= +10.0%)
```

Open `out/changes.html` in a browser for the colour-coded table. `diff` never reads or writes a
snapshot history; it exits 0 even with alerts unless you add `--fail-on-alert`.
