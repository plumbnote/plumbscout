# Quickstart

From nothing to a price-change report in five steps. Every command here runs offline except step 5.

## 1. Install

Any OS with Python 3.11 or later:

```sh
pipx install plumbscout
```

No Python? On Windows, download `PlumbScout.exe` from the
[latest release](https://github.com/plumbnote/plumbscout/releases/latest). Other ways (one-line
installers, uv, from source) are in the [README](https://github.com/plumbnote/plumbscout#install).

Check it:

```sh
plumbscout --version
```

## 2. See it work on sample data

```sh
plumbscout demo
```

This compares two bundled sample price lists, raises the alerts and writes HTML, CSV, Markdown,
JSON and text reports to `./plumbscout-demo/`. Open `plumbscout-demo/report.html` in a browser.

## 3. Describe your supplier's table

List the built-in column layouts, then save the one closest to your supplier's table as your config:

```sh
plumbscout templates
plumbscout templates named_catalogue > scout.json
```

`named_catalogue` reads the SKU from column 0, the name from column 1 and the price from column 2
(columns count from 0). Edit `column_indexes` in `scout.json` if your columns differ. Every key is
explained in the [config reference](../plumbscout/reference/config.md).

Save your supplier's price list from the browser (Ctrl+S) as `supplier.html`, or export it as
`supplier.csv`, and check that PlumbScout reads it right. A first scan prints any row it could not
read:

```sh
plumbscout scan supplier.html --config scout.json
```

```text
No previous snapshot found - this is the first snapshot.
Saved new snapshot with ID 3f0c...
```

The snapshot is stored in `.history/` next to `scout.json`.

## 4. Scan again when the list changes

Next week, save the new list over the old file and scan again, writing a report:

```sh
plumbscout scan supplier.html --config scout.json --report changes.html
```

PlumbScout prints what was added, removed and changed, by how much, and an `ALERT` line for each
rule that fired (by default: a rise of 10% or more, a drop of 20% or more, any removed product).
Tune the rules with `--max-rise`, `--max-drop`, `--max-removed` and `--max-added`, or an `"alerts"`
block in `scout.json`.

Have two saved copies and no history? Compare them directly:

```sh
plumbscout diff last-week.html this-week.html --config scout.json
```

## 5. Watch the live page

Add the supplier's domain to the allowlist in `scout.json` (an empty allowlist blocks all network
access):

```json
"allowlist": ["supplier.example.com"]
```

Then scan the live page every six hours and post alerts to Slack:

```sh
plumbscout watch https://supplier.example.com/prices --config scout.json --every 6h --webhook https://hooks.slack.com/services/XXX
```

## Where next

- Prefer a window? `plumbscout gui`, then press `?` for guided tours of each screen.
  The same tours are in the terminal: `plumbscout guide`.
- Ask Claude, Cursor or VS Code about your price lists: [Connect your agent](CONNECT_YOUR_AGENT.md).
- Run it in CI: [GitHub Action](GITHUB_ACTION.md) and [Reports](REPORTS.md).
- Something off? [Troubleshooting](TROUBLESHOOTING.md).
