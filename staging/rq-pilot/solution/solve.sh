#!/bin/bash
set -euo pipefail
python3 - <<'PY'
from pathlib import Path

path = Path('/app/rq/queue.py')
source = path.read_text()
old = '''        self, job_datas: Iterable[EnqueueData], pipeline: Pipeline | None = None, group_id: str | None = None
    ) -> list[Job]:'''
new = '''        self, job_datas: Iterable[EnqueueData], pipeline: Pipeline | None = None, group_id: str | None = None,
        *, unique: bool = False,
    ) -> list[Job]:'''
assert source.count(old) == 1
source = source.replace(old, new, 1)
marker = '''        jobs_without_dependencies = []
        jobs_with_unmet_dependencies = []'''
branch = '''        if unique:
            return self._enqueue_many_unique(job_datas, pipeline, group_id)

'''
assert source.count(marker) == 1
source = source.replace(marker, branch + marker, 1)
marker = '    def run_job(self, job: Job) -> Job:\n'
method = '''    def _enqueue_many_unique(self, job_datas, pipeline, group_id):
        from .exceptions import DuplicateJobError

        if pipeline is not None or group_id is not None or not self._is_async:
            raise ValueError('Unsupported unique batch option')
        entries = list(job_datas)
        ids = []
        jobs = []
        for entry in entries:
            if not isinstance(entry.job_id, str) or not entry.job_id:
                if entry.job_id is None or entry.job_id == '':
                    raise ValueError('An explicit job ID is required')
                raise TypeError('Job ID must be a string')
            if entry.job_id in ids:
                raise ValueError('Duplicate job ID in batch')
            if entry.depends_on:
                raise ValueError('Dependencies are unsupported')
            ids.append(entry.job_id)
            kwargs = entry._asdict()
            kwargs.pop('at_front')
            job = self.create_job(**kwargs)
            job.to_dict()
            jobs.append(job)
        if not jobs:
            return []
        keys = [job.key for job in jobs]
        while True:
            with self.connection.pipeline() as pipe:
                try:
                    pipe.watch(*keys)
                    if any(pipe.exists(key) for key in keys):
                        raise DuplicateJobError('A job ID already exists')
                    pipe.multi()
                    pipe.sadd(self.redis_queues_keys, self.key)
                    for entry, job in zip(entries, jobs):
                        self._enqueue_job(job, pipeline=pipe, at_front=entry.at_front)
                    pipe.execute()
                    return jobs
                except WatchError:
                    continue

'''
assert source.count(marker) == 1
path.write_text(source.replace(marker, method + marker, 1))
PY
