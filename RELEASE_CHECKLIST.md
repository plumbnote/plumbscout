# PlumbScout v1.0.0 Release Checklist

Use this checklist before tagging and publishing a PlumbScout release.

## 1. Automated Verification
- [ ] Run full offscreen test suite locally:
  ```sh
  QT_QPA_PLATFORM=offscreen pytest tests/ -v
  ```
- [ ] Confirm all GitHub Actions CI jobs pass on Python 3.10, 3.11, and 3.12 (`fail-fast: false`).
- [ ] Confirm `python demo/run.py` produces exact expected preview output.

## 2. Standalone Windows Packaging
- [ ] Verify `assets/plumbscout.ico` exists and contains multi-resolution square icon frames.
- [ ] Build standalone Windows bundle and run offscreen executable smoke test:
  ```powershell
  .\build.ps1 -Clean -SmokeTest
  ```
- [ ] Confirm `dist/PlumbScout/PlumbScout.exe` launches cleanly without import errors or console window.
- [ ] (Optional) Build single-file distribution with `.\build.ps1 -Clean -OneFile -SmokeTest`.

## 3. Privacy, Security & Hygiene Audit
- [ ] Verify no local filesystem paths (`C:\Users\`, `/Users/`, `/home/`), personal emails, or secrets appear in tracked docs, code, or configs (`tests/test_packaging.py`).
- [ ] Verify no `.cache/`, `.history/`, `dist/`, `build/`, or `*.spec` artifacts are staged in git.
- [ ] Verify CSV exports sanitize formula-leading cells (`=`, `+`, `-`, `@`) and use clean line endings.
- [ ] Verify `Retriever.clear_cache()` only deletes 64-hex SHA-256 `.json` cache entries.

## 4. Release Metadata & Publication
- [ ] Verify version is `1.0.0` in `pyproject.toml` and `plumbscout/__init__.py`.
- [ ] Verify `CHANGELOG.md` has dated `[1.0.0]` release notes and valid `stepan4002/plumbscout` release links.
- [ ] Verify MIT `LICENSE` is present at the repository root.
- [ ] Tag `v1.0.0` on `main` and upload the verified Windows executable artifact to the GitHub Release.
