# Benchmark

How long PlumbScout takes to read and compare price lists of different sizes. These are numbers
from one real run, not estimates; the raw results are in
[`benchmark/2026-12-13-windows.json`](benchmark/2026-12-13-windows.json).

## Results (2026-12-13)

Reading a price list (parsing the table and checking every row) and comparing it with the previous
one, in milliseconds, median of 5 runs:

| Products | Format | Read | Compare | Added / changed / removed |
|---:|---|---:|---:|---|
| 1,000 | CSV | 57 | 9 | 10 / 61 / 10 |
| 1,000 | HTML | 48 | 9 | 10 / 61 / 10 |
| 10,000 | CSV | 385 | 116 | 100 / 513 / 99 |
| 10,000 | HTML | 313 | 59 | 100 / 513 / 99 |
| 50,000 | CSV | 1,953 | 350 | 500 / 2,491 / 490 |
| 50,000 | HTML | 2,148 | 417 | 500 / 2,491 / 490 |

Whole commands, as a user runs them (including starting Python), median of 5 runs:

| Command | Time |
|---|---:|
| `plumbscout --version` | 0.86 s |
| `plumbscout diff` of two 10,000-product CSV files | 1.40 s |
| `plumbscout diff` of two 50,000-product HTML pages | 3.62 s |
| `plumbscout mcp`: start and answer `initialize` | 0.69 s |

In short: a typical supplier list of a few thousand products is read and compared in well under a
second; 50,000 products take a few seconds. Time grows roughly linearly with the number of rows.
Comparing is much cheaper than reading.

## Method

- `python scripts/benchmark.py --repeat 5 --out docs/benchmark/2026-12-13-windows.json`, from this
  repository at the commit that added this page (PlumbScout 1.2.0 plus the unreleased changes
  listed under "Unreleased" in the changelog).
- The price lists are synthetic and seeded, so every run uses the same data: N products with a SKU
  and a price, then a copy in which about 5% of the prices change, 1% of the products are removed
  and 1% are added. CSV files have a header row; HTML pages are one table with a header row.
- "Read" is the extraction engine on the new list (`diff_service._extract`); "Compare" is
  `compute_detailed_diff` on the two record lists. Both run in-process with the default config
  (SKU in column 0, price in column 1), timed with `time.perf_counter`.
- The command rows run `python -m plumbscout ...` as a subprocess, so they include starting Python
  and importing PlumbScout. Nothing touches the network.

## Machine

- Laptop: 13th Gen Intel Core i7-13700H (14 cores, 20 threads), 32 GB RAM.
- Windows 11 Pro (build 26300), Python 3.11.8, PySide6 from PyPI.
- Not an isolated benchmark machine: other applications were running, so single runs vary
  noticeably (an earlier single-run pass differed by up to half on the compare step). Compare
  results from the same machine only.

## Run it yourself

```sh
pip install -e ".[dev]"
python scripts/benchmark.py
```

It prints the same tables and your machine's details. Add `--out results.json` to keep the raw numbers.
