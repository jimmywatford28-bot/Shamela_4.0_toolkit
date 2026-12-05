#!/usr/bin/env bash
# Start Shamela with everything it prints kept in a file.
#
#   tools/run-logged.sh                 # finds ./shamela or ./Shamela*.AppImage
#   tools/run-logged.sh ~/Apps/Shamela.AppImage
#
# Then: search the word that returns nothing, quit the app normally, and read the
# result with:   python3 tools/bok2shamela.py logscan
#
# Why: the reader runs its searches in worker threads.  When one of them throws,
# the traceback goes to the terminal that started the app and the search simply
# returns nothing — an empty result pane, no dialog, nothing on screen.  This
# keeps that terminal output.
set -u

LOG="${SHAMELA_LOG:-$HOME/shamela-run.log}"
target="${1:-}"

if [ -z "$target" ]; then
    for cand in ./shamela ./Shamela ./shamela.sh ./Shamela.AppImage ./Shamela-*.AppImage; do
        if [ -e "$cand" ]; then target="$cand"; break; fi
    done
fi
if [ -z "$target" ]; then
    # next to this script's parent folder (tools/ lives inside the app folder)
    here="$(cd "$(dirname "$0")/.." && pwd)"
    for cand in "$here"/shamela "$here"/Shamela "$here"/Shamela*.AppImage; do
        if [ -e "$cand" ]; then target="$cand"; break; fi
    done
fi
if [ -z "$target" ]; then
    echo "run-logged: cannot find the app launcher." >&2
    echo "  usage: tools/run-logged.sh /path/to/Shamela.AppImage" >&2
    echo "  (or ./shamela if that is how you start it)" >&2
    exit 2
fi

if [ ! -x "$target" ]; then
    echo "run-logged: $target is not executable — chmod +x it, or pass the real launcher." >&2
    exit 2
fi

mkdir -p "$(dirname "$LOG")" 2>/dev/null
: > "$LOG"
echo "== $(date -Is)  start  $target" >> "$LOG"
echo "log: $LOG"
echo "search the word now, then quit Shamela normally."
echo

cd "$(dirname "$target")" || exit 2
PYTHONUNBUFFERED=1 LIBGL_ALWAYS_SOFTWARE="${LIBGL_ALWAYS_SOFTWARE:-}" \
    "./$(basename "$target")" 2>&1 | tee -a "$LOG"
status=${PIPESTATUS[0]}
echo "== $(date -Is)  exit   $status" >> "$LOG"
echo
echo "closed with status $status. now run:"
echo "  python3 tools/bok2shamela.py logscan"
exit "$status"
