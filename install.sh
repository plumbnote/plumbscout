#!/bin/sh
# PlumbScout one-line installer for macOS and Linux.
#
#   curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbscout/main/install.sh | sh
#
# Installs PlumbScout with pipx when available, then uv, then a private venv.
# It never uses sudo, never edits your shell startup files, and never executes
# a downloaded binary. Overrides: PLUMBSCOUT_REF (tag or branch; default v1.2.0, e.g. main),
# PLUMBSCOUT_PYTHON, PLUMBSCOUT_INSTALL_DIR, PLUMBSCOUT_BIN_DIR,
# PLUMBSCOUT_SOURCE, PLUMBSCOUT_ARCHIVE_URL, PLUMBSCOUT_METHOD
# (auto|pipx|uv|venv). PLUMBSCOUT_INSTALL_DRY_RUN=1 prints the plan only.
set -eu

REPO="${PLUMBSCOUT_REPO:-plumbnote/plumbscout}"
REF="${PLUMBSCOUT_REF:-v1.2.0}"
ASSET_URL="${PLUMBSCOUT_ARCHIVE_URL:-https://github.com/${REPO}/archive/${REF}.tar.gz}"
SOURCE="${PLUMBSCOUT_SOURCE:-}"
DRY_RUN="${PLUMBSCOUT_INSTALL_DRY_RUN:-0}"
METHOD="${PLUMBSCOUT_METHOD:-auto}"
case "$METHOD" in
    auto|pipx|uv|venv) ;;
    *) echo 'plumbscout install: PLUMBSCOUT_METHOD must be auto, pipx, uv or venv' >&2; exit 1 ;;
esac

say() {
    printf '%s\n' "$*"
}

die() {
    printf 'plumbscout install: %s\n' "$*" >&2
    exit 1
}

run() {
    if [ "$DRY_RUN" = "1" ]; then
        say "dry-run: $*"
        return 0
    fi
    "$@"
}

if [ -n "$SOURCE" ]; then
    SPEC="$SOURCE"
    say "Source: $SPEC"
else
    SPEC="plumbscout @ $ASSET_URL"
    say "Source: $ASSET_URL"
fi

if [ "$METHOD" = "pipx" ] && ! command -v pipx >/dev/null 2>&1; then
    die "PLUMBSCOUT_METHOD=pipx but pipx is not installed"
fi
if [ "$METHOD" = "uv" ] && ! command -v uv >/dev/null 2>&1; then
    die "PLUMBSCOUT_METHOD=uv but uv is not installed"
fi

if { [ "$METHOD" = "auto" ] || [ "$METHOD" = "pipx" ]; } && command -v pipx >/dev/null 2>&1; then
    say "Installing PlumbScout with pipx..."
    run pipx install --force "$SPEC"
    say "Done. First run: plumbscout demo   (then plumbscout --help, or plumbscout gui)"
    exit 0
fi

if { [ "$METHOD" = "auto" ] || [ "$METHOD" = "uv" ]; } && command -v uv >/dev/null 2>&1; then
    say "Installing PlumbScout with uv tool..."
    run uv tool install --force "$SPEC"
    say "Done. First run: plumbscout demo   (then plumbscout --help, or plumbscout gui)"
    exit 0
fi

PYTHON="${PLUMBSCOUT_PYTHON:-}"
if [ -z "$PYTHON" ]; then
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1; then
            PYTHON="$candidate"
            break
        fi
    done
fi
[ -n "$PYTHON" ] || die "Python 3.11 or newer is required (https://www.python.org/downloads/)"
"$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
    || die "Python 3.11 or newer is required; found $($PYTHON --version 2>&1)"

BASE="${PLUMBSCOUT_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/plumbscout}"
VENV="$BASE/venv"
BIN_DIR="${PLUMBSCOUT_BIN_DIR:-$HOME/.local/bin}"

say "Installing PlumbScout into $VENV ..."
run "$PYTHON" -m venv "$VENV"
run "$VENV/bin/python" -m pip install --disable-pip-version-check --upgrade "$SPEC"

if [ "$DRY_RUN" = "1" ]; then
    say "dry-run: write $BIN_DIR/plumbscout and $BIN_DIR/plumbscout-gui"
else
    mkdir -p "$BIN_DIR"
    cat > "$BIN_DIR/plumbscout" <<EOF
#!/bin/sh
exec "$VENV/bin/python" -m plumbscout "\$@"
EOF
    cat > "$BIN_DIR/plumbscout-gui" <<EOF
#!/bin/sh
exec "$VENV/bin/python" -m plumbscout gui "\$@"
EOF
    chmod 755 "$BIN_DIR/plumbscout" "$BIN_DIR/plumbscout-gui"
fi

case ":${PATH:-}:" in
    *":$BIN_DIR:"*) ;;
    *) say "Add $BIN_DIR to PATH, then run: plumbscout gui" ;;
esac
say "Done. First run: plumbscout demo   (then plumbscout --help, or plumbscout gui)"
