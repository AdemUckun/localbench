#!/bin/sh
set -e
OUT=$(python3 -m pytest test_pricing.py -q --tb=short 2>&1) || true
echo "$OUT"
PASSED=$(echo "$OUT" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+' | head -1)
FAILED=$(echo "$OUT" | grep -oE '[0-9]+ failed' | grep -oE '[0-9]+' | head -1)
PASSED=${PASSED:-0}
FAILED=${FAILED:-0}
TOTAL=$((PASSED + FAILED))
if [ "$FAILED" -eq 0 ] && [ "$TOTAL" -gt 0 ]; then RP=true; else RP=false; fi
echo "LOCALBENCH_RESULT: {\"passed\": $RP, \"tests_passed\": $PASSED, \"tests_total\": $TOTAL, \"details\": \"characterization test run\"}"
[ "$RP" = "true" ]
