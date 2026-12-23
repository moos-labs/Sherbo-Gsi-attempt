#!/usr/bin/env bash
# Is this control accepted? The workflow's own gate, answered from tools/controls.sh so the
# workflow carries no second copy of the list.
# usage: control-accepted.sh <control>   (exit 0 = accepted, 1 = not)
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/controls.sh"
control_accepted "${1:-}"
