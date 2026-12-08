# PlumbScout Release Checklist

Use this checklist before tagging and publishing a PlumbScout release (`vX.Y.Z`).

## 1. Automated Verification
- [ ] Run the full offscreen test suite locally:
  ```sh
  QT_QPA_PLATFORM=offscreen pytest tests/ -v
  ```
- [ ] Confirm every GitHub Actions CI job passes (Linux/Windows/macOS, Python 3.10–3.13, installer jobs).
- [ ] Confirm `plumbscout demo` exits 0, lists the price alerts, and rejects the "site down" page.

## 2. Installers
- [ ] `PLUMBSCOUT_INSTALL_DRY_RUN=1 sh install.sh` and `.\install.ps1 -DryRun` print a sane plan.
- [ ] The CI `installers` jobs install from the checkout and run `plumbscout --version`.

## 3. Standalone Windows Packaging
- [ ] Verify `assets/plumbscout.ico` exists and contains multi-resolution square icon frames.
- [ ] Build the bundle and run the offscreen executable smoke test:
  ```powershell
  .\build.ps1 -Clean -OneFile -SmokeTest
  ```

## 4. Privacy, Security & Hygiene Audit
- [ ] No local filesystem paths (`C:\Users\`, `/Users/`, `/home/`), personal emails, or secrets in tracked docs, code, configs or screenshots (`tests/test_packaging.py`).
- [ ] No `.cache/`, `.history/`, `dist/`, `build/`, or `*.spec` artifacts staged in git.
- [ ] CSV exports sanitize formula-leading cells and HTML reports escape scraped content.
- [ ] Webhook URLs are restricted to `https://` (plus localhost), refuse private addresses and do not follow redirects.
- [ ] `pytest tests/test_mvp_hardening.py` passes: a failed scan is never recorded as removals.

## 5. Release Metadata & Publication
- [ ] Version matches in `pyproject.toml` and `plumbscout/__init__.py`.
- [ ] `CHANGELOG.md` has a dated `[X.Y.Z]` section and compare links.
- [ ] Regenerate screenshots if the UI changed: `python scripts/capture_screenshots.py`.
- [ ] Tag `vX.Y.Z` on `main` and push the tag. `release.yml` builds `PlumbScout.exe`, the wheel and the sdist, and publishes the GitHub Release.
