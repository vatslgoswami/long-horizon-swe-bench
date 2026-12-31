#!/usr/bin/env bash
set -euo pipefail

mode=${1:-all}
case "$mode" in all|legacy|feature|race) ;; *) echo 'Usage: rq-dev [all|legacy|feature|race]' >&2; exit 2 ;; esac
tmpdir=$(mktemp -d)
redis_pid=
cleanup() {
    if [ -n "$redis_pid" ]; then
        kill "$redis_pid" 2>/dev/null || true
        wait "$redis_pid" 2>/dev/null || true
    fi
    rm -rf "$tmpdir"
}
trap cleanup EXIT

redis-server --bind 127.0.0.1 --port 6379 --save '' --appendonly no --dir "$tmpdir" >"$tmpdir/redis.log" 2>&1 &
redis_pid=$!
for _ in {1..50}; do
    if ! kill -0 "$redis_pid" 2>/dev/null; then cat "$tmpdir/redis.log" >&2; exit 1; fi
    if grep -q 'Ready to accept connections' "$tmpdir/redis.log"; then break; fi
    sleep 0.1
done
grep -q 'Ready to accept connections' "$tmpdir/redis.log"
cd /app
if [ "$mode" = all ] || [ "$mode" = legacy ]; then
    python -m pytest -q \
        tests/test_queue.py::TestQueue::test_enqueue_many_internal_pipeline \
        tests/test_queue.py::TestQueue::test_enqueue_many_with_passed_pipeline \
        tests/test_group.py::TestGroup::test_group_jobs
    PYTHONPATH=/app python /app/examples/unique_bulk.py legacy
fi
if [ "$mode" = all ] || [ "$mode" = feature ]; then PYTHONPATH=/app python /app/examples/unique_bulk.py feature; fi
if [ "$mode" = all ] || [ "$mode" = race ]; then PYTHONPATH=/app python /app/examples/unique_bulk.py race; fi
