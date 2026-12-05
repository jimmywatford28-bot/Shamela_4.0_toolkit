#!/bin/bash
# ============================================================================
#  shamela editor — macOS launcher.  DOUBLE-CLICK THIS FILE.
#
#  It is run.sh plus the two things macOS needs:
#    * it moves into its own folder first (a double-click starts you in $HOME, so the
#      relative paths of run.sh would otherwise not be found),
#    * it keeps the Terminal window open when the editor stops with an error, so the
#      message can actually be read instead of the window vanishing.
#
#  FIRST LAUNCH after downloading the zip: macOS may say "cannot be opened because it
#  is from an unidentified developer". Either right-click the file and choose Open (once
#  is enough), or run this in Terminal:
#      xattr -d com.apple.quarantine run.command
#      xattr -d com.apple.quarantine run.sh
#
#  Everything run.sh accepts works here too, e.g.:
#      ./run.command --app-home ~/shamela --diagnose
#  (In Terminal you can also just use ./run.sh — the two are the same program.)
# ============================================================================
cd "$(cd "$(dirname "$0")" && pwd)" || exit 1

[ -x ./run.sh ] || chmod +x ./run.sh 2>/dev/null

./run.sh "$@"
status=$?

if [ "$status" -ne 0 ]; then
    echo
    echo "shamela editor stopped with an error (exit $status)."
    echo "Send this one to see why:"
    echo "    ./run.command --diagnose --app-home /path/to/the/folder/with/database"
    echo
    printf 'press any key to close this window'
    read -r -n 1 -s
    echo
fi
exit "$status"
