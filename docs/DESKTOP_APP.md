# The desktop app

```sh
plumbscout gui
```

Also `plumbscout-gui`, the Start Menu shortcut the Windows installer adds, or `PlumbScout.exe`.
The app is native Qt 6: no embedded browser and no local web server. Scans run on a background
thread, so a slow supplier never freezes the window.

## The guide

Press `?` or `F1` (Help > Guide and Tours) for guided tours of each screen. Picking a tour switches
to the screen it explains; Back and Next step through it. The same tours are in the terminal:

```sh
plumbscout guide --list
plumbscout guide schema
```

## The four screens

| Screen | What you do there |
|---|---|
| 1. Schema | Load a saved page (Load HTML File) or the demo (Load Demo), Inspect Table, map columns to fields (Add Field), pick a Column Layout, check with Run Extraction Preview, Save Config JSON |
| 2. Scanner | Set the source path or URL, the allowlist and pacing; Dry-Run Preview; Scan & Save Snapshot; Auto-scan every N minutes |
| 3. Price Diff | Counts, the colour-coded change table, alert rules (Max Rise, Max Drop, Max Removed), exports |
| 4. History | Every snapshot; Compare Selected; Export History JSON or CSV; Copy Old History Here |

![Schema Mapper](screenshots/schema-mapper.png)

## Keys

| Key | Action |
|---|---|
| `?` or `F1` | Guide and tours |
| `Ctrl+K` | Command palette: type to find any command |
| `Ctrl+R` | Run scan and save snapshot |
| `F5` | Refresh history |
| `Ctrl+O` / `Ctrl+S` | Open a saved page / save the config |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo a schema edit |

## Settings

The window layout, splitters and alert rules are remembered with Qt `QSettings`. View > Toggle
Dark / Light Theme switches the theme. Help > Check for Updates at Startup turns the update check
on or off (see [Privacy](PRIVACY.md)).

With no config loaded, snapshots and the cache live in your user data folder (on Windows
`%APPDATA%\Plumbnote\PlumbScout`).
