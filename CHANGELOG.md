# Changelog

All notable changes to PlumbScout will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-11-26

### Added

- **Native PySide6 Qt 6 Desktop Application** - Full GUI application with 4 views
  - Schema Mapper - Map HTML table fields to declared types with column indexes and composite unique keys
  - Allowlist/Cache Scanner - Scan source URLs and manage allowlist
  - Price Diff Table - Visual comparison table showing added, changed, and removed prices
  - Snapshot History - UUID-based snapshots with atomic writes and latest snapshot lookup
  - CSV/JSON Export - Export snapshot history to multiple formats
- **CLI GUI Launcher** - `plumbscout-gui` command for launching the desktop app
- **Build Script** - `build.ps1` Windows PowerShell PyInstaller build script with -Clean and -OneFile switches
- **MIT License** - Open source license for the native desktop application

### Changed

- Refactored from pure CLI to hybrid CLI + GUI application
- Updated `plumbscout/gui.py` as main entrypoint for native Qt 6 desktop app
- Added offscreen pytest support for CI testing on Linux

### Removed

- None

## [0.1.0] - 2026-11-26

### Added

- Configurable schema mapping for HTML table extraction
- Validation system for required fields, type validation, and unique keys
- Permitted retrieval with source allowlists, HTTP redirect validation, request pacing, and disk cache
- Snapshot history with UUID-based snapshots and atomic writes
- Export formats (JSON and CSV)
- CLI commands: `init`, `extract`, `compare`, `history`, `cache`, and `scan`
- Automated tests with pytest
- CI workflow with Python 3.8, 3.9, 3.10, 3.11 matrix
- MIT License for CLI components

### Changed

- None

### Removed

- None

[1.0.0]: https://github.com/stepan4002/plumbscout/releases/tag/v1.0.0
[0.1.0]: https://github.com/stepan4002/plumbscout/releases/tag/v0.1.0
