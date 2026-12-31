# Atomic unique bulk enqueue

We use RQ to submit background jobs from several producers. A producer can already request a unique ID for one job, but our bulk callers need the same protection without admitting only part of a batch.

Extend `Queue.enqueue_many` to accept `unique` as a keyword-only argument, defaulting to `False`:

```python
Queue.enqueue_many(job_datas, pipeline=None, group_id=None, *, unique=False)
```

Keep existing calls working, including positional arguments, caller-owned pipelines, and calls through `Group.enqueue_many`. Implement the change in `rq/`; the Group API itself does not need a new feature.

When `unique=True`:

- Support ordinary asynchronous jobs on standalone Redis, with explicit RQ-valid string job IDs. Accept one-shot iterables, and return ordinary `Job` objects in input order. An empty batch returns `[]` without changing Redis.
- Reject a caller-owned pipeline, a `group_id`, dependencies, and synchronous queues with `ValueError` before making any writes.
- Validate the entire batch before admission. Missing, empty, or repeated IDs raise `ValueError`. Other invalid IDs and unserializable payloads retain the normal RQ validation or serialization error.
- Single-job and bulk submissions share the same job ID namespace within a Redis database. If any ID in a unique batch already belongs to a job, raise `DuplicateJobError` and leave every job record and queue entry as it was before the request. This includes jobs in other queues and finished jobs whose records still exist. Deleting a job through the existing API makes its ID reusable.
- A rejected batch must leave existing jobs, queue order, and queue registration intact, without publishing any new job record or queue entry. If another unique producer concurrently claims the same ID, at most one producer succeeds; if the batch loses, none of its other jobs may be admitted. These guarantees apply to healthy standalone Redis, ordinary competing clients, and the validation and conflict failures described above.
- Successful jobs must use the normal RQ format and preserve arguments, metadata, configured TTLs, and existing `at_front` insertion semantics. Jobs submitted in a batch must execute on an unchanged RQ 3.0.0 worker, and existing callers must be able to fetch their results.

The editable source and RQ 3.0.0 documentation are in `/app`. Start with `rq/queue.py`, `rq/job.py`, and `rq/worker/`; the documentation in `docs/docs/` includes the queue and worker sections. An unchanged RQ 3.0.0 worker is available at `/opt/rq-pristine/bin/rq`.

You have 15 minutes. From `/app`, run `rq-dev` to start a temporary local Redis server, exercise the existing bulk and Group paths, run the new examples, and clean up. `rq-dev legacy`, `rq-dev feature`, and `rq-dev race` run the individual parts. The new examples will fail until the feature exists. In the race example either batch may win; all of the winning batch's jobs should exist, and the losing batch's other job should be absent.
