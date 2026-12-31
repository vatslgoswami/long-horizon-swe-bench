#!/usr/bin/env bash
set -euo pipefail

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

redis-server --bind 127.0.0.1 --port 16379 --save '' --appendonly no --dir "$tmpdir" >"$tmpdir/redis.log" 2>&1 &
redis_pid=$!
for _ in {1..50}; do
    if ! kill -0 "$redis_pid" 2>/dev/null; then cat "$tmpdir/redis.log" >&2; exit 1; fi
    if grep -q 'Ready to accept connections' "$tmpdir/redis.log"; then break; fi
    sleep 0.1
done
grep -q 'Ready to accept connections' "$tmpdir/redis.log"
redis-cli -p 16379 ping | grep -q PONG

cd /app
python - <<'PY'
from operator import add
from redis import Redis
from rq import Queue

connection = Redis(port=16379)
job = Queue('smoke', connection=connection).enqueue(add, 19, 23, job_id='offline-smoke')
assert job.id == 'offline-smoke'
print('Legacy enqueue:', job.id)
PY

cd /tmp
/opt/rq-pristine/bin/rq worker --url redis://127.0.0.1:16379/0 --burst smoke
/opt/rq-pristine/bin/python - <<'PY'
from redis import Redis
from rq.job import Job

job = Job.fetch('offline-smoke', connection=Redis(port=16379))
assert job.result == 42, (job.get_status(), job.result)
print('Pristine worker result:', job.result)
PY
