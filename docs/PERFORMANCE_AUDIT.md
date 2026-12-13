# PlumbScout startup performance audit

Measured on 2026-12-13 on one Windows 11 Pro machine (build 26300): Intel i7-13700H (20 logical
CPUs), Python 3.11.8, PySide6 6.12.0, 306 installed font families. The real Windows platform
plugin was used, not offscreen. *Before* is the parity branch at 0949063, the UI as it ships
in 1.2 plus the `?` guide. *After* is `design/plumbnote-design-system` with `plumbnote-common`
0.2.0. Raw runs: [`design/startup-2026-12-13.json`](design/startup-2026-12-13.json).

## How it was measured

`scripts/measure_startup.py` starts a fresh `python` process per launch. The process imports
`plumbscout.gui` from the given checkout, runs `main(["--smoke-test"])` and records when the main
window has painted its first frame (`show()` and then `processEvents()`). Settings go to a
temporary INI per build and a temporary `PLUMBNOTE_HOME`, and the update check is off. Nothing
touches the user's real settings or history.

```sh
python scripts/measure_startup.py <before checkout> 8 <after checkout> --raw runs.json
```

Launches come in blocks: 8 of one build in a row, then 8 of the other, twice over. That gives
14 warm launches per build. The first launch of each block is reported apart (see the caveat).

## Results

| | Before | After | Change |
|---|---:|---:|---:|
| **First painted frame, warm median** | 2658 ms | 1752 ms | **−0.91 s (−34%)** |
| warm minimum | 2520 ms | 1656 ms | |
| of which: interpreter | 260 ms | 273 ms | |
| of which: imports | 727 ms | 818 ms | +91 ms (`plumbnote_common`) |
| of which: application and window | 1372 ms | 354 ms | **−1.02 s** |

A second, separate check timed the same steps from inside the process, in three blocks of six
launches per build. Warm medians were 2408 ms before and 1400 ms after, the same picture.

**Caveat: the first launch after switching builds.** The first launch of each block, right
after the other build ran, went the other way: before 1893 and 1943 ms, after 2458 and 2500 ms.
PlumbCenter's audit saw the same effect between its two builds, and its cause was not found
there either. Both rounds agree. A user does not switch between two builds; the warm launches
are what someone who reopens the app gets.

## Where the time went (before)

Timed per step inside the process:

| Cost | Before | After | Cause |
|---|---:|---:|---|
| First text measurement | 0.5–0.9 s | 0.25–0.37 s | Qt resolves the system UI font (Segoe UI) against every installed font the first time a widget measures text. It landed in the Schema page's constructor. After, the bundled Inter is registered before any widget exists and the stylesheet names only that family. The first measurement (now the sidebar's brand mark) is much cheaper. |
| Theme applied twice | 110–145 ms | 3 ms | `create_application` styled the app, then the settings watcher applied the same theme again after every widget existed, so every widget was polished twice. `apply_theme` now does nothing when the theme is already applied. |
| Bundled fonts | 0 | ~190 ms | `load_fonts()` registers four TTF files. It costs less than the font lookup it removes. |
| Icons | 0 | ~25 ms | Twelve Lucide SVGs rendered at startup; QtSvg is imported on the first one. |
| `plumbnote_common` import | 0 | ~90 ms | Tokens, stylesheet and the Qt helpers. |

## What changed for speed

1. **Bundled fonts, one family.** The shared stylesheet names `"Inter"` only.
   `tests/test_design.py` fails if any `font-family` in PlumbScout's stylesheet lists more
   than one family, because a fallback list brings the full font scan back (~0.8 s).
2. **Theme once.** The palette and stylesheet are applied before the window is built. A
   repeat of the same theme is a no-op.

## Not measured

- **The packaged exe.** `build.ps1` was updated (`--collect-data plumbnote_common`, QtSvg)
  and the CI `windows-exe` job builds and smoke-tests it, but its start time was not timed
  for this audit.
- **Other machines.** One Windows laptop only. The font lookup cost grows with the number of
  installed fonts, so a machine with fewer fonts gains less.
