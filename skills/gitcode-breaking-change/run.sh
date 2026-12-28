#!/usr/bin/env sh
# Thin launcher for scripts/bcr.py.
#
# Probe order: $PYTHON -> python -> py -3 -> python3 -> uv.
# A probe only counts if the interpreter actually starts and is not the
# Microsoft Store alias (which exits non-zero and prints "Microsoft Store").
# Set PYTHON to an absolute executable when several versions are installed.
set -u

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
script="$here/scripts/bcr.py"

probe() {
    out=$("$@" -c 'import sys; print(sys.executable)' 2>&1) || return 1
    case "$out" in
        *"Microsoft Store"*|*"Windows Store"*) return 1 ;;
    esac
    [ -n "$out" ]
}

if [ -n "${PYTHON:-}" ] && probe "${PYTHON}"; then
    exec "${PYTHON}" "$script" "$@"
fi
if command -v python >/dev/null 2>&1 && probe python; then
    exec python "$script" "$@"
fi
if command -v py >/dev/null 2>&1 && probe py -3; then
    exec py -3 "$script" "$@"
fi
if command -v python3 >/dev/null 2>&1 && probe python3; then
    exec python3 "$script" "$@"
fi
if command -v uv >/dev/null 2>&1 && probe uv run --no-project --python 3.12 python; then
    exec uv run --no-project --python 3.12 python "$script" "$@"
fi

cat >&2 <<'MSG'
[gitcode-breaking-change] No usable Python interpreter found.
  - Tried in order: $PYTHON, python, py -3, python3, uv
  - On Windows, 'python' may be a Microsoft Store alias; the probe skips it.
  - Install uv and retry: winget install astral-sh.uv
  - Or set explicitly: PYTHON=/path/to/python ./run.sh collect --url <url>
MSG
exit 127
