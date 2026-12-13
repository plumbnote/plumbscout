# Changelog

All notable changes to PlumbScout are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.3.1] - 2026-12-13

### Added

- **Run demo comparison** (Schema page, File menu, command palette, and the empty Price diff
  page): scans this week's and next week's bundled sample price lists, so a first-time user sees
  a real diff, with a price rise, a drop, a removed and a new product, and the alert rules they trip.
- The Guide opens once on first run.

### Changed

- Demo data stays in a labelled demo workspace. **Leave demo**, opening your own HTML file or
  loading a config restores your own history folder and alert rules; before, the demo's temp
  folder stayed the History folder for the rest of the session.
- The status bar says "AI: not needed" instead of "PlumbCenter: No active provider" when no
  PlumbCenter provider is active.

## [1.3.0] - 2026-12-13

### Added

- **MCP resources, prompts and instructions.** The MCP server serves the config reference, the
  config JSON Schema, the skill, the guide and one example config per built-in layout as
  `plumbscout://` resources; offers three prompts (`compare_supplier_lists`, `map_new_supplier`,
  `price_history_report`); sends `instructions` on `initialize`; and has a `get_reference` tool
  with the same text for clients that only support tools.
- **JUnit reports.** `--report junit.xml` (any `.xml`) writes JUnit XML: one failing test case per
  alert rule that fired. `--report` can be repeated to write several formats in one run.
- **GitHub Action.** `uses: plumbnote/plumbscout@...` installs PlumbScout from PyPI, runs `scan` or
  `diff` with `--fail-on-alert`, writes HTML, JSON, Markdown and JUnit reports, fills the job
  summary and can comment on the pull request. `examples/github-action/` has ready workflows.
- **Guide.** `?` or F1 in the desktop app opens guided tours of the four screens;
  `plumbscout guide` prints the same tours.
- **Update check.** The desktop app checks GitHub Releases for a newer version on a background
  thread at startup (one request, no data sent); `plumbscout check-update` does it on demand. Off
  with Help > Check for Updates at Startup or `PLUMBSCOUT_NO_UPDATE_CHECK=1`.
- **Claude Code plugin** (`plugins/plumbscout`, with a marketplace in `.claude-plugin/`):
  `claude plugin install plumbscout --marketplace plumbnote/plumbscout`.
- **MCP Registry listing** (`server.json`, `io.github.plumbnote/plumbscout`), published by the PyPI
  workflow after each upload.
- Documentation: `docs/` guides (quickstart, connect your agent, troubleshooting, reports, watch and
  alerts, GitHub Action, desktop app, privacy, benchmark), a website built from them, runnable
  `examples/`, `SUPPORT.md`, `ROADMAP.md` and `CODEOWNERS`.

### Changed

- **New look: the Plumbnote design system** (`plumbnote-common` 0.2, shared with PlumbCenter).
  Sidebar navigation with page headers in place of the toolbar and tab bar, bundled Inter and
  JetBrains Mono, Lucide icons, one primary button per page, empty states on Price diff and
  History, an error banner with Retry when a scan fails, a spinner while a scan runs, and a pink
  accent that matches PlumbScout's tile. Dark, light and System themes. Sentence case for menus,
  buttons and headers. The window paints about 0.9 s sooner on a warm start. See
  `docs/UI_AUDIT.md` and `docs/PERFORMANCE_AUDIT.md`.
- The README FAQ moved to `docs/TROUBLESHOOTING.md`.
- The GitHub Actions recipe moved to `examples/github-action/price-watch.yml` and uses the Action.
- The one-line installers install the `v1.3.0` release by default.

### Fixed

- **Start Menu shortcut on every install method.** `install.ps1` now adds the per-user PlumbScout
  Start Menu shortcut for pipx and uv installs too, not only the private virtualenv, so Windows
  search finds the app. The app icon ships in the package (`plumbscout/assets/plumbscout.ico`), so
  the shortcut shows it. `-NoShortcut` still skips it.

## [1.2.0] - 2026-12-13

### Upgrade notes

- **Python 3.11 or newer** is required (3.9 and 3.10 are end-of-life).
- **Snapshot history is never deleted automatically.** `keep_snapshots` now defaults to `0`
  (keep all); set it, or pass `scan --keep N` / `watch --keep N`, to keep only the newest N.
- **One bad price no longer rejects the whole table.** A row whose price cannot be read (`POA`,
  `12.50 net`) is skipped with a warning; the scan still fails if half or more of the rows are
  unreadable. Such rows count towards the `rows_skipped` alert.
- The one-line installers install the `v1.2.0` release by default (`PLUMBSCOUT_REF=main` for the
  development version).
- **Relative `history_dir` and `cache_dir` now follow the config file's folder**, not the working
  directory. If you ran scans from another folder, run `plumbscout import-history --config F` to
  copy that `.history/` next to the config (or move it yourself).
- **The desktop app without a loaded config stores history and cache in the user data folder**
  (Windows: `%APPDATA%\Plumbnote\PlumbScout`) instead of the folder it was started from.
- **Cell whitespace is now collapsed**: a line break plus indentation inside a cell becomes one
  space, and `<br>` is a space. The first scan after upgrading may show one-time name changes on
  such rows. Product keys stored with line breaks by older versions still match the new ones.
- **`scan` always fetches the live page**; use `--offline` to re-read the cache. `--refresh` is
  kept for compatibility and does nothing.
- **Exit codes follow the suite convention** (README, "Exit codes"): `1` only for a fired alert
  with `--fail-on-alert`; `2` for usage, config and input errors (bad or missing config, missing
  file, a page that is not a catalogue, a URL the allowlist refuses); `3` for network, I/O and
  unexpected errors (site unreachable, report not writable, a failed bundled demo); `130` for
  Ctrl-C, including stopping `watch` (it used to exit `0`). A bounded `watch --max-runs N` whose
  last scan failed exits with that failure's code. Errors are one line on stderr; `--debug` or
  `PLUMB_DEBUG=1` shows the traceback. The GitHub Actions recipe treats any non-`1` failure as a
  failed scan.
- If a config file is used and its history folder has no snapshots but the old location (the
  relative `history_dir` under the working directory or the home folder) has some, `scan`, `watch`,
  `history`, `diff` and `cache` print a one-line warning naming both folders and the `import-history`
  command. The desktop app shows the same notice in the status bar and on the History tab.
- `history --json` exports a list of `{id, created_at, records}` instead of one flat record list.

### Added

- **Use PlumbScout from Claude, Cursor, VS Code and terminal agents.** `plumbscout mcp` runs a local
  stdio MCP server (standard library only) with four read-only tools: `extract_prices`,
  `compare_price_lists` (`.html` or `.csv` files), `show_history` and `run_demo`. None fetches a URL,
  sends a webhook or writes to a snapshot history. `plumbscout mcp setup --client
  {claude-desktop,cursor,gemini}` adds it to that app's config (keeps other servers, writes a `.bak`,
  refuses a file that is not valid JSON with exit 2); `--client {claude-code,codex,opencode,vscode}`
  prints the command or entry instead. `plumbscout skill install` / `skill path` ship a Claude skill.
- `plumbscout demo`: an offline end-to-end demo on two bundled sample supplier catalogues. It runs
  the real engine (extraction, snapshots, diff, alerts, reports) and shows a broken page being
  rejected. Replaces the old `demo/run.py`, which did not use the engine.
- `plumbscout diff OLD NEW`: compare two catalogue pages directly without snapshot history.
- `scan`, `diff` and `watch` read `.csv` price lists as well as HTML pages, like the MCP tools.
- `scan --keep N` and `watch --keep N` keep only the newest N snapshots for that run.
- The standalone `PlumbScout.exe` runs `PlumbScout.exe mcp` and `PlumbScout.exe skill path|install`,
  so AI apps can use it without Python; `mcp setup` from the exe registers the exe itself.
- Releases build an unsigned MSIX package for Microsoft Store submission (the Store signs it;
  see `docs/MICROSOFT_STORE.md`), and a PyPI publish workflow using trusted publishing.
- `plumbscout import-history --config F [--from DIR]`: copy snapshots from the pre-1.2.0 history
  location into the config's history folder. It never moves or deletes, and refuses if the
  destination already has snapshots. The desktop app's History tab has a matching
  "Copy Old History Here" button, shown only when old snapshots are found. Both look in the same
  places: the config's relative `history_dir` (default `.history`) under the working folder and
  the home folder.
- `plumbscout --help` ends with examples and the exit codes.
- Errors start with `plumbscout: error:`, the same prefix argparse uses.
- Clearer errors: an empty allowlist says which domain to add and how; `--offline` without a
  cached copy says to run once without `--offline`.
- A readable text summary of every change on `scan` and `diff`, and a `.txt` report format.
- Price cells with a currency symbol or code and either decimal convention (`€24.00`,
  `24,00 EUR`, `USD 1,299.50`). The currency is stored as `<field>_currency`.
- Alerts for a currency change and for a price that disappears. Removal alerts name the products.
- Optional price fields may be empty; section-heading rows (single `colspan` cell) are skipped
  with a warning; exact duplicate rows are collapsed with a warning.
- Config keys `timeout`, `max_response_bytes` and `allow_private_hosts`.
- Config key `decimal_separator` (`","` or `"."`) to remove number-format guessing. Without it,
  `0,125` is now read as 0.125 (it was 125).
- Only known symbols and ISO 4217 codes count as a currency; `12.50 net` is rejected.
- A `rows_skipped` alert when more rows were skipped than in the previous scan and products are
  missing: the removals may be rows that could not be read.
- Config keys `table_index` (pick one table on a page with several) and `keep_snapshots`.

### Changed

- The README opens with Install (one command per OS), First run (`plumbscout demo`) and Next
  steps. The installers and the demo end by saying what to run next.
- `plumbscout --help` shows `<command>` instead of the full command list in the usage line.

- **A scan that loses more than half of the known products is rejected** as a broken extraction
  and nothing is saved. Pass `--allow-mass-removal` (desktop app: *Accept mass removal*) when the
  removal is real. Previously a redesigned page was saved as "everything removed, everything added".
- **Hosts resolving to loopback, private or link-local addresses are refused** even when
  allowlisted. Set `"allow_private_hosts": true` to scan a server on your own network.
- `watch` and the desktop auto-scan always fetch the live page. They used to re-read the disk
  cache on every run unless `--refresh` was given, so a watched URL never showed a change.
- A one-off `scan` served from the cache now says so.
- Desktop diff table: a changed row shows only the fields that changed, with signed deltas
  (`+3.10`, `+14.22%`), so the price columns no longer scroll off screen.
- Alert rules are not evaluated on the first scan of a `watch` (there is nothing to compare with).
- Project links now point to the `plumbnote` GitHub organisation.
- `pyproject.toml` reads the version from `plumbscout/__init__.py`; the classifier is now
  `4 - Beta`.

### Fixed

- `watch` saved a change before writing the report and calling the webhook, so a failed webhook
  lost the alert for good. It now saves after them; an undelivered change is reported again on
  the next run.
- Whole-unit prices with thousands grouping (`1.234,-`, `CHF 1.234.-`) were read as 1.234.
- Discord webhook messages showed `&amp;` and `&gt;`; only the Slack `text` is escaped now.
- A page fetched from a server that sends no charset is decoded like a saved file (UTF-8, then
  `<meta charset>`, then Windows-1252) instead of as UTF-8 with replacement characters.
- `diff`, `history` and `cache` no longer warn that they "start a new baseline".
- Desktop app: a config whose `alerts` block is invalid now keeps its "Config error" status
  instead of reporting "Loaded configuration".

- A table nested in a product cell (a "SALE" badge) or a second table such as a shipping box is no
  longer read as extra products. A nested table is used only when no top-level table is a catalogue;
  when several top-level tables are read, a warning names them and suggests `table_index`.
- A first row that cannot be read as a price (for example "POA") is counted as an unreadable row, so
  the `rows_skipped` alert can fire instead of the product vanishing silently.
- Bare `http(s)://` and `www.` text in Markdown reports no longer turns into a live link.
- On a page with several tables, rows of a table that was then rejected (a teaser or totals table)
  made the same products in the real price list count as duplicates, so they were dropped and
  reported as removed, or the scan failed with a duplicate-key error.
- `watch --max-runs N` exited `0` when its last scan failed; it now exits non-zero.

- Round prices were stored and shown in scientific notation (`20.00` became `2E+1`). They are now
  plain (`20`); old snapshots are read correctly and do not show up as changes.
- Percent change was rounded through a binary float. It is now exact `Decimal`, rounded half-up.
- No percentage is calculated between prices in different currencies.
- A read timeout, connection reset or unknown charset from the server crashed with a traceback
  instead of a clear "failed to fetch" error.
- Webhooks followed redirects and could be pointed at private addresses.
- Catalogue URLs were logged and sent to the webhook with their credentials and query string.
- Local HTML files with a UTF-8 byte-order mark are read correctly.
- A table nested inside a cell ended the outer table, so every row after it was dropped and
  reported as removed. Each table is now parsed separately, and omitted `</td>` / `</tr>` tags no
  longer lose rows.
- A failing `watch` only wrote to stderr. The webhook now gets one message when scans start
  failing and one when they recover.
- A malformed webhook response or an unwritable report path stopped the watch loop.
- A server trickling bytes could stall a fetch for ever; `timeout` now also bounds the whole
  download.
- The private-address check now also unwraps 6to4, NAT64, Teredo and IPv4-compatible IPv6.
- "Latest snapshot" could pick an older snapshot when two scans were saved in the same clock tick
  (Windows) or when a committed `.history/` was checked out fresh (GitHub Actions recipe), so a
  scan could be diffed against the wrong baseline. Snapshots now order by a strictly increasing
  `created_at`.
- Config files saved with a byte-order mark (what Windows PowerShell's `>` writes, as in the
  README's `plumbscout templates named_catalogue > scout.json`) failed with "Invalid JSON", and
  their `alerts` block was silently ignored. UTF-8 and UTF-16 BOMs are now accepted.
- A product name the console cannot encode (for example on a Windows cp1252 console) crashed
  `scan` after the snapshot was saved and before the report and alerts were written. Output now
  replaces such characters, and the report and alerts are written before anything is printed.
- Header rows written with `<td>` cells, and catalogues nested inside a layout table, were read
  wrongly or not at all. Every table on the page is now considered, non-catalogue tables are
  skipped with a warning, and the new `table_index` key picks one table explicitly.
- Config files are type-checked (wrong types, negative thresholds and invalid alert rules are
  errors naming the key) and invalid alert rules are no longer silently ignored.
- Saving a config from the desktop app dropped the `alerts` block and any other keys it does not
  edit. Unknown keys are now kept.
- Identical re-scans are no longer stored as new snapshots; history can be limited to the newest
  `keep_snapshots` (default `0`, keep all); the latest snapshot is found through a `LATEST`
  pointer instead of reading every file.
- Allowlist entries are normalised (case, trailing dot, pasted URL, internationalised names).
- Slack and Discord messages escape `<`, `>`, `&` and `@`, and Discord payloads disable mentions,
  so scraped text cannot ping `@everyone` or a channel.
- Markdown reports escape link and image syntax and other Markdown characters in scraped text.
- Saved HTML pages in Windows-1252 or with a `<meta charset>` are decoded instead of failing;
  `scan` and `diff` warn when the encoding had to be guessed.
- More price formats: `US$`, `C$`, `A$`, `R$` and similar prefixed dollars, `5.-` / `5,-`, `-0`,
  and currency handling for `int` and `float` price fields.
- An alert fires when more than half of the known products (at least 5) change price in one scan.
- Redirects from `https` to plain `http` are refused; the cache stores the redacted URL.
- `cache` without `--clear` is a usage error and no longer creates a directory; `compare` rejects a
  previous-snapshot file of the wrong shape.
- An unbounded `watch` no longer keeps every run's result in memory.
- The price-missing alert formats the old price like the report (`6.90`, not `6.9`).
- Section-heading detection for the `rows_skipped` alert no longer depends on message wording.
- `datetime.utcnow()` (deprecated in Python 3.12) is no longer used.
- Desktop app: loading the demo never offers to copy old history into the sample folder.
- Desktop app: status colours meet WCAG AA contrast in both themes; shorter tab titles; the
  decimal separator can be set in the Schema Mapper; the demo uses the bundled sample catalogues.
- `build.ps1` uses the project virtualenv, pins PyInstaller and leaves out unused Qt modules
  (the one-folder build went from about 248 MB to about 93 MB in a local build).
- The release workflow publishes a versioned `PlumbScout-v<version>-windows-x64.exe` with a
  `SHA256SUMS.txt`, reads the version from one place, and limits write permission to the publish
  job. `plumbscout-gui` is installed as a GUI script (no console window on Windows).
- CI runs ruff and builds, installs and runs the wheel.

### Planned

- PyPI release (`pipx install plumbscout`) once the PyPI trusted publisher is set up.
- Microsoft Store listing (signed by the Store) and a macOS app bundle.

## [1.1.0] - 2026-11-30

### Added

- **Scheduled scans**: `plumbscout watch SOURCE --every 6h` re-scans on an interval (`30s`, `15m`,
  `6h`, `1d`; 10-second minimum), with `--max-runs`, `--report`, and `--fail-on-alert`.
- **Webhook notifications**: `--webhook` posts a Slack-, Discord- and generic-JSON-compatible
  payload. `--notify-on alerts|changes|always`. Only `https://` URLs are accepted (`http://` only
  for localhost).
- **Diff alert rules**: thresholds for price rise %, price drop %, removed rows and added rows.
  Rules are evaluated live in the Price Diff panel (persisted in QSettings), in the CLI through
  `--max-rise/--max-drop/--max-removed/--max-added`, and through an `"alerts"` block in the config.
- **CI/cron exit codes**: `plumbscout scan --fail-on-alert` exits `1` when a rule fires.
  `--report` writes JSON, CSV, Markdown or HTML.
- **Desktop auto-scan**: an "Auto-scan every N min" timer in the Scanner, with a system-tray
  notification when a scheduled scan trips an alert. Also available as a Command Palette entry.
- **Selector Template Gallery**: five built-in layouts (SKU & price, named catalogue,
  multi-currency, tiered wholesale, hardware BOM) with live preview.
  `plumbscout templates [ID]` prints one as a ready config.
- **Schema Mapper undo/redo**: `Ctrl+Z` / `Ctrl+Y`, an Edit menu, and toolbar buttons covering
  field edits and template applies.
- **One-line installers**: `install.ps1` (Windows) and `install.sh` (macOS/Linux) prefer pipx,
  then uv, then a private venv. No admin or sudo needed. Adds a Start Menu shortcut on Windows.
- `plumbscout --version`.
- `scripts/capture_screenshots.py` renders README screenshots offscreen with demo data.
- A GitHub Actions price-watch recipe in `examples/github-actions-price-watch.yml`.
- From Milestone B: live PlumbCenter provider and theme watcher, `Ctrl+K` command palette,
  window and splitter layout persistence, Markdown and HTML diff export, and a Windows release
  workflow.

### Fixed

- Tables with header rows (`<thead>` or all-`<th>` rows) no longer fail extraction with
  `Expected decimal, got 'Price'`. Header rows are skipped.
- The Snapshot History records pane no longer keeps showing the previous snapshot after
  Refresh when row 0 was already selected.
- The "Allowlist & Cache Scanner", "Snapshot History & Export" and "Scan & Save Snapshot" labels
  lost their `&` (Qt read it as a mnemonic marker).
- The installer no longer aborts on harmless pip warnings under Windows PowerShell 5.1.

### Changed

- The runtime dependency is now `PySide6-Essentials` (QtCore, QtGui, QtWidgets only), a much
  smaller install. A full `PySide6` install still satisfies it.
- Package metadata now uses an SPDX license expression (`setuptools>=77`) and includes keywords,
  classifiers and project URLs.
- CI tests Python 3.10–3.13 on Linux and Python 3.12 on Windows and macOS, and verifies both
  installers.

## [1.0.0] - 2026-11-26

### Added

- **Native PySide6 Qt 6 Desktop Application** — Pure desktop GUI (no web server or webview) with four integrated views:
  - **Schema Mapper** — Inspect HTML tables, map fields to declared types (`str`, `int`, `float`, `decimal`), configure column indexes, required/price/unique-key flags, preview extracted records, and load/save JSON configs.
  - **Allowlist & Cache Scanner** — Scan local HTML files or allowlisted URLs on a background Qt worker thread with redirect limits, pacing delay, disk cache, offline/refresh modes, safe SHA-256-scoped cache clearing, and dry-run preview.
  - **Price Diff Table** — KPI summary cards, status/search filtering, color-coded Added/Changed/Removed rows with Decimal price delta and % change, and formula-safe JSON/CSV export.
  - **Snapshot History & Export** — Browse UUID-named snapshots, inspect records, compare any two snapshots using active price fields, and export history to JSON or CSV.
- **PlumbCenter Shared Provider Sync** — Read-only sync with `~/.plumbnote/providers.json` (`PLUMBNOTE_HOME` override) displaying active provider/model in the status bar with strict secret sanitization.
- **Standalone Windows Packaging** — Top-level `plumbscout_app.py` launcher, multi-resolution `assets/plumbscout.ico` application icon, `build.ps1` PyInstaller build script (`-Clean`, `-OneFile`, `-SmokeTest`, `--noconfirm`), and `scripts/smoke_test_exe.py` (`--smoke-test` clean-exit verifier with process-tree cleanup).
- **CLI Desktop Launcher** — `plumbscout-gui` console/GUI entrypoint and `python -m plumbscout gui` subcommand.
- **Release Readiness** — `RELEASE_CHECKLIST.md`, packaging/privacy automated tests (`tests/test_packaging.py`), and Linux headless Qt 6 CI matrix (Python 3.10–3.12).

### Changed

- Aligned minimum supported Python version to `>=3.10` across `pyproject.toml`, `README.md`, and CI.
- Hardened CSV exports against spreadsheet formula injection and Windows `\r\r\n` double line endings.

## [0.1.0] - 2026-11-26

### Added

- Configurable schema mapping for HTML table extraction with validation.
- Permitted retrieval with domain allowlists, pre-contact HTTP redirect validation, request pacing, and disk cache.
- UUID-based atomic snapshot history with deterministic Added/Changed/Removed comparison and JSON/CSV export.
- CLI commands: `init`, `extract`, `compare`, `history`, `cache`, and `scan`.
- Automated pytest suite and MIT License.

[1.3.1]: https://github.com/plumbnote/plumbscout/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/plumbnote/plumbscout/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/plumbnote/plumbscout/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/plumbnote/plumbscout/releases/tag/v1.1.0
