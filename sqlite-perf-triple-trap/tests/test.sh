#!/bin/bash
set -e

mkdir -p /logs/verifier

echo "=== sqlite-perf-triple-trap verifier ==="
echo "DB size: $(du -sh /app/data/store.db 2>/dev/null || echo 'not found')"
echo ""

echo "--- /app contents ---"
ls /app/ || echo "/app not found"
echo "--- /tests contents ---"
ls /tests/ || echo "/tests not found"
echo ""

python3 -m pytest /tests/test_outputs.py -v --tb=short
