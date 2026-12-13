# The desktop app

```sh
plumbscout gui
```

Also `plumbscout-gui`, the Start Menu shortcut the Windows installer adds, or `PlumbScout.exe`.
The app is native Qt 6: no embedded browser and no local web server. Scans run on a background
thread, so a slow supplier never freezes the window.

## The guide

Press `?` or `F1` (Help > Guide and tours) for guided tours of each screen. Picking a tour switches
to the screen it explains; Back and Next step through it. The same tours are in the terminal:

```sh
plumbscout guide --list
plumbscout guide schema
```

## First run and the demo

The Guide opens once, the first time you start the app; after that, `?`, F1 or the Guide button
opens it. **Run demo comparison** (Schema page, File menu, or the empty Price diff page) scans
two bundled sample price lists, this week's and next week's, and shows the diff: price rises and
drops, a removed and a new product, and the alert rules they trip. Demo data lives in its own
workspace (`plumbscout-demo` in the temp folder) with a banner saying so; **Leave demo**, opening
your own HTML file or loading a config brings your own history folder back. The status bar shows
"AI: not needed" unless PlumbCenter has an active AI provider: PlumbScout works without AI.

## The four screens

| Screen | What you do there |
|---|---|
| 1. Schema | Load a saved page (Open HTML file) or the demo (Load demo, or Run demo comparison to see a real price diff with alerts), Inspect table, map columns to fields (Add field), pick a Column Layout, check with Run extraction preview, Save config JSON |
| 2. Scanner | Set the source path or URL, the allowlist and pacing; Dry-run preview; Scan & save snapshot; Auto-scan every N minutes |
| 3. Price diff | Counts, the colour-coded change table, alert rules (Max rise, Max drop, Max removed), exports |
| 4. History | Every snapshot; Compare selected; Export JSON or CSV; Copy old history here |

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
Dark / Light Theme switches the theme. Help > Check for updates at startup turns the update check
on or off (see [Privacy](PRIVACY.md)).

With no config loaded, snapshots and the cache live in your user data folder (on Windows
`%APPDATA%\Plumbnote\PlumbScout`).
