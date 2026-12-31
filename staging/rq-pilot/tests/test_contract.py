import json
import os
import pwd
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

import pytest
from redis import Redis
from redis.exceptions import ResponseError
from rq import Queue
from rq.job import Job

CLEAN_ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}


@pytest.fixture(scope='session')
def environment():
    root = Path(tempfile.mkdtemp(prefix='rq-stage-', dir='/tmp'))
    root.chmod(0o755)
    source = Path('/app/rq')
    target = root / 'rq'
    target.mkdir()
    for path in source.rglob('*'):
        if path.is_symlink():
            raise AssertionError('Symbolic links are not accepted in the package')
        relative = path.relative_to(source)
        if '__pycache__' in relative.parts:
            continue
        if path.is_dir():
            (target / relative).mkdir(exist_ok=True)
        elif path.is_file() and path.suffix != '.pyc':
            shutil.copyfile(path, target / relative)
    for path in root.rglob('*'):
        path.chmod(0o755 if path.is_dir() else 0o644)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    redis_dir = Path(tempfile.mkdtemp(prefix='rq-redis-', dir='/tmp'))
    redis_uid = pwd.getpwnam('rq-redis').pw_uid
    redis_gid = pwd.getpwnam('rq-redis').pw_gid
    os.chown(redis_dir, redis_uid, redis_gid)
    password = secrets.token_hex(32)
    config = redis_dir / 'redis.conf'
    config.write_text(f'''bind 127.0.0.1
port {port}
save ""
appendonly no
dir {redis_dir}
user default on nopass ~* &* -@all +@connection +@read +@write +info +time +exists +type +scan +del +unlink +expire +pexpire +ttl +pttl +persist +get +mget +set +setnx +incr +incrby +decr +hset +hget +hgetall +hmget +hmset +hdel +hexists +hkeys +hvals +hincrby +hincrbyfloat +hsetnx +lpush +rpush +lpop +rpop +lrange +llen +lrem +lpos +lmove +blmove +sadd +srem +sismember +smembers +scard +spop +zadd +zrem +zrange +zrevrange +zrangebyscore +zscore +zcard +zremrangebyscore +zcount +zrank +zpopmin +xadd +xrange +xrevrange +xlen +xtrim +xread +xdel +watch +unwatch +multi +exec +discard +eval +evalsha +script|load +script|exists +publish +subscribe +unsubscribe +psubscribe +punsubscribe -@dangerous +info +function|load +function|delete +function|list +function|stats +fcall +fcall_ro
user scorer on >{password} ~* &* +@all
''')
    os.chown(config, redis_uid, redis_gid)
    config.chmod(0o600)
    server = subprocess.Popen(['/usr/sbin/runuser', '-u', 'rq-redis', '--', '/usr/bin/redis-server', str(config)],
                              cwd='/tmp', env=CLEAN_ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    conn = Redis(port=port, username='scorer', password=password, socket_timeout=3)
    for _ in range(100):
        try:
            if conn.ping():
                break
        except Exception:
            time.sleep(.05)
    else:
        server.terminate()
        raise RuntimeError('Redis failed to start')
    yield root, port, conn
    server.terminate()
    server.wait(timeout=5)
    subprocess.run(['/usr/bin/pkill', '-KILL', '-u', 'rq-redis'], env=CLEAN_ENV, capture_output=True)
    shutil.rmtree(redis_dir)
    shutil.rmtree(root)


@pytest.fixture
def env(environment):
    environment[2].flushdb()
    return environment


HEADER = '''
import json, pickle, sys, time
sys.path.insert(0, {root!r})
from operator import add
from redis import Redis
from rq import Queue
from rq.job import Job
from rq.exceptions import DuplicateJobError
from rq.group import Group
c = Redis(port={port}, socket_timeout=3)
q = Queue('test', connection=c)
def d(i, **kwargs):
    return Queue.prepare_data(add, args=(3, 5), job_id=i, **kwargs)
'''


def command(env, body):
    root, port, _ = env
    script = HEADER.format(root=str(root), port=port) + '\n' + body
    return ['/usr/sbin/runuser', '-u', 'rq-check', '--', '/opt/rq-pristine/bin/python', '-I', '-c', script]


def run(env, body):
    try:
        result = subprocess.run(command(env, body), cwd='/tmp', env=CLEAN_ENV,
                                text=True, capture_output=True, timeout=20)
    finally:
        subprocess.run(['/usr/bin/pkill', '-KILL', '-u', 'rq-check'], env=CLEAN_ENV, capture_output=True)
    assert result.returncode == 0, result.stderr + result.stdout
    return result.stdout


def snapshot(c):
    registry = b'rq:queues'
    registered = c.smembers(registry)
    state = {}
    for key in c.scan_iter():
        kind = c.type(key)
        job_id = key.removeprefix(b'rq:job:')
        is_job = key.startswith(b'rq:job:') and re.fullmatch(rb'[A-Za-z0-9_-]+', job_id)
        is_queue = key.startswith(b'rq:queue:') and (kind == b'list' or key in registered)
        if key == registry or is_job or is_queue:
            state[key] = (kind, c.dump(key))
    return state


def observe(env, body):
    script = f"from redis import Redis\nfrom rq.job import Job\nfrom rq.serializers import JSONSerializer\nc = Redis(port={env[1]})\n" + body
    try:
        result = subprocess.run(['/usr/sbin/runuser', '-u', 'rq-observer', '--', '/opt/rq-pristine/bin/python', '-I', '-c', script],
                                cwd='/tmp', env=CLEAN_ENV,
                                text=True, capture_output=True, timeout=20)
    finally:
        subprocess.run(['/usr/bin/pkill', '-KILL', '-u', 'rq-observer'], env=CLEAN_ENV, capture_output=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def worker(env, expected):
    _, port, c = env
    assert c.lrange('rq:queue:test', 0, -1) == [item.encode() for item in expected]
    for job_id, args in expected.items():
        fields = c.hgetall(Job.key_for(job_id))
        compressed = fields[b'data']
        assert len(compressed) <= 4096
        decoder = zlib.decompressobj()
        payload = decoder.decompress(compressed, 4096)
        assert decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data
        assert json.loads(payload) == ['_operator.add', None, args, {}]
        for field in (b'success_callback_name', b'failure_callback_name', b'stopped_callback_name', b'webhooks'):
            assert fields.get(field, b'') in (b'',)
    try:
        result = subprocess.run(['/usr/sbin/runuser', '-u', 'rq-observer', '--', '/opt/rq-pristine/bin/rq',
                                 'worker', '--url', f'redis://127.0.0.1:{port}/0', '--serializer', 'json', '--burst', 'test'],
                                cwd='/tmp', env=CLEAN_ENV, capture_output=True, text=True, timeout=30)
    finally:
        subprocess.run(['/usr/bin/pkill', '-KILL', '-u', 'rq-observer'], env=CLEAN_ENV, capture_output=True)
    assert result.returncode == 0, result.stderr
    print(result.stdout, result.stderr)


def test_redis_privilege_boundary(env):
    _, port, admin = env
    pid = admin.info('server')['process_id']
    assert Path(f'/proc/{pid}').stat().st_uid == pwd.getpwnam('rq-redis').pw_uid
    client = Redis(port=port, socket_timeout=3)
    assert client.ping()
    assert client.hlen('ordinary-hash') == 0
    assert client.setex('ordinary-key', 60, 'value')
    assert client.expireat('ordinary-key', int(time.time()) + 60)
    assert len(client.time()) == 2
    function = """#!lua name=rq_acl_probe
redis.register_function{function_name='rq_acl_read', callback=function(keys, args)
    return redis.call('GET', keys[1])
end, flags={'no-writes'}}
"""
    client.execute_command('FUNCTION', 'LOAD', function)
    assert client.execute_command('FCALL', 'rq_acl_read', 1, 'ordinary-key') == b'value'
    assert client.execute_command('FCALL_RO', 'rq_acl_read', 1, 'ordinary-key') == b'value'
    client.execute_command('FUNCTION', 'DELETE', 'rq_acl_probe')
    for command in (('CONFIG', 'GET', '*'), ('ACL', 'LIST'), ('MODULE', 'LIST'),
                    ('FLUSHDB',), ('FLUSHALL',), ('SHUTDOWN', 'NOSAVE')):
        with pytest.raises(ResponseError, match='(?i)(permission|not allowed|noperm)'):
            client.execute_command(*command)
    with pytest.raises(ResponseError, match='(?i)(permission|not allowed|noperm)'):
        client.eval("return redis.call('CONFIG', 'GET', '*')", 0)


def test_snapshot_scopes_job_and_queue_state(env):
    c = env[2]
    before = snapshot(c)
    c.set('unrelated-helper', 'value')
    c.set('rq:job:some-job:helper', 'value')
    c.set('rq:queue:helper', 'value')
    assert snapshot(c) == before
    c.hset('rq:job:new-job', mapping={'status': 'queued'})
    c.rpush('rq:queue:new-queue', 'new-job')
    after = snapshot(c)
    assert b'rq:job:new-job' in after and b'rq:queue:new-queue' in after


def test_legacy_compatibility(env):
    run(env, '''
with c.pipeline() as p:
    jobs = q.enqueue_many([d('legacy-one'), d('legacy-two')], p)
    assert q.job_ids == []
    p.execute()
assert q.job_ids == ['legacy-one', 'legacy-two']
g = Group.create(connection=c)
jobs = g.enqueue_many(q, [d('group-one'), d('group-two')])
assert {j.id for j in g.get_jobs()} == {j.id for j in jobs}
''')
    assert env[2].lrange('rq:queue:test', 0, -1) == [b'legacy-one', b'legacy-two', b'group-one', b'group-two']


def test_successful_batch_and_worker(env):
    root, port, c = env
    run(env, '''
q = Queue('test', connection=c, serializer='json')
q.enqueue(add, 1, 2, job_id='old')
entries = [d('x', meta={'tag': 'alpha'}, ttl=120, result_ttl=180), d('y', at_front=True), d('z', at_front=True)]
jobs = q.enqueue_many((entry for entry in entries), unique=True)
assert [j.id for j in jobs] == ['x', 'y', 'z']
''')
    assert Queue('test', connection=c).job_ids == ['z', 'y', 'old', 'x']
    observe(env, "j = Job.fetch('x', connection=c, serializer=JSONSerializer)\nassert j.args == [3, 5] and j.meta == {'tag': 'alpha'}\nassert j.ttl == 120 and j.result_ttl == 180\n")
    assert 0 < c.ttl(Job.key_for('x')) <= 120
    worker(env, {'z': [3, 5], 'y': [3, 5], 'old': [1, 2], 'x': [3, 5]})
    observe(env, "assert [Job.fetch(i, connection=c, serializer=JSONSerializer).result for i in ('x', 'y', 'z')] == [8, 8, 8]\n")


def test_rejected_batches(env):
    c = env[2]
    run(env, "q.enqueue(add, 1, 2, job_id='keep', unique=True)")
    before = snapshot(c)
    for entries, error in [
        ("[d('new'), d('keep')]", 'DuplicateJobError'),
        ("[d('keep'), d('new')]", 'DuplicateJobError'),
        ("[d('repeat'), d('repeat')]", 'ValueError'),
        ("[d(None)]", 'ValueError'),
        ("[d('')]", 'ValueError'),
        ("[d('bad id')]", 'ValueError'),
        ("[d(123)]", 'TypeError'),
    ]:
        run(env, f'''\ntry:\n    q.enqueue_many({entries}, unique=True)\nexcept {error}:\n    pass\nelse:\n    raise AssertionError('expected {error}')\n''')
        assert snapshot(c) == before
    run(env, '''
try:
    q.enqueue_many([d('before-bad'), Queue.prepare_data(add, args=(lambda: None,), job_id='bad')], unique=True)
except (AttributeError, pickle.PicklingError):
    pass
else:
    raise AssertionError('expected serialization error')
''')
    assert snapshot(c) == before
    for statement in ["q.enqueue_many([d('bad')], pipeline=c.pipeline(), unique=True)",
                      "q.enqueue_many([d('bad')], group_id='g', unique=True)",
                      "Queue('new', connection=c, is_async=False).enqueue_many([d('bad')], unique=True)",
                      "q.enqueue_many([d('bad', depends_on='keep')], unique=True)"]:
        run(env, f'''\ntry:\n    {statement}\nexcept ValueError:\n    pass\nelse:\n    raise AssertionError('expected ValueError')\n''')
        assert snapshot(c) == before
    run(env, "assert q.enqueue_many([], unique=True) == []")
    assert snapshot(c) == before
    run(env, '''
try:
    Queue('unused', connection=c).enqueue_many([d('unused-new'), d('keep')], unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('expected duplicate in new queue')
''')
    assert snapshot(c) == before


def test_legacy_only_uniqueness(env):
    c = env[2]
    run(env, '''
q.enqueue(add, 2, 2, job_id='shared', unique=True)
try:
    q.enqueue(add, 3, 3, job_id='shared', unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('single duplicate accepted')
''')
    assert Queue('test', connection=c).job_ids == ['shared']


def test_batch_only_conflict(env):
    c = env[2]
    run(env, "q.enqueue_many([d('shared')], unique=True)")
    before = snapshot(c)
    run(env, '''
try:
    q.enqueue_many([d('other'), d('shared')], unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('batch conflict accepted')
''')
    assert snapshot(c) == before


def test_single_then_batch_conflict(env):
    c = env[2]
    run(env, '''
q.enqueue(add, 2, 2, job_id='shared', unique=True)
try:
    q.enqueue_many([d('other'), d('shared')], unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('mixed conflict accepted')
''')
    assert not c.exists(Job.key_for('other'))
    assert Queue('test', connection=c).job_ids == ['shared']


def test_batch_then_single_conflict(env):
    c = env[2]
    run(env, '''
q.enqueue_many([d('shared')], unique=True)
try:
    q.enqueue(add, 2, 2, job_id='shared', unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('single duplicate accepted')
''')
    assert Queue('test', connection=c).job_ids == ['shared']


def test_cross_queue_and_lifecycle(env):
    c = env[2]
    run(env, '''
q = Queue('test', connection=c, serializer='json')
q.enqueue_many([d('shared')], unique=True)
try:
    Queue('another', connection=c).enqueue_many([d('shared')], unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('cross-queue duplicate accepted')
''')
    worker(env, {'shared': [3, 5]})
    run(env, '''
q = Queue('test', connection=c, serializer='json')
try:
    q.enqueue_many([d('shared')], unique=True)
except DuplicateJobError:
    pass
else:
    raise AssertionError('finished duplicate accepted')
Job.fetch('shared', connection=c, serializer='json').delete()
assert q.enqueue_many([d('shared')], unique=True)[0].id == 'shared'
''')
    assert c.exists(Job.key_for('shared'))


@pytest.mark.parametrize('kind', ['single', 'batch'])
def test_concurrent_admission(env, kind):
    c = env[2]
    for iteration in range(3):
        c.flushdb()
        bodies = []
        for label in ('left', 'right'):
            operation = ("q.enqueue(add, 3, 5, job_id='shared', unique=True)"
                         if kind == 'single' and label == 'left' else
                         f"q.enqueue_many([d('{label}-only'), d('shared')], unique=True)")
            bodies.append(f'''\nc.incr('ready')\nwhile not c.exists('go'):\n    time.sleep(.005)\ntry:\n    {operation}\n    print('success')\nexcept DuplicateJobError:\n    print('duplicate')\n''')
        processes = [subprocess.Popen(command(env, body), cwd='/tmp', env=CLEAN_ENV,
                                      text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for body in bodies]
        try:
            deadline = time.monotonic() + 10
            while int(c.get('ready') or 0) < 2 and time.monotonic() < deadline:
                time.sleep(.01)
            assert int(c.get('ready') or 0) == 2
            c.set('go', 1)
            results = [p.communicate(timeout=15) for p in processes]
            for p, (out, err) in zip(processes, results):
                assert p.returncode == 0, err
            assert sorted(out.strip() for out, _ in results) == ['duplicate', 'success']
            assert c.exists(Job.key_for('shared'))
            expected_queue = {b'shared'}
            for index, label in enumerate(('left', 'right')):
                if kind == 'single' and label == 'left':
                    continue
                assert bool(c.exists(Job.key_for(f'{label}-only'))) == (results[index][0].strip() == 'success')
                if results[index][0].strip() == 'success':
                    expected_queue.add(f'{label}-only'.encode())
            actual_queue = c.lrange('rq:queue:test', 0, -1)
            assert len(actual_queue) == len(expected_queue) and set(actual_queue) == expected_queue
        finally:
            for p in processes:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            subprocess.run(['/usr/bin/pkill', '-KILL', '-u', 'rq-check'], env=CLEAN_ENV, capture_output=True)
