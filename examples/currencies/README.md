# European number format and a currency switch

`januar.html` and `februar.html` are a German supplier's price list: `7.490,00 €` means seven
thousand four hundred and ninety euros. `scout.json` sets `"decimal_separator": ","` so the dot is
read as a thousands separator (without it, `1.049,00` would be guessed per cell).

```sh
plumbscout diff januar.html februar.html --config scout.json
```

```text
ALERT [critical] RV-22: price_currency changed from EUR to USD; prices are not comparable
2 changed, 0 added, 0 removed, 2 unchanged (4 products in this scan)
  CHANGED  RV-22  price_currency EUR -> USD
  CHANGED  WP-01  price 7490.00 -> 7890.00 (+400.00, +5.34%)
```

RV-22 went from euros to dollars at the same number. PlumbScout never calls that "0% change": it
flags the currency switch and gives no percentage. The currency is stored as `price_currency`.
