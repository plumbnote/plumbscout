# Troubleshooting

Run any command with `--debug` (`plumbscout --debug scan ...`) or set `PLUMB_DEBUG=1` to see the
full traceback instead of the one-line error.

## Exit codes

| Code | Meaning in PlumbScout |
|---|---|
| 0 | The scan, diff or watch ran. Alerts only change the code with `--fail-on-alert` |
| 1 | An alert rule fired and `--fail-on-alert` was given |
| 2 | Something you can fix: bad flags, a missing or invalid config, a missing source file, a page that is not a catalogue, a URL the allowlist or `--offline` refuses |
| 3 | The network or disk: the site is unreachable or returned an error, a report cannot be written, an unexpected internal error |
| 130 | Interrupted (Ctrl-C), including stopping `watch` |

## Common errors

**`Failed to fetch ...: supplier.example.com cannot be fetched`** (exit 2). The domain is not in the
config's `allowlist`, and an empty `allowlist` blocks all network access. Add
the supplier's domain: `"allowlist": ["supplier.example.com"]`. Local files always work.

**`Host ... resolves to a non-public address`** (exit 2). Hosts that resolve to loopback, your local
network or cloud metadata addresses are refused even when allowlisted. Set
`"allow_private_hosts": true` to scan a server on your own network.

**`No table rows found in HTML`** (exit 2). The page has no table PlumbScout can
read: the supplier's site is down, shows a login page, or builds the table with JavaScript. Nothing
was saved and nothing is reported as removed. For JavaScript pages, save the page from your browser
(Ctrl+S) and scan the file, or use the supplier's export or static URL.

**`3 of 4 known products are missing from this scan ... Nothing was saved.`** (exit 2). When more
than half the known products vanish in one scan, PlumbScout refuses it: that is far more often a changed
page layout than a real delisting, so PlumbScout stops and saves nothing. Check the page with
`plumbscout diff` against the last good copy. If the supplier really did drop them, run once with
`--allow-mass-removal` (desktop app: tick *Accept mass removal*).

**`Expected decimal, got ...`** A price cell holds text that is not a number. Cells such as `POA` or
`12.50 net` are skipped with a warning and the rest of the table is read; if half or more of the
rows cannot be read, the scan fails because the layout probably changed. Check `column_indexes`.

**Prices are 1000 times too small or too large.** The number format was guessed per cell. A German
`1.049,00` needs `"decimal_separator": ","`; set it for any catalogue that writes thousands with a dot.
See [`examples/currencies`](https://github.com/plumbnote/plumbscout/tree/main/examples/currencies).

**`... price_currency changed from EUR to USD; prices are not comparable`.** The currency in a price
cell changed. This is an alert on purpose: no percentage is calculated across currencies.

**`warning: no snapshots in ..., but ... has snapshots`.** Since 1.2.0, a relative `history_dir`
is next to the config file, not in the folder you ran the command from. If those older snapshots
belong to this config, copy them: `plumbscout import-history --config scout.json`.

**The same product appears twice with different values.** Exact repeated rows are collapsed with a
warning. The same key with different values stops the scan: add a column (for example the
currency) to `unique_key_fields`.

**`Interval must be at least 10 seconds`.** The `watch` minimum, to stay polite to suppliers.

## AI apps and MCP

**The AI app does not list PlumbScout.** Restart the app after `plumbscout mcp setup`. Check the
entry with `plumbscout mcp setup --client <app> --print`; its `command` must be a Python that has
PlumbScout installed.

**The Claude Code plugin fails with `invalid choice: 'mcp'`.** uv started an old cached PlumbScout
(before 1.2.0, which added `mcp`). Refresh it once: `uvx --refresh plumbscout --version`.

**The plugin times out on first start.** The first `uvx plumbscout mcp` downloads PlumbScout and Qt
(about 20 seconds). Run `uvx plumbscout --version` once in a terminal, then restart Claude Code.

## The desktop app

**`qt.qpa.plugin: Could not load the Qt platform plugin`** on Linux: install the Qt runtime
libraries (`sudo apt-get install libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libxcb-cursor0`). On a server without a
display, set `QT_QPA_PLATFORM=offscreen` (tests do this).

**Turn off the update check.** Help > Check for updates at startup, or set
`PLUMBSCOUT_NO_UPDATE_CHECK=1`. See [Privacy](PRIVACY.md).

## FAQ

**Does it work with JavaScript-rendered pages?** PlumbScout reads the HTML the server returns.
For JS-only pages, save the page from your browser (Ctrl+S) and scan the file, or point it at the
supplier's static or export URL.

**Can I scrape any website with it?** It is designed for price lists you are permitted to access:
allowlists, pacing, caching and a 10-second minimum watch interval keep it polite. Respect each
site's terms.

**Which rows does it read?** Every data row (`<tr>` with `<td>` cells) of every `<table>` on the
page, nested ones included, that is wide enough for your column mapping. Tables that do not read as
a catalogue (navigation, layout) are skipped with a warning. Header rows (`<thead>`, all-`<th>`
rows, or a first row whose number columns hold column titles) are skipped automatically, and so
are single-cell section headings. Cell text has its whitespace collapsed and `<br>` read as a
space. If more rows are skipped than in the previous scan and products went missing, the alert says
so. If the page has several tables that all look like price lists, set `table_index` to pick one.

**Where is my data?** For the CLI, in `.history/` (snapshots) and `.cache/` next to your config,
or wherever `history_dir` and `cache_dir` point. The desktop app, when no config is loaded, keeps
them in your user data folder (on Windows `%APPDATA%\Plumbnote\PlumbScout`); before 1.2.0 it
used the folder it was started from (usually your home folder). If it finds an old
`.history/` there, the History tab shows a "Copy old history here" button; nothing is copied
until you click it. UI preferences are stored with Qt `QSettings`.

Still stuck? See [SUPPORT.md](https://github.com/plumbnote/plumbscout/blob/main/SUPPORT.md).
