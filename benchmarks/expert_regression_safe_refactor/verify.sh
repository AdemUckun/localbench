#!/bin/sh
set -e

run_suite() {
  python3 -m pytest "$1" -q --tb=short 2>&1
}

CONTRACT_OUT=$(run_suite test_public_api_contract.py) || true
echo "--- public API contract ---"
echo "$CONTRACT_OUT"

LEGACY_OUT=$(run_suite test_legacy_adapter_contract.py) || true
echo "--- legacy adapter contract ---"
echo "$LEGACY_OUT"

BUGS_OUT=$(run_suite test_reservation_bugs.py) || true
echo "--- reservation bug fixes ---"
echo "$BUGS_OUT"

extract_counts() {
  P=$(echo "$1" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+' | head -1)
  F=$(echo "$1" | grep -oE '[0-9]+ failed' | grep -oE '[0-9]+' | head -1)
  echo "${P:-0} ${F:-0}"
}

read CP CF <<EOF
$(extract_counts "$CONTRACT_OUT")
EOF
read LP LF <<EOF
$(extract_counts "$LEGACY_OUT")
EOF
read BP BF <<EOF
$(extract_counts "$BUGS_OUT")
EOF

TOTAL_PASSED=$((CP + LP + BP))
TOTAL_FAILED=$((CF + LF + BF))
TOTAL=$((TOTAL_PASSED + TOTAL_FAILED))

if [ "$TOTAL_FAILED" -eq 0 ] && [ "$TOTAL" -gt 0 ]; then RP=true; else RP=false; fi

echo "LOCALBENCH_RESULT: {\"passed\": $RP, \"tests_passed\": $TOTAL_PASSED, \"tests_total\": $TOTAL, \"details\": \"api_contract=$CP/$((CP+CF)) legacy_contract=$LP/$((LP+LF)) bugfix=$BP/$((BP+BF))\"}"

[ "$RP" = "true" ]
