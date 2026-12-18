#!/usr/bin/env bash
# Reproduce the read-only baseline in disposable archives; never use real credentials.
# Usage: PYTHON=/path/to/python bash audit/65ff5163/reproduce.sh <commit-ish>
# Exit 0 means every check passed; exit 1 means at least one check failed.
set -u

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
SNAPSHOT=${1:-origin/main}
PYTHON=${PYTHON:-python3}
COMMIT=$(git -C "$ROOT" rev-parse "${SNAPSHOT}^{commit}") || exit 2
TMP=$(mktemp -d /tmp/zencoryx2-audit-65ff5163.XXXXXX) || exit 2
trap 'rm -rf -- "$TMP"' EXIT
mkdir -p "$TMP/ci" "$TMP/fresh" "$TMP/mission" "$TMP/multisport" || exit 2
for copy in ci fresh mission multisport; do
  git -C "$ROOT" archive "$COMMIT" | tar -x -C "$TMP/$copy" || exit 2
done

FAILURES=0
printf 'snapshot=%s\nstarted_at=%s\n' "$COMMIT" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
"$PYTHON" --version
run_check() {
  name=$1
  directory=$2
  shift 2
  printf '\n=== %s ===\n' "$name"
  (cd "$directory" && "$@") >"$TMP/$name.log" 2>&1
  code=$?
  printf '%s exit=%s\n' "$name" "$code"
  tail -18 "$TMP/$name.log"
  if [ "$code" -ne 0 ]; then FAILURES=$((FAILURES + 1)); fi
}

# Same order as the main Tests workflow, followed by its local site checks.
run_check unittest-main "$TMP/ci" "$PYTHON" -m unittest discover -s tests -v
run_check pytest-main "$TMP/ci" "$PYTHON" -m pytest tests -q
run_check check-site "$TMP/ci" "$PYTHON" tools/check_site.py
run_check validate-site "$TMP/ci" "$PYTHON" scripts/validate_site.py
run_check directory-check "$TMP/ci" "$PYTHON" tools/build_directory.py --check
run_check verify-sources "$TMP/ci" "$PYTHON" scripts/verify_sources.py --strict
# Independent pytest run proves whether earlier tests' writes affect the result.
run_check pytest-fresh "$TMP/fresh" "$PYTHON" -m pytest tests -q
run_check pytest-mission "$TMP/mission" "$PYTHON" -m pytest mission/tests -q
run_check pytest-multisport "$TMP/multisport" "$PYTHON" -m pytest multisport/tests -q

printf '\nfinished_at=%s\nfailed_checks=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$FAILURES"
if [ "${KEEP_TMP:-0}" = 1 ]; then
  trap - EXIT
  printf 'logs=%s\n' "$TMP"
fi
[ "$FAILURES" -eq 0 ]
