#!/usr/bin/env bash
# Run Safety against requirements.txt in an isolated venv.
# Safety 3.8.x pulls httpx2; the project env may also install httpx (e.g. via
# litellm / MCP tests). Mixing them in one interpreter crashes Safety's auth
# client with: Invalid timeout ... got <class 'httpx.Timeout'>.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REQUIREMENTS="${ROOT}/requirements.txt"
REPORT_DIR="${ROOT}/.test_installation_config"
REPORT="${REPORT_DIR}/safety-report.json"
# Keep in sync with requirements-test.txt
SAFETY_VERSION="3.8.1"

PYTHON="${PYTHON:-}"
if [[ -z "${PYTHON}" ]]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
  elif command -v python >/dev/null 2>&1; then
    PYTHON=python
  else
    echo "error: python3 or python is required" >&2
    exit 127
  fi
fi

TMP_BASE="${RUNNER_TEMP:-${TMPDIR:-/tmp}}"
VENV_DIR="$(mktemp -d "${TMP_BASE}/safety-venv.XXXXXX")"
cleanup() {
  rm -rf "${VENV_DIR}"
}
trap cleanup EXIT

echo "🔍 Safety ${SAFETY_VERSION}: requirements.txt (isolated venv)"
"${PYTHON}" -m venv "${VENV_DIR}"
# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"
python -m pip install --quiet --upgrade pip
python -m pip install --quiet "safety==${SAFETY_VERSION}"

mkdir -p "${REPORT_DIR}"
EC=0
python -m safety check --file "${REQUIREMENTS}" --save-json "${REPORT}" >/dev/null || EC=$?
deactivate

if [[ -f "${REPORT}" ]]; then
  # Sanitize with the project interpreter (script has no Safety dependency).
  "${PYTHON}" "${ROOT}/scripts/ci/sanitize_safety_report.py" "${REPORT}" "${ROOT}"
fi

exit "${EC}"
