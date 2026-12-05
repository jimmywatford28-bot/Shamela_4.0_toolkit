#!/usr/bin/env bash
# shamela editor — start the local server and open the interface (linux / macOS)
#   ./run.sh                              (auto-detect the library)
#   ./run.sh --app-home ~/shamela         (the folder holding database/master.db)
#   ./run.sh --port 9000 --host 0.0.0.0   (reachable from a phone on the same wifi)
#
# 4.8: which python runs the editor now matters for .bok files — the wheel access_parser
# has to live in that interpreter. So the python is chosen in this order:
#   1. $SHAMELA_PYTHON                      (an explicit choice always wins)
#   2. ./.venv/bin/python                   (a venv beside this file)
#   3. <app-home>/.venv/bin/python          (a venv beside database/ — the usual place)
#   4. python3                              (whatever the system has)
# The editor prints which python it used at startup, and --diagnose checks that the .bok
# toolchain (access_parser + bok2shamela.py) is reachable from it.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- read --app-home out of the arguments (--app-home X and --app-home=X) ---------
APP_HOME=""
args=("$@")
i=0
while [ "$i" -lt "${#args[@]}" ]; do
    case "${args[$i]}" in
        --app-home=*) APP_HOME="${args[$i]#--app-home=}" ;;
        --app-home)   i=$((i + 1))
                      [ "$i" -lt "${#args[@]}" ] && APP_HOME="${args[$i]}" ;;
    esac
    i=$((i + 1))
done
case "$APP_HOME" in "~/"*) APP_HOME="$HOME/${APP_HOME#\~/}" ;; esac

# --- choose the python ------------------------------------------------------------
pick_python() {
    local candidate
    for candidate in "${SHAMELA_PYTHON:-}" \
                     "$HERE/.venv/bin/python" \
                     "${APP_HOME:+$APP_HOME/.venv/bin/python}"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            printf '%s' "$candidate"
            return 0
        fi
    done
    if command -v python3 >/dev/null 2>&1; then
        command -v python3
        return 0
    fi
    return 1
}

PY="$(pick_python)" || {
    echo "error: python3 was not found — install python 3.8+ (or set SHAMELA_PYTHON)" >&2
    if [ "$(uname -s)" = "Darwin" ]; then
        echo "       on macOS:  xcode-select --install   (or: brew install python)" >&2
    fi
    exit 1
}

exec "$PY" "$HERE/tools/shamela_editor.py" "$@"
