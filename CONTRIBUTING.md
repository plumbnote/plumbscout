# Contributing to PlumbScout

Thanks for helping. Bug reports, template ideas, docs fixes and code are all welcome.

## Development setup

PlumbScout targets **Python 3.10+** and uses **PySide6 (Qt 6)** for its native desktop app.

```sh
git clone https://github.com/stepan4002/plumbscout.git
cd plumbscout
pip install -e ".[dev]"
```

## Project layout

| Path | What lives there |
|---|---|
| `plumbscout/extraction.py` | HTML table parsing and typed, validated extraction |
| `plumbscout/retrieval.py` | Allowlisted, paced, cached HTTP fetching |
| `plumbscout/snapshot.py` / `diff_service.py` | Snapshot history, detailed diffs, exports |
| `plumbscout/alerts.py` | Alert threshold rules |
| `plumbscout/scheduler.py` | `watch` loop, reports, webhooks (Qt-free) |
| `plumbscout/templates.py` | Built-in catalogue templates |
| `plumbscout/cli.py` | `plumbscout` command line |
| `plumbscout/ui/` | Desktop app panels (Schema Mapper, Scanner, Diff, History) |
| `tests/` | pytest suite, including offscreen GUI tests |

## Running tests

Run the full suite headless, the same way CI does:

```sh
QT_QPA_PLATFORM=offscreen pytest tests/ -v
```

On Windows PowerShell:

```powershell
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest tests/ -v
```

## Branches and pull requests

- Branch from `main` (for example `feat/table-selector` or `fix/header-rows`) and open a PR. Never push directly to `main`.
- Keep changes focused. Every behavior change or bug fix needs a test.
- Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:` and so on).
- Update `README.md` and the `Unreleased` section of `CHANGELOG.md` when flags, config keys or behavior change.
- If you touched the UI, regenerate the screenshots with `python scripts/capture_screenshots.py`.

## Adding a catalogue template

Add a `SelectorTemplate` to `BUILT_IN_TEMPLATES` in `plumbscout/templates.py` with small,
synthetic `sample_html`. `tests/test_milestone_c.py::test_builtin_templates_extract_cleanly`
checks that it extracts.

## Code guidelines

- Keep the desktop app 100% native PySide6 (no embedded web server or webview).
- Never block the Qt GUI thread on network I/O. Use the background worker and signals.
- Keep the CLI and `scheduler.py` free of Qt imports so headless servers stay light.
- Keep CSV, HTML and Markdown exports safe against formula injection and XSS.
- Never commit `.cache/`, `.history/`, `dist/`, `build/`, `*.spec`, secrets, real supplier data,
  or personal filesystem paths. `tests/test_packaging.py` checks the docs.

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).
