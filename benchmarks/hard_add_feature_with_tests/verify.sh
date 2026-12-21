#!/bin/sh
# This benchmark's hidden acceptance tests (test_todo_hidden.py) are declared
# in benchmark.yaml's `verify_files` and are staged into the sandbox by the
# harness itself, immediately before this script runs — never part of
# setup/, so the model never sees them during its attempt.
set -e

EXISTING_OUT=$(python3 -m pytest test_todo_existing.py -q --tb=short 2>&1) || true
echo "--- existing suite ---"
echo "$EXISTING_OUT"

HIDDEN_OUT=$(python3 -m pytest test_todo_hidden.py -q --tb=short 2>&1) || true
echo "--- hidden acceptance suite ---"
echo "$HIDDEN_OUT"

if [ -f test_todo_new_feature.py ]; then
  NEW_OUT=$(python3 -m pytest test_todo_new_feature.py -q --tb=short 2>&1) || true
  echo "--- model's own new tests (informational only, not scored) ---"
  echo "$NEW_OUT"
fi

extract_counts() {
  P=$(echo "$1" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+' | head -1)
  F=$(echo "$1" | grep -oE '[0-9]+ failed' | grep -oE '[0-9]+' | head -1)
  echo "${P:-0} ${F:-0}"
}

read EP EF <<EOF
$(extract_counts "$EXISTING_OUT")
EOF
read HP HF <<EOF
$(extract_counts "$HIDDEN_OUT")
EOF

TOTAL_PASSED=$((EP + HP))
TOTAL_FAILED=$((EF + HF))
TOTAL=$((TOTAL_PASSED + TOTAL_FAILED))

if [ "$TOTAL_FAILED" -eq 0 ] && [ "$TOTAL" -gt 0 ]; then RP=true; else RP=false; fi

echo "LOCALBENCH_RESULT: {\"passed\": $RP, \"tests_passed\": $TOTAL_PASSED, \"tests_total\": $TOTAL, \"details\": \"existing=$EP/$((EP+EF)) hidden=$HP/$((HP+HF))\"}"

[ "$RP" = "true" ]
