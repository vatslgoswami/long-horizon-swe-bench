import multiprocessing as mp
import sys
from operator import add

from redis import Redis
from rq import Queue
from rq.exceptions import DuplicateJobError
from rq.job import Job


def data(job_id, a=2, b=3):
    return Queue.prepare_data(add, args=(a, b), job_id=job_id)


def legacy():
    conn = Redis()
    conn.flushdb()
    q = Queue('development', connection=conn)
    q.enqueue(add, 1, 2, job_id='existing', unique=True)
    try:
        q.enqueue(add, 4, 5, job_id='existing', unique=True)
    except DuplicateJobError:
        pass
    else:
        raise AssertionError('single enqueue accepted an existing job ID')
    assert q.job_ids == ['existing']
    print('Single-job uniqueness example passed')


def feature():
    conn = Redis()
    conn.flushdb()
    q = Queue('development', connection=conn)
    jobs = q.enqueue_many([data('first', 3, 4), data('second', 5, 6)], unique=True)
    assert [job.id for job in jobs] == ['first', 'second']
    assert q.job_ids == ['first', 'second']
    conn.flushdb()
    q.enqueue_many([data('existing')], unique=True)
    try:
        q.enqueue_many([data('fresh'), data('existing')], unique=True)
    except DuplicateJobError:
        pass
    else:
        raise AssertionError('batch accepted an existing batch job ID')
    assert not conn.exists(Job.key_for('fresh'))
    assert q.job_ids == ['existing']

    try:
        q.enqueue_many([data('repeated'), data('repeated')], unique=True)
    except ValueError:
        pass
    else:
        raise AssertionError('batch accepted repeated IDs')
    assert not conn.exists(Job.key_for('repeated'))
    print('Unique batch examples passed')


def contender(kind, barrier, outcomes):
    q = Queue('race', connection=Redis())
    try:
        barrier.wait(timeout=10)
        q.enqueue_many([data('shared'), data(f'{kind}-only')], unique=True)
        outcomes.put((kind, 'success'))
    except DuplicateJobError:
        outcomes.put((kind, 'duplicate'))
    except Exception as exc:
        outcomes.put((kind, f'error: {type(exc).__name__}: {exc}'))


def race():
    conn = Redis()
    conn.flushdb()
    barrier = mp.Barrier(2)
    outcomes = mp.Queue()
    processes = [mp.Process(target=contender, args=(kind, barrier, outcomes)) for kind in ('first', 'second')]
    for process in processes:
        process.start()
    try:
        results = dict(outcomes.get(timeout=15) for _ in processes)
    finally:
        for process in processes:
            process.join(timeout=2)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
    assert sorted(results.values()) == ['duplicate', 'success'], results
    assert conn.exists(Job.key_for('shared'))
    for kind in ('first', 'second'):
        assert bool(conn.exists(Job.key_for(f'{kind}-only'))) == (results[kind] == 'success')
    print('Race outcome:', results)


if __name__ == '__main__':
    {'legacy': legacy, 'feature': feature, 'race': race}[sys.argv[1]]()
