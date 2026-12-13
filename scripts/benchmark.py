"""Measure how fast PlumbScout reads and compares price lists. Writes JSON and prints a Markdown table.

    python scripts/benchmark.py [--out docs/benchmark/results.json] [--repeat 5]

The price lists are synthetic and deterministic (seeded): N products, then a copy in which 5% of the
prices change, 1% of the products are removed and 1% are added. Each figure is the median of
--repeat runs of the real engine: in-process for parsing and diffing, as a subprocess for the
command line and MCP rows (those include starting Python). Nothing touches the network.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from plumbscout import __version__
from plumbscout.cli import DEFAULT_CONFIG
from plumbscout.config import PlumbScoutConfig
from plumbscout.diff_service import _extract, compute_detailed_diff, csv_as_html_table

SIZES = (1_000, 10_000, 50_000)


def price_lists(n: int, seed: int = 7) -> "tuple[list, list]":
    rng = random.Random(seed)
    old = [(f"SKU-{i:06d}", f"{rng.uniform(0.5, 900):.2f}") for i in range(n)]
    new = []
    for sku, price in old:
        roll = rng.random()
        if roll < 0.01:
            continue  # removed
        if roll < 0.06:
            price = f"{float(price) * rng.uniform(0.8, 1.25):.2f}"
        new.append((sku, price))
    new += [(f"NEW-{i:06d}", f"{rng.uniform(0.5, 900):.2f}") for i in range(n // 100)]
    return old, new


def as_csv(rows) -> str:
    return "sku,price\n" + "".join(f"{s},{p}\n" for s, p in rows)


def as_html(rows) -> str:
    body = "".join(f"<tr><td>{s}</td><td>{p}</td></tr>" for s, p in rows)
    return f"<html><body><table><tr><th>SKU</th><th>Price</th></tr>{body}</table></body></html>"


def median_ms(fn, repeat: int) -> float:
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        times.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(times), 1)


def machine() -> dict:
    cpu = platform.processor()
    if sys.platform == "win32":
        try:
            cpu = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-CimInstance Win32_Processor).Name"],
                                 capture_output=True, text=True, timeout=30).stdout.strip() or cpu
        except (OSError, subprocess.SubprocessError):
            pass
    elif Path("/proc/cpuinfo").exists():
        cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")), cpu)
    return {"os": platform.platform(), "cpu": cpu, "logical_cpus": os.cpu_count(),
            "python": platform.python_version(), "plumbscout": __version__}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="Write the results as JSON here")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args(argv)
    cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for n in SIZES:
            old, new = price_lists(n)
            for fmt, render in (("csv", as_csv), ("html", as_html)):
                old_text, new_text = render(old), render(new)
                old_html = csv_as_html_table(old_text) if fmt == "csv" else old_text
                new_html = csv_as_html_table(new_text) if fmt == "csv" else new_text
                old_records = _extract(old_html, cfg)[0]
                new_records = _extract(new_html, cfg)[0]
                diff = compute_detailed_diff(new_records, old_records, ["price"])
                rows.append({
                    "rows": n, "format": fmt,
                    "read_ms": median_ms(lambda: _extract(new_html, cfg), args.repeat),
                    "diff_ms": median_ms(lambda: compute_detailed_diff(new_records, old_records, ["price"]),
                                         args.repeat),
                    "changes": {k: diff["counts"][k] for k in ("added", "changed", "removed")},
                })
                (tmp / f"old-{n}.{fmt}").write_text(old_text, encoding="utf-8")
                (tmp / f"new-{n}.{fmt}").write_text(new_text, encoding="utf-8")

        env = {**os.environ, "PLUMBSCOUT_NO_UPDATE_CHECK": "1"}
        exe = [sys.executable, "-m", "plumbscout"]

        def run(*cmd, stdin=None):
            subprocess.run([*exe, *cmd], input=stdin, capture_output=True, env=env, check=False, timeout=600)

        init = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18"}}) + "\n"
        cli = {
            "version_ms": median_ms(lambda: run("--version"), args.repeat),
            "diff_10000_csv_ms": median_ms(lambda: run("diff", str(tmp / "old-10000.csv"), str(tmp / "new-10000.csv")),
                                           args.repeat),
            "diff_50000_html_ms": median_ms(lambda: run("diff", str(tmp / "old-50000.html"),
                                                        str(tmp / "new-50000.html")), args.repeat),
            "mcp_initialize_ms": median_ms(lambda: run("mcp", stdin=init.encode()), args.repeat),
        }
    result = {"date": time.strftime("%Y-%m-%d"), "machine": machine(), "repeat": args.repeat,
              "engine": rows, "command_line": cli}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("| Rows | Format | Read (ms) | Diff (ms) | Added / changed / removed |")
    print("|---:|---|---:|---:|---|")
    for r in rows:
        c = r["changes"]
        print(f"| {r['rows']:,} | {r['format']} | {r['read_ms']} | {r['diff_ms']} | "
              f"{c['added']} / {c['changed']} / {c['removed']} |")
    print()
    for key, value in cli.items():
        print(f"- {key}: {value} ms")
    print(f"\n{json.dumps(result['machine'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
