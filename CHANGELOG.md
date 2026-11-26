# Changelog

All notable changes to PlumbScout are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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

[1.0.0]: https://github.com/stepan4002/plumbscout/releases/tag/v1.0.0
[0.1.0]: https://github.com/stepan4002/plumbscout/releases/tag/v0.1.0
