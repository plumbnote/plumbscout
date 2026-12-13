"""Measure PlumbScout's time to the first painted window. See docs/PERFORMANCE_AUDIT.md.

    python scripts/measure_startup.py <repo_root> <runs> [<repo_root> ...] [--raw out.json]

Each run is a fresh ``python`` process that imports ``plumbscout.gui`` from <repo_root>, runs
``main(["--smoke-test"])`` with the real platform plugin and records when ``show()`` has
painted its first frame. Settings go to a temporary INI per root and a temporary
PLUMBNOTE_HOME; the update check is off.

Runs come in blocks: <runs> launches of one root in a row, then the next root, and the whole
thing twice (A A A.. B B B.. A A A.. B B B..). The first launch of a block, right after the other
build ran, is reported on its own ("after switch"): on Windows it does not follow the pattern of
the rest (see docs/PERFORMANCE_AUDIT.md). The other launches give the warm median, which is what a
user who reopens the app gets. ``--raw`` also writes every run to a JSON file.
"""
from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CHILD = r'''
import json, os, sys, time
t_enter = time.time()
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QSettings
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, os.environ["PROBE_INI"])
t0 = time.time()
import plumbscout.gui as gui
from plumbscout.ui.main_window import PlumbScoutMainWindow
t_import = time.time()
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
orig_show = PlumbScoutMainWindow.show
marks = {}
def show(self):
    marks.setdefault("ctor_done", time.time())
    orig_show(self)
    if "painted" not in marks:
        QApplication.processEvents()
        marks["painted"] = time.time()
        print(json.dumps({"enter": t_enter, "import_done": t_import, **marks}), flush=True)
        QTimer.singleShot(0, QApplication.instance().quit)
PlumbScoutMainWindow.show = show
sys.exit(gui.main(["--smoke-test"]))
'''


def clear_pyc(root: Path) -> None:
    for d in (root / "plumbscout").rglob("__pycache__"):
        shutil.rmtree(d, ignore_errors=True)


def run_once(script: Path, root: Path, env: dict) -> dict:
    t_spawn = time.time()
    p = subprocess.run([sys.executable, str(script), str(root)], env=env, capture_output=True, text=True, timeout=120)
    line = [x for x in p.stdout.splitlines() if x.startswith("{")]
    if not line:
        raise SystemExit("child failed:\n" + p.stderr[-2000:])
    m = json.loads(line[-1])
    return {
        "interp_ms": (m["enter"] - t_spawn) * 1000,
        "import_ms": (m["import_done"] - m["enter"]) * 1000,
        "build_ms": (m["ctor_done"] - m["import_done"]) * 1000,
        "first_paint_ms": (m["painted"] - t_spawn) * 1000,
    }


def summarise(blocks: list) -> dict:
    warm = [r for block in blocks for r in block[1:]]
    keys = blocks[0][0].keys()
    return {
        "after_switch": [round(block[0]["first_paint_ms"]) for block in blocks],
        "warm_median": {k: round(statistics.median(r[k] for r in warm)) for k in keys},
        "warm_min": {k: round(min(r[k] for r in warm)) for k in keys},
        "warm_runs": len(warm),
    }


def main(argv: list) -> int:
    raw = None
    if "--raw" in argv:
        i = argv.index("--raw")
        raw, argv = Path(argv[i + 1]), argv[:i] + argv[i + 2:]
    roots, runs = [Path(argv[0])] + [Path(a) for a in argv[2:]], int(argv[1])
    tmp = Path(tempfile.mkdtemp(prefix="psprobe-"))
    env = dict(os.environ, PLUMBNOTE_HOME=str(tmp / "home"), PROBE_INI=str(tmp / "ini"),
               PLUMBSCOUT_NO_UPDATE_CHECK="1")
    env.pop("QT_QPA_PLATFORM", None)
    script = tmp / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    for root in roots:
        clear_pyc(root)
    rows = {root: [] for root in roots}
    for _ in range(2):
        for i, root in enumerate(roots):
            # Each build keeps its own settings, as two installs would: one must not restore the
            # other's saved window state.
            child_env = dict(env, PROBE_INI=str(tmp / f"ini{i}"))
            rows[root].append([run_once(script, root, child_env) for _ in range(runs)])
    shutil.rmtree(tmp, ignore_errors=True)
    if raw is not None:
        raw.write_text(json.dumps({str(root): r for root, r in rows.items()}, indent=1), encoding="utf-8")
    print(json.dumps({str(root): summarise(blocks) for root, blocks in rows.items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
