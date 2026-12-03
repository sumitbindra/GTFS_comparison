"""Background jobs that build a comparison database from two uploaded feeds.

Each upload starts exactly one job. The progress page only watches it, so
refreshing the page, opening it twice or reconnecting never starts a second
load. A job writes to "<name>.db.partial" and renames it to "<name>.db" only
when everything loaded, so a failed or unfinished load never shows up as a
comparison and never blocks its name.

Jobs live in this process's memory: run the app as a single process (the Flask
development server, or gunicorn with one worker and several threads).
"""
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..models.database import FEED_A, FEED_B, init_db, set_comparison_name, set_feed_labels
from .comparison_manager import get_comparison_path
from .gtfs_loader import LOAD_STEPS, load_feed_with_callback
from .upload_service import cleanup_session

log = logging.getLogger(__name__)

PARTIAL_SUFFIX = '.partial'
FINISHED_JOB_TTL = 3600  # seconds a finished job stays available to its progress page


class NameInUseError(ValueError):
    """A comparison with this name exists or is being built."""


@dataclass
class Job:
    id: str
    comparison_name: str
    label1: str
    label2: str
    steps: List[str]
    status: str = 'running'  # running | complete | error
    step: int = 0
    message: str = 'Starting...'
    error: Optional[str] = None
    finished_at: Optional[float] = None
    version: int = 0
    _changed: threading.Condition = field(default_factory=threading.Condition, repr=False)

    def update(self, **changes):
        with self._changed:
            for key, value in changes.items():
                setattr(self, key, value)
            self.version += 1
            self._changed.notify_all()

    def snapshot(self) -> dict:
        with self._changed:
            return {
                'status': self.status,
                'step': self.step,
                'total_steps': len(self.steps),
                'message': self.message,
                'error': self.error,
                'version': self.version,
            }

    def wait_for_update(self, seen_version: int, timeout: float) -> Optional[dict]:
        """Wait until the job changes after seen_version; return its state, or None on timeout."""
        with self._changed:
            if not self._changed.wait_for(lambda: self.version != seen_version, timeout):
                return None
            return self.snapshot()


_jobs: Dict[str, Job] = {}
_jobs_lock = threading.Lock()


def get_job(job_id: str) -> Optional[Job]:
    with _jobs_lock:
        return _jobs.get(job_id)


def running_jobs() -> List[Job]:
    with _jobs_lock:
        return [job for job in _jobs.values() if job.status == 'running']


def is_name_in_use(comparison_name: str) -> bool:
    """True while a job is building a comparison with this name."""
    with _jobs_lock:
        return _name_in_use(comparison_name)


def _name_in_use(comparison_name: str) -> bool:
    target = os.path.normcase(get_comparison_path(comparison_name))
    return any(
        job.status == 'running' and os.path.normcase(get_comparison_path(job.comparison_name)) == target
        for job in _jobs.values()
    )


def start_comparison_job(job_id: str, comparison_name: str, label1: str, label2: str,
                         file1_path: str, file2_path: str) -> Job:
    """Start building a comparison in a background thread and return its job.

    Raises NameInUseError if the comparison exists or another job is building it.
    """
    steps = ['Preparing database']
    for label in (label1, label2):
        steps += [f'Loading {label} {text}' for _step, text in LOAD_STEPS]
    steps.append('Saving comparison')
    job = Job(id=job_id, comparison_name=comparison_name, label1=label1, label2=label2, steps=steps)

    with _jobs_lock:
        if os.path.exists(get_comparison_path(comparison_name)) or _name_in_use(comparison_name):
            raise NameInUseError(f'A comparison named "{comparison_name}" already exists')
        _prune_finished_jobs()
        _jobs[job_id] = job

    threading.Thread(
        target=_run_job,
        args=(job, file1_path, file2_path),
        name=f'comparison-{job_id[:8]}',
        daemon=True
    ).start()
    return job


def _prune_finished_jobs():
    cutoff = time.time() - FINISHED_JOB_TTL
    for job_id in [j.id for j in _jobs.values() if j.finished_at and j.finished_at < cutoff]:
        del _jobs[job_id]


def _run_job(job: Job, file1_path: str, file2_path: str):
    final_path = get_comparison_path(job.comparison_name)
    partial_path = final_path + PARTIAL_SUFFIX
    step_text = dict(LOAD_STEPS)

    try:
        job.update(step=1, message='Preparing database...')
        _remove_database(partial_path)  # left over from an interrupted run
        init_db(partial_path)
        set_comparison_name(job.comparison_name, partial_path)
        set_feed_labels(job.label1, job.label2, partial_path)

        feeds = ((FEED_A, file1_path, job.label1), (FEED_B, file2_path, job.label2))
        for index, (feed, zip_path, label) in enumerate(feeds):
            first_step = 2 + index * len(LOAD_STEPS)
            step_numbers = {step: first_step + i for i, (step, _text) in enumerate(LOAD_STEPS)}

            def report(step, detail=None, step_numbers=step_numbers, label=label):
                message = f'Loading {label} {step_text.get(step, step)}...'
                if detail:
                    message += f' ({detail})'
                job.update(step=step_numbers.get(step, job.step), message=message)

            load_feed_with_callback(feed, zip_path, partial_path, callback=report)

        job.update(step=len(job.steps), message='Saving comparison...')
        if os.path.exists(final_path):
            raise NameInUseError(
                f'A comparison named "{job.comparison_name}" was created while this one was loading')
        os.replace(partial_path, final_path)
        outcome = {'status': 'complete', 'message': 'Complete! Redirecting...'}

    except Exception as exc:
        log.exception('Comparison job %s (%s) failed', job.id, job.comparison_name)
        _remove_database(partial_path)
        outcome = {'status': 'error', 'message': 'Error', 'error': str(exc) or exc.__class__.__name__}

    # Tidy up before reporting the outcome, so a finished job has nothing left on disk
    try:
        cleanup_session(job.id)
    except OSError:
        log.warning('Could not remove the uploaded files of job %s', job.id, exc_info=True)
    job.update(finished_at=time.time(), **outcome)


def _remove_database(db_path: str):
    for path in (db_path, db_path + '-journal', db_path + '-wal', db_path + '-shm'):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError:
            log.warning('Could not remove %s', path, exc_info=True)
