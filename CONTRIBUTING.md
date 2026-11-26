# Contributing to PlumbScout

Thank you for contributing to PlumbScout!

## Development Setup

PlumbScout targets **Python 3.10+** and uses **PySide6 (Qt 6)** for its native desktop application.

```sh
git clone https://github.com/stepan4002/plumbscout.git
cd plumbscout
pip install -e ".[dev]"
```

## Branching & Pull Requests

- Always create a feature branch from `main` (for example `feat/my-improvement` or `fix/issue-name`).
- Never push directly to `main`.
- Keep changes focused and include unit/GUI tests for every behavior change or bug fix.

## Running Tests

Run the full test suite in headless mode (matching CI):

```sh
QT_QPA_PLATFORM=offscreen pytest tests/ -v
```

On Windows PowerShell:

```powershell
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest tests/ -v
```

Verify the zero-dependency demo preview still matches expected output:

```sh
python demo/run.py
```

## Packaging Verification (Windows)

When touching GUI entrypoints, assets, or packaging:

```powershell
.\build.ps1 -Clean
```

## Code & Review Guidelines

- Keep the desktop app 100% native PySide6 Qt 6 (no embedded web server or webview).
- Never block the Qt GUI thread on network I/O; use background worker threads and signals.
- Keep CSV/HTML/Markdown exports safe against formula injection and HTML/XSS injection.
- Never commit `.cache/`, `.history/`, `dist/`, `build/`, `*.spec`, secrets, or personal filesystem paths.
