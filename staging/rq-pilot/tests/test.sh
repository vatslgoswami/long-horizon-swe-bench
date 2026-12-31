#!/bin/bash
set -u
if [ "${RQ_VERIFIER_CLEAN:-}" != 1 ]; then
    exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/bin LANG=C.UTF-8 RQ_VERIFIER_CLEAN=1 /bin/bash /tests/test.sh
fi
mkdir -p /logs/verifier
chmod 700 /logs/verifier /tests
echo 0 > /logs/verifier/reward.txt
pkill -KILL -u agent 2>/dev/null || true
id rq-check >/dev/null 2>&1 || useradd --no-create-home --shell /usr/sbin/nologin rq-check
id rq-observer >/dev/null 2>&1 || useradd --no-create-home --shell /usr/sbin/nologin rq-observer
id rq-redis >/dev/null 2>&1 || useradd --no-create-home --shell /usr/sbin/nologin rq-redis
if /opt/rq-pristine/bin/python -I -m pytest -v /tests/test_contract.py > /logs/verifier/test-output.txt 2>&1; then
    pkill -KILL -u rq-check 2>/dev/null || true
    pkill -KILL -u rq-observer 2>/dev/null || true
    echo 1 > /logs/verifier/reward.txt
fi
pkill -KILL -u rq-check 2>/dev/null || true
pkill -KILL -u rq-observer 2>/dev/null || true
cat /logs/verifier/test-output.txt
exit 0
