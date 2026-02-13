#!/bin/bash
# Run Phase 3 tests for token/trace propagation and end-to-end flow

set -e

echo "🧪 Running Phase 3 Tests"
echo "========================="
echo ""

# Set PYTHONPATH to include all service source directories
export PYTHONPATH="contextcore/src:contextrouter/src:contextbrain/src:contextworker/src:$PYTHONPATH"

# Change to contextcore directory (has pytest config)
cd "$(dirname "$0")/../contextcore" || exit 1

echo "📦 Installing dependencies..."
uv sync --group dev > /dev/null 2>&1 || true

echo ""
echo "🔍 Running token/trace propagation tests..."
echo ""

# Run token/trace propagation tests
uv run pytest ../tests/phase3_test_token_trace_propagation.py -v --tb=short || {
    echo "❌ Token/trace propagation tests failed"
    exit 1
}

echo ""
echo "🔍 Running end-to-end flow tests..."
echo ""

# Run end-to-end tests
uv run pytest ../tests/phase3_test_end_to_end.py -v --tb=short || {
    echo "❌ End-to-end tests failed"
    exit 1
}

echo ""
echo "✅ All Phase 3 tests passed!"
echo ""
