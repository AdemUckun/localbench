#!/bin/sh
# Deterministic, automatic verification. Never trust the model's own claim
# of success — this always runs the real test suite from scratch.
set -e

OUT=$(python3 -m pytest test_paginate.py -q --tb=short 2>&1) || true
echo "$OUT"

PASSED=$(echo "$OUT" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+' | head -1)
FAILED=$(echo "$OUT" | grep -oE '[0-9]+ failed' | grep -oE '[0-9]+' | head -1)
PASSED=${PASSED:-0}
FAILED=${FAILED:-0}
TOTAL=$((PASSED + FAILED))

if [ "$FAILED" -eq 0 ] && [ "$TOTAL" -gt 0 ]; then
  RESULT_PASSED=true
else
  RESULT_PASSED=false
fi

echo "LOCALBENCH_RESULT: {\"passed\": $RESULT_PASSED, \"tests_passed\": $PASSED, \"tests_total\": $TOTAL, \"details\": \"pytest run\"}"

[ "$RESULT_PASSED" = "true" ]
