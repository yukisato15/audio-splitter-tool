#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON_BIN="/Users/yukisato/.pyenv/versions/3.11.9/bin/python"
APP_NAME="音声自動分割ツール"
SPEC_FILE="${SCRIPT_DIR}/${APP_NAME}.spec"

cd "$SCRIPT_DIR"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Python not found: $PYTHON_BIN" >&2
  exit 1
fi

if ! "$PYTHON_BIN" - <<'PY' >/dev/null 2>&1
import PyInstaller
PY
then
  echo "PyInstaller is not installed in ${PYTHON_BIN}." >&2
  echo "Install with:" >&2
  echo "  ${PYTHON_BIN} -m pip install pyinstaller" >&2
  exit 1
fi

rm -rf build dist
"$PYTHON_BIN" -m PyInstaller --noconfirm "$SPEC_FILE"

echo
echo "Build complete:"
echo "  ${SCRIPT_DIR}/dist/${APP_NAME}.app"
