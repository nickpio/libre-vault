#!/bin/sh
set -eu
cd "$(dirname -- "$0")"
# setup.py itself only needs the standard library, but the interpreter must be
# Python 3.10+ so it matches the supported runtime.
if [ -z "${PYTHON:-}" ]; then
    version_check='import sys; raise SystemExit(sys.version_info < (3, 10))'
    for candidate in .venv/bin/python .venv/Scripts/python.exe \
            python3.13 python3.12 python3.11 python3.10 python3 python; do
        if [ -x "$candidate" ] || command -v "$candidate" >/dev/null 2>&1; then
            if "$candidate" -c "$version_check" 2>/dev/null; then
                PYTHON=$candidate
                break
            fi
        fi
    done
fi
if [ -z "${PYTHON:-}" ]; then
    echo 'setup.sh: Python 3.10 or newer is required. Install it and run this script again.' >&2
    echo 'setup.sh: set PYTHON=/path/to/python to choose a specific interpreter.' >&2
    exit 2
fi
exec "$PYTHON" scripts/setup.py "$@"
