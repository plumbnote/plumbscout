# PlumbScout

<!-- mcp-name: io.github.plumbnote/plumbscout -->

<div align="center">

![PlumbScout: catch changes in a catalogue](assets/logo.png)

![PlumbScout tour](docs/screenshots/tour.gif)

[![CI](https://github.com/plumbnote/plumbscout/actions/workflows/ci.yml/badge.svg)](https://github.com/plumbnote/plumbscout/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/plumbnote/plumbscout?color=be185d&label=release)](https://github.com/plumbnote/plumbscout/releases/latest)
![Python](https://img.shields.io/badge/python-3.11%E2%80%933.13-3776AB?logo=python&logoColor=white)
![Qt](https://img.shields.io/badge/native-PySide6%20%2F%20Qt%206-41CD52?logo=qt&logoColor=white)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-555)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

**Your supplier changed a price again. PlumbScout noticed.** It watches a supplier's price list (a saved HTML page, a CSV file or an allowlisted URL) and tells you which products were added, changed or removed, and by how much.

**[Documentation site](https://plumbnote.github.io/plumbscout/)** · [Quickstart](docs/QUICKSTART.md) ·
[Install](#install) · [Desktop app](#the-desktop-app) · [CLI](#cli-reference) ·
[Connect your agent](docs/CONNECT_YOUR_AGENT.md) · [GitHub Action](docs/GITHUB_ACTION.md) ·
[Examples](examples/) · [Troubleshooting & FAQ](docs/TROUBLESHOOTING.md)

## Install

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/plumbnote/plumbscout/main/install.ps1 | iex
```

macOS / Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbscout/main/install.sh | sh
```

Or from PyPI with pipx (any OS, Python 3.11+):

```sh
pipx install plumbscout
```

## First run

```sh
plumbscout demo
```

No account, key, config or network. In about a second it compares two bundled sample price lists
with the real engine, raises the price alerts, and writes HTML, CSV, Markdown, JSON and text
reports to `./plumbscout-demo/` (plus the webhook payload `watch` would send, written to a file):

```text
6 changed, 1 added, 1 removed, 3 unchanged (10 products in this scan)
  CHANGED  PIPE-15   price 21.80 -> 22.20 (+0.40, +1.83%)
  CHANGED  TRV-01    price 27.50 -> 21.90 (-5.60, -20.36%)
  CHANGED  VALVE-15  price 14.90 -> 16.90 (+2.00, +13.42%)
  ...
   [CRITICAL] 1 item(s) removed (threshold: >= 1): FLUX-250
   [CRITICAL] VALVE-15.price increased by +13.42% (threshold: >= +5.0%)
5. The supplier site goes down (supplier-site-down.html):
   Scan rejected: No table rows found in HTML
   History untouched (2 snapshots); nothing was reported as removed.
```

## Use it from Claude, Cursor, VS Code or your terminal agent

PlumbScout includes a local MCP server (`plumbscout mcp`, stdio, no extra install). In Claude Code,
the PlumbScout plugin adds the server and the skill in one step (needs [uv](https://docs.astral.sh/uv/)):

```sh
claude plugin install plumbscout --marketplace plumbnote/plumbscout
```

Or connect any app with one command:

| App | Command |
|---|---|
| Claude Desktop | `plumbscout mcp setup --client claude-desktop` (writes its config; restart Claude) |
| Cursor | `plumbscout mcp setup --client cursor` (writes `~/.cursor/mcp.json`) |
| VS Code | `plumbscout mcp setup --client vscode` (prints the `.vscode/mcp.json` entry) |
| Claude Code | `plumbscout mcp setup --client claude-code` (prints the `claude mcp add` command) |
| Codex | `plumbscout mcp setup --client codex` (prints the `codex mcp add` command) |
| Gemini CLI | `plumbscout mcp setup --client gemini` (writes `~/.gemini/settings.json`) |
| OpenCode | `plumbscout mcp setup --client opencode` (prints the `opencode mcp add` command) |

`plumbscout mcp setup` alone lists all of them and changes nothing; `--print` shows the entry without
writing. An existing config keeps its other servers and is backed up to `<file>.bak` first.

Tools (all read local files only; none fetches a URL, sends a webhook or writes to your history):

- `extract_prices`: the products and prices in a saved `.html` or `.csv` price list, plus unreadable rows.
- `compare_price_lists`: two saved price lists, what was added, removed and changed, by how much, and the alerts.
- `show_history`: a config's recent snapshots and what changed between them (read-only).
- `run_demo`: the offline demo in a temporary folder; returns its summary and sample file paths.
- `get_reference`: the config reference, config JSON Schema, skill, guide or an example config.

The same reference is served as MCP resources (`plumbscout://docs/config`, `plumbscout://schema/config`,
`plumbscout://examples/{name}`, ...), with three prompts (`compare_supplier_lists`, `map_new_supplier`,
`price_history_report`). Details: [Connect your agent](docs/CONNECT_YOUR_AGENT.md).

Skill: `plumbscout skill install` adds the PlumbScout skill to Claude Code. For Claude.ai or Claude
Desktop, zip the folder that `plumbscout skill path` prints and upload it as a skill in Claude's settings.

ChatGPT and Grok only connect to MCP servers on the internet, which PlumbScout does not offer, and
there is no Grok CLI to set up.

## Next steps

1. Pick a layout and save it as your config: `plumbscout templates`, then
   `plumbscout templates named_catalogue > scout.json`.
2. Scan your supplier's page twice; the second scan shows what changed:
   `plumbscout scan supplier.html --config scout.json` (see [Quick start](#quick-start)).
3. Re-scan on a schedule and get a Slack or Discord message:
   [Watch a supplier](#watch-a-supplier-and-get-alerted).
4. Prefer a window? `plumbscout gui` opens the desktop app (Ctrl+K, then "Load demo"). Press `?`
   for guided tours of each screen; `plumbscout guide` prints the same tours in the terminal.

The [Quickstart](docs/QUICKSTART.md) walks through all of this step by step.

## Why PlumbScout?

Page-change monitors tell you *"something on this page changed"*. That's useless on a 2,000-row
price list. PlumbScout understands the **table**:

| | Generic page monitors | Spreadsheet + manual compare | **PlumbScout** |
|---|:---:|:---:|:---:|
| Row-level diff (added / changed / removed) | ✗ | manual | **✓** |
| Exact `Decimal` price deltas and % change | ✗ | formulas | **✓** |
| Threshold alerts ("price rose ≥ 10%") | ✗ | ✗ | **✓** |
| Full snapshot history, compare any two | ✗ | if you save copies | **✓** |
| Runs locally, no account, no cloud | varies | ✓ | **✓** |
| Desktop app **and** scriptable CLI (cron / CI exit codes) | varies | ✗ | **✓** |

Built for buyers, merchandisers, e-commerce teams, wholesalers, and anyone who re-prices from
supplier catalogues: plumbing, electrical, hardware, parts, B2B distribution.

## Features

- 🧭 **Schema Mapper.** Paste or load HTML, inspect the raw table, map columns to typed fields
  (`str`, `int`, `float`, `decimal`), mark price and unique-key columns, and preview the extraction live.
  Full **undo/redo**.
- 🧩 **Template gallery.** Five ready-made layouts (SKU + price, named catalogue,
  multi-currency, tiered wholesale, BOM parts), applied in one click.
- 🔒 **Allowlist-only scanner.** Fetches only domains you approve, validates every redirect
  before contact, paces requests, and keeps a disk cache for offline re-runs.
- 📊 **Price diff table.** KPI counters, colour-coded status, `Decimal` deltas and % change, filter
  and search. Export to **JSON, CSV, Markdown or HTML**, plus **JUnit XML** from the CLI for CI
  dashboards (`--report` can be repeated to write several formats in one run). Exports are
  formula-injection and XSS safe. See [Reports](docs/REPORTS.md).
- 🚨 **Alert rules.** Flag price rises, drops, removals or additions above your thresholds, live in
  the app and as exit codes in the CLI.
- ⏱️ **Scheduled scans.** `plumbscout watch` re-scans on an interval and posts to **Slack, Discord or
  any webhook**. The desktop app has an auto-scan timer with tray notifications.
- 🕓 **Snapshot history.** Every scan that finds a change is saved as an atomic, UUID-named
  snapshot (identical re-scans are not stored again). Browse, inspect, compare any two, and export
  the full history. History is never deleted automatically: set `keep_snapshots` (or `--keep N`)
  to keep only the newest N.
- ⌨️ **Keyboard-first.** `Ctrl+K` command palette, `Ctrl+R` scan, `Ctrl+Z / Ctrl+Y` undo/redo,
  `?` or `F1` for guided tours of each screen, remembered layout.
- 🎨 **Plumbnote design system.** Sidebar navigation, a page header with *Open catalogue* and
  *Run scan*, empty states, an error banner with *Retry* when a scan fails, and PlumbScout's pink
  accent. Dark and light themes, plus System (follows the OS) when set in PlumbCenter.
- 🤖 **AI agents.** A local MCP server (`plumbscout mcp`) with tools, resources and prompts, a
  Claude Code plugin, and a Claude skill. See [below](#use-it-from-claude-cursor-vs-code-or-your-terminal-agent).
- ✅ **GitHub Action.** `uses: plumbnote/plumbscout@v1.3.0` scans or diffs in CI, writes reports and
  fails the step when an alert fires. See [GitHub Action](docs/GITHUB_ACTION.md).
- 📦 **Ships everywhere.** One-line installers (with a Start Menu shortcut on Windows),
  `pipx`/`uv` friendly, and a standalone Windows `.exe` on every release.

## More ways to install

<details>
<summary>Other ways to install, and installer options</summary>

```sh
# uv (use main instead of v1.3.0 for the development version)
uv tool install "plumbscout @ https://github.com/plumbnote/plumbscout/archive/v1.3.0.tar.gz"

# From source (for development)
git clone https://github.com/plumbnote/plumbscout.git
cd plumbscout && pip install -e ".[dev]"
```

**No Python?** Download `PlumbScout.exe` from the
[latest release](https://github.com/plumbnote/plumbscout/releases/latest) and run it.

Installer options: the installers install the v1.3.0 release; `PLUMBSCOUT_REF=main` (or another tag) changes that, `PLUMBSCOUT_INSTALL_DRY_RUN=1` prints
the plan without changing anything. PowerShell also accepts `-Ref`, `-NoShortcut`,
`-NoPathUpdate` and `-DryRun` when you run the script from a file.

The one-line installers use `pipx` if you have it, then `uv`, then a private virtualenv. They never
need admin or sudo, never edit your shell profile, and never run a downloaded binary. On Windows
the installer also adds a per-user **PlumbScout** Start Menu shortcut (with the app's icon) for
every method, pipx, uv or virtualenv, so Windows search finds the app; `-NoShortcut` skips it.
</details>


## Quick start

```sh
plumbscout gui                         # open the desktop app → Ctrl+K → "Load demo"
```

Or from the terminal:

```sh
plumbscout templates named_catalogue > scout.json   # start from a template config
plumbscout scan supplier.html --config scout.json   # first snapshot
# ...the supplier updates the page...
plumbscout scan supplier.html --config scout.json --report changes.html
```

```text
Change report: {"added": ["PUMP-70"], "changed": ["PIPE-15", "TRV-01", "VALVE-15"], "removed": ["FLUX-250"], ...}
3 changed, 1 added, 1 removed, 5 unchanged (9 products in this scan)
  CHANGED  PIPE-15   price 21.80 -> 24.90 (+3.10, +14.22%)
  ...
Wrote report to changes.html
ALERT [critical] PIPE-15.price increased by +14.22% (threshold: >= +10.0%)
ALERT [warning] TRV-01.price dropped by -20.36% (threshold: <= -20.0%)
```

Have two saved copies of a price list? Compare them directly, without any history:

```sh
plumbscout diff last-week.html this-week.html --config scout.json --report changes.csv
```

### A broken page is never "everything was removed"

If the supplier's page is down, empty, half-loaded or redesigned, the scan **fails with an error
and saves nothing**. It is not recorded as a snapshot and no "removed" alert fires. The same
applies when more than half of the known products vanish in one scan: that is far more often a
changed layout than a real delisting, so PlumbScout stops and tells you. If the supplier really
did drop them, re-run once with `--allow-mass-removal` (desktop app: tick *Accept mass removal*).

## Watch a supplier and get alerted

```sh
plumbscout watch https://supplier.example.com/prices --config scout.json \
  --every 6h --max-rise 5 --webhook https://hooks.slack.com/services/XXX
```

- `--every` takes `30s`, `15m`, `6h` or `1d` (10 s minimum, to stay polite to suppliers).
- `--notify-on alerts|changes|always` sets when the webhook fires. The payload carries `text`
  (Slack), `content` (Discord) and structured `counts` and `alerts` for anything else.
- If a scan fails (site down, layout changed), the webhook gets one "scan FAILED" message and
  one more when it works again, whatever `--notify-on` says. It is not repeated every interval.
  A webhook or report that cannot be written is logged and the watch keeps running.
- `--fail-on-alert` stops and exits `1` when a rule fires. Use it in cron or CI. A failure exits
  `2` when you can fix it (bad config, a page that is not a catalogue) and `3` when the network or
  disk failed, so a script can tell them apart (see [Exit codes](#exit-codes)). With `--max-runs`,
  a watch whose last scan failed exits with that failure's code; Ctrl-C exits `130`.
- `--report latest.md` rewrites a JSON, CSV, Markdown, HTML, plain-text or JUnit (`.xml`) report
  after every run; repeat `--report` for several formats.
- `scan` and `watch` always fetch the live page. `scan --offline` re-reads the last cached copy
  instead (`--refresh` is still accepted and changes nothing).
- The report and alerts are written before anything is printed, so a console that cannot show a
  product name never loses them.

Alert thresholds can live in your config so every run uses them:

```json
{
  "alerts": {
    "max_price_increase_pct": 10,
    "max_price_decrease_pct": 20,
    "max_removed_count": 1,
    "max_added_count": null
  }
}
```

**Run it free on GitHub Actions:** this repository is a GitHub Action (`uses: plumbnote/plumbscout@v1.3.0`).
It installs PlumbScout from PyPI, runs `scan` or `diff` with `--fail-on-alert`, writes HTML, JSON,
Markdown and JUnit reports, adds the changes to the job summary, can comment on the pull request,
and fails the step when a price alert fires. See [GitHub Action](docs/GITHUB_ACTION.md) and the
ready workflows in [`examples/github-action`](examples/github-action/). More in
[Watch and alerts](docs/WATCH_AND_ALERTS.md).

## The desktop app

```sh
plumbscout gui        # or: plumbscout-gui, python -m plumbscout gui, or the Start Menu shortcut
```

| Schema | Scanner |
|---|---|
| ![Schema](docs/screenshots/schema-mapper.png) | ![Scanner](docs/screenshots/scanner.png) |
| **Price diff + alert rules** | **History** |
| ![Price diff](docs/screenshots/price-diff.png) | ![History](docs/screenshots/history.png) |

- **Sidebar:** the four pages (Schema, Scanner, Price diff, History), then *Guide* (`?` or `F1`,
  guided tours of each screen), *Commands* (`Ctrl+K` command palette) and the dark/light theme
  switch (also View > Toggle dark / light theme).
- **Page header:** the page title, *Open catalogue* (`Ctrl+O`) and the primary *Run scan*
  (`Ctrl+R`, scans and saves a snapshot).
- **States:** Price diff and History show an empty state until there is data, a spinner runs
  while a scan is in progress, and a failed scan shows an error banner with *Retry*.
- **Theme:** dark or light. If PlumbCenter's shared setting (`~/.plumbnote/settings.json`) is
  `system`, the app follows the OS theme while it runs. The accent is PlumbScout's pink.
- **Help menu:** *Guide and tours* and *Check for updates at startup* (see [Privacy](docs/PRIVACY.md)).

The app is 100% native Qt 6: no embedded browser, no local web server. Scans run on a background
thread, so the UI never freezes on a slow supplier. More in [The desktop app](docs/DESKTOP_APP.md); the design and its audits are in [docs/UI_AUDIT.md](docs/UI_AUDIT.md) and [docs/PERFORMANCE_AUDIT.md](docs/PERFORMANCE_AUDIT.md).

## CLI reference

| Command | What it does |
|---|---|
| `plumbscout demo [--out DIR]` | Offline demo on bundled sample catalogues: diff, alerts, reports |
| `plumbscout scan SOURCE [--config F] [--report F]... [--fail-on-alert] [--keep N]` | Scan an `.html`/`.csv` file or allowlisted URL, diff it against the last snapshot, save a new one |
| `plumbscout diff OLD NEW [--config F] [--report F]...` | Compare two catalogue pages or `.csv` files directly; snapshot history is not read or written |
| `plumbscout watch SOURCE --every 6h [--webhook URL] [--max-runs N]` | Scheduled scans with alerts and notifications |
| `plumbscout templates [ID]` | List built-in layouts, or print one as a ready config |
| `plumbscout import-history --config F [--from DIR]` | Copy snapshots from the pre-1.2.0 history location next to the config (never moves or deletes; refuses if the destination already has snapshots) |
| `plumbscout history [--json \| --csv] [--config F]` | List or export every snapshot (`--json`: a list of `{id, created_at, records}`, oldest first) |
| `plumbscout compare FIXTURE [--previous SNAPSHOT]` | Compare a fixture against a snapshot |
| `plumbscout extract FIXTURE` | Extract records from a fixture to JSON |
| `plumbscout init` | Print a default config |
| `plumbscout cache --clear [--config F]` | Delete PlumbScout cache entries (only its own SHA-256 files) |
| `plumbscout gui` | Open the desktop app |
| `plumbscout guide [TOUR] [--list]` | Step-by-step guide to the screens and commands (the app's `?` guide) |
| `plumbscout check-update` | Ask GitHub Releases whether a newer PlumbScout is out (see [Privacy](docs/PRIVACY.md)) |
| `plumbscout mcp` / `plumbscout mcp setup [--client C] [--print]` | Run the local MCP server, or connect it to an AI app ([details](#use-it-from-claude-cursor-vs-code-or-your-terminal-agent)) |
| `plumbscout skill install \| path` | Install the Claude skill to `~/.claude/skills/plumbscout/`, or print the packaged file |

### Exit codes

The same table in every Plumb app:

| Code | Meaning |
|---|---|
| 0 | Success; nothing wrong found |
| 1 | Ran fine, and the result is negative: a problem/finding/alert/regression was found, a check failed, or a gated call was denied |
| 2 | Usage, configuration or input error (bad flags, bad config file, unreadable/invalid/empty input) |
| 3 | Runtime/environment error the user did not cause directly (network, I/O, missing dependency or tool, unexpected internal error) |
| 130 | Interrupted (Ctrl-C) |

In PlumbScout:

- `0`: the scan, diff or watch ran. Alerts only change the code with `--fail-on-alert`.
- `1`: an alert rule fired and `--fail-on-alert` was given (`scan`, `diff`, `watch`).
- `2`: bad flags, a missing or invalid config, a missing source file, a page that is not a
  catalogue, a URL the allowlist or `--offline` refuses.
- `3`: the site is unreachable or returned an error, a report cannot be written, the bundled demo
  failed, an unexpected internal error.
- `130`: Ctrl-C, including stopping `watch`.

Errors print one line to stderr (`plumbscout: error: ...`), never a traceback. Add `--debug`
(`plumbscout --debug scan ...`) or set `PLUMB_DEBUG=1` (any value but empty or `0`) to see the traceback.

### Alert flags and configuration

Alert flags on `scan` and `watch`: `--max-rise PCT`, `--max-drop PCT`, `--max-removed N`,
`--max-added N` (`0` disables a rule). A currency change or a price that disappears always raises
an alert, and so does a scan in which more than half of the known products (when there are at
least 5) change price at once
(often a currency or VAT switch on the supplier's side). With `--fail-on-alert` any alert exits
`1` (see [Exit codes](#exit-codes)).

<details>
<summary>Full config reference</summary>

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
</details>

### Environment variables

PlumbScout needs no API keys or secrets. Everything lives in the JSON config above. These
optional variables change its behaviour:

| Variable | Used by | Purpose |
|---|---|---|
| `QT_QPA_PLATFORM=offscreen` | desktop app, tests | Run Qt without a display (CI, servers) |
| `PLUMB_DEBUG=1` | CLI | Print the full traceback on errors (same as `--debug`; any value but empty or `0`) |
| `PLUMBSCOUT_NO_UPDATE_CHECK=1` | desktop app, `check-update` | Never check GitHub Releases for a newer version |
| `PLUMBNOTE_HOME` | desktop app | Folder holding shared PlumbCenter `providers.json` / `settings.json` (default `~/.plumbnote`) |
| `PLUMBSCOUT_REF`, `PLUMBSCOUT_METHOD`, `PLUMBSCOUT_INSTALL_DIR`, `PLUMBSCOUT_BIN_DIR`, `PLUMBSCOUT_INSTALL_DRY_RUN` | installers | Pin a tag, force `pipx`/`uv`/`venv`, choose folders, dry-run |

Keep webhook URLs out of committed files: they are secrets. Pass them from your CI's secret
store, as the [GitHub Actions recipe](examples/github-action/price-watch.yml) does.

## Security & privacy

- Runs entirely on your machine. No telemetry, no account, no cloud. The desktop app checks GitHub
  Releases for a newer version at startup (one request, no data; turn it off in the Help menu or
  with `PLUMBSCOUT_NO_UPDATE_CHECK=1`). Every request PlumbScout can make: [Privacy](docs/PRIVACY.md).
- Network access is **deny-by-default**: only allowlisted domains, with every redirect checked
  before contact.
- Hosts that resolve to loopback, private-network or cloud-metadata addresses are refused, even
  when allowlisted, unless you set `"allow_private_hosts": true`. Only `http`/`https` URLs are
  fetched. Fetches have a timeout and a 10 MB size cap.
- Webhooks must use `https://` (plain `http://` only for localhost), may not point at private
  addresses, and redirects are not followed. Credentials and query strings are stripped from the
  catalogue URL before it is logged or sent in a notification.
- No AI or third-party service is ever called. The PlumbCenter provider sync only reads a local
  file to show which provider is active.
- Exports neutralise spreadsheet formulas, and HTML reports escape all scraped content.
- Snapshot filenames are UUIDs, so hostile catalogue keys can't cause path traversal.

See [SECURITY.md](SECURITY.md) to report a vulnerability.

## FAQ

Moved to [Troubleshooting](docs/TROUBLESHOOTING.md#faq): JavaScript pages, which rows are read,
where your data is, and the common errors. Help and response times: [SUPPORT.md](SUPPORT.md).
Plans: [ROADMAP.md](ROADMAP.md).

## Contributing

Issues and PRs are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md).

```text
plumbscout/            core library + CLI (Qt-free: extraction, retrieval, snapshots, diffs, alerts, scheduler)
plumbscout/ui/         desktop app panels (Schema Mapper, Scanner, Diff, History, template gallery)
tests/                 pytest suite, including offscreen GUI tests
example/               sample catalogue page and config used by the app's "Load demo"
examples/              runnable examples, each with a README (diff, scan, JUnit in CI, MCP client, Action)
docs/                  guides and the documentation website (python scripts/build_site.py _site)
plugins/plumbscout/    the Claude Code plugin (MCP server + skill); .claude-plugin/ is its marketplace
action.yml             the GitHub Action
demo/                  runs the offline demo from a checkout (python demo/run.py; same as `plumbscout demo`)
install.ps1, install.sh   one-line installers
build.ps1, scripts/    Windows .exe build, smoke test, screenshot capture
```

```sh
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest            # full suite, including headless GUI tests
python scripts/capture_screenshots.py        # regenerate README screenshots
```

If PlumbScout saved you from a surprise price hike, a ⭐ helps other buyers find it.

## More from Plumbnote

- **[PlumbDoctor](https://github.com/plumbnote/plumbdoctor)**: finds the first broken handoff in a failed automation run and proves the fix.
- **[PlumbStudio](https://github.com/plumbnote/plumbstudio)**: turns one product brief into reviewed, scheduled marketing copy, kept on your machine.
- **[PlumbGate](https://github.com/plumbnote/plumbgate)**: allows, denies or holds an AI agent's tool call for human approval, with a tamper-evident log.
- **[PlumbCode](https://github.com/plumbnote/plumbcode)**: when one AI coding CLI hits its limit, hands the task to the next in the same working tree.
- **[PlumbCenter](https://github.com/plumbnote/plumbcenter)**: one window and one CLI to install, run and update every Plumbnote app.
- **[PlumbBridge](https://github.com/plumbnote/plumbbridge)**: turns an OpenAPI description into tools an AI agent can call, as a local MCP server.
- **[PlumbCheck](https://github.com/plumbnote/plumbcheck)**: unit tests for what your AI agent *does*: tool calls, approvals and prompt injection, replayed from fixtures in CI.
- All projects: [github.com/plumbnote](https://github.com/plumbnote) · [plumbnote.com](https://plumbnote.com)

## License

[MIT](LICENSE). Built by [Plumbnote](https://plumbnote.com). Part of the Plumbnote open-source
toolkit alongside [PlumbCenter](https://github.com/plumbnote/plumbcenter) and friends.
