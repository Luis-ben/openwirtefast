import asyncio
import os
import time
import traceback
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Optional
from uuid import uuid4

from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlmodel import select

from .config import get_settings
from .database import session_scope
from .llm import is_retryable_llm_error
from .models import Job, now_utc
from .utils import json_dumps, safe_json_loads


JobHandler = Callable[[str, Dict[str, Any]], Awaitable[Dict[str, Any]]]


class JobCancelled(RuntimeError):
    pass


_BACKGROUND_TASKS: set[asyncio.Task] = set()
_WORKERS: list[asyncio.Task] = []
_HANDLERS: Dict[str, JobHandler] = {}
_CLAIM_LOCK: Optional[asyncio.Lock] = None
_WAKE_EVENT: Optional[asyncio.Event] = None
_STOP_EVENT: Optional[asyncio.Event] = None
_CURRENT_JOB_ID: ContextVar[str] = ContextVar("booker_current_job_id", default="")


def register_job_handler(job_type: str, handler: JobHandler) -> None:
    _HANDLERS[job_type] = handler


async def start_job_workers() -> None:
    global _CLAIM_LOCK, _WAKE_EVENT, _STOP_EVENT
    if _WORKERS:
        return
    _CLAIM_LOCK = asyncio.Lock()
    _WAKE_EVENT = asyncio.Event()
    _STOP_EVENT = asyncio.Event()
    _recover_interrupted_jobs()
    worker_count = max(1, get_settings().max_parallel_jobs)
    for index in range(worker_count):
        _WORKERS.append(asyncio.create_task(_worker_loop(f"pid-{os.getpid()}-worker-{index + 1}")))


async def stop_job_workers() -> None:
    if not _WORKERS:
        return
    if _STOP_EVENT:
        _STOP_EVENT.set()
    if _WAKE_EVENT:
        _WAKE_EVENT.set()
    _, pending = await asyncio.wait(_WORKERS, timeout=3)
    for task in pending:
        task.cancel()
    await asyncio.gather(*_WORKERS, return_exceptions=True)
    _WORKERS.clear()


async def create_durable_job(
    job_type: str,
    payload: Dict[str, Any],
    *,
    max_attempts: int = 2,
) -> str:
    if job_type not in _HANDLERS:
        raise ValueError(f"No durable job handler registered for {job_type}.")
    job_id = uuid4().hex
    with session_scope() as session:
        session.add(
            Job(
                id=job_id,
                job_type=job_type,
                status="queued",
                message="任务已进入持久化队列",
                payload_json=json_dumps(payload),
                max_attempts=max(1, max_attempts),
                resumable=True,
            )
        )
    if _WAKE_EVENT:
        _WAKE_EVENT.set()
    return job_id


async def create_job(job_type: str, coro_factory: Callable[[str], Awaitable[Dict[str, Any]]]) -> str:
    """Compatibility path for non-serializable one-off work.

    New background workflows should use ``create_durable_job``.
    """
    job_id = uuid4().hex
    with session_scope() as session:
        session.add(
            Job(
                id=job_id,
                job_type=job_type,
                status="queued",
                message="任务已创建",
                resumable=False,
            )
        )
    task = asyncio.create_task(_run_ephemeral_job(job_id, coro_factory))
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return job_id


async def _run_ephemeral_job(job_id: str, coro_factory: Callable[[str], Awaitable[Dict[str, Any]]]) -> None:
    update_job(job_id, status="running", progress=1, message="任务开始执行", heartbeat=True)
    try:
        result = await coro_factory(job_id)
        update_job(job_id, status="done", progress=100, message="任务完成", result=result, heartbeat=True)
    except Exception as exc:
        error_detail = f"{exc}\n{traceback.format_exc()}"
        update_job(job_id, status="failed", progress=100, message="任务失败", error=error_detail, heartbeat=True)


async def _worker_loop(worker_id: str) -> None:
    poll_seconds = max(0.2, get_settings().job_poll_interval_seconds)
    recovery_interval = max(30.0, min(300.0, get_settings().job_stale_after_minutes * 20.0))
    last_recovery = time.monotonic()
    while not (_STOP_EVENT and _STOP_EVENT.is_set()):
        if time.monotonic() - last_recovery >= recovery_interval:
            _recover_interrupted_jobs()
            last_recovery = time.monotonic()
        job = await _claim_next_job(worker_id)
        if job is None:
            if _WAKE_EVENT:
                _WAKE_EVENT.clear()
                try:
                    await asyncio.wait_for(_WAKE_EVENT.wait(), timeout=poll_seconds)
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(poll_seconds)
            continue
        await _execute_durable_job(job.id, worker_id)


async def _claim_next_job(worker_id: str) -> Optional[Job]:
    if _CLAIM_LOCK is None:
        return None
    async with _CLAIM_LOCK:
        with session_scope() as session:
            now = now_utc()
            candidates = session.exec(
                select(Job)
                .where(Job.status == "queued", Job.cancel_requested == False)  # noqa: E712
                .order_by(Job.created_at)
            ).all()
            for candidate in candidates:
                if candidate.job_type not in _HANDLERS or not _job_is_due(candidate.next_run_at, now):
                    continue
                result = session.execute(
                    update(Job)
                    .where(
                        Job.id == candidate.id,
                        Job.status == "queued",
                        Job.cancel_requested == False,  # noqa: E712
                        Job.attempts == candidate.attempts,
                    )
                    .values(
                        status="running",
                        message="任务开始执行",
                        attempts=candidate.attempts + 1,
                        worker_id=worker_id,
                        heartbeat_at=now,
                        updated_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount != 1:
                    continue
                session.flush()
                session.expire_all()
                claimed = session.get(Job, candidate.id)
                if claimed is None:
                    return None
                session.expunge(claimed)
                return claimed
            return None


def _job_is_due(next_run_at: Optional[datetime], now: datetime) -> bool:
    if next_run_at is None:
        return True
    normalized_next = next_run_at
    normalized_now = now
    if normalized_next.tzinfo is None:
        normalized_next = normalized_next.replace(tzinfo=timezone.utc)
    if normalized_now.tzinfo is None:
        normalized_now = normalized_now.replace(tzinfo=timezone.utc)
    return normalized_next <= normalized_now


async def _execute_durable_job(job_id: str, worker_id: str) -> None:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if not job:
            return
        payload = safe_json_loads(job.payload_json, {})
        handler = _HANDLERS.get(job.job_type)
    if handler is None:
        update_job(job_id, status="interrupted", message="缺少任务处理器，无法恢复", heartbeat=True)
        return
    try:
        ensure_job_active(job_id)
        context_token = _CURRENT_JOB_ID.set(job_id)
        try:
            result = await _await_with_job_heartbeat(job_id, worker_id, handler(job_id, payload))
        finally:
            _CURRENT_JOB_ID.reset(context_token)
        ensure_job_active(job_id)
        update_job(
            job_id,
            status="done",
            progress=100,
            message="任务完成",
            result=result,
            worker_id=worker_id,
            heartbeat=True,
            expected_worker_id=worker_id,
        )
    except JobCancelled:
        update_job(job_id, status="cancelled", message="任务已取消", worker_id=worker_id, heartbeat=True)
    except Exception as exc:
        detail = f"{exc}\n{traceback.format_exc()}"
        with session_scope() as session:
            job = session.get(Job, job_id)
            owns_job = bool(job and job.status == "running" and job.worker_id == worker_id)
            retry = bool(
                owns_job
                and job
                and job.resumable
                and job.attempts < job.max_attempts
                and not job.cancel_requested
                and _job_error_is_retryable(exc)
            )
            if job and not owns_job:
                return
            if job:
                checkpoint = safe_json_loads(job.checkpoint_json, {})
                history = checkpoint.get("failure_history", [])
                if not isinstance(history, list):
                    history = []
                failure = {
                    "attempt": job.attempts,
                    "at": now_utc().isoformat(),
                    "error": str(exc)[:800],
                }
                history.append(failure)
                checkpoint["failure_count"] = int(checkpoint.get("failure_count", 0) or 0) + 1
                checkpoint["last_failure"] = failure
                checkpoint["failure_history"] = history[-12:]
                job.checkpoint_json = json_dumps(checkpoint)
            if retry and job:
                job.status = "queued"
                job.message = f"执行失败，准备第 {job.attempts + 1} 次尝试"
                job.error = detail
                job.next_run_at = now_utc() + timedelta(seconds=min(30, 2 ** job.attempts))
                job.worker_id = ""
                job.updated_at = now_utc()
                session.add(job)
            elif job:
                job.status = "failed"
                job.progress = 100
                job.message = "任务失败（错误不可自动重试）" if not _job_error_is_retryable(exc) else "任务失败"
                job.error = detail
                job.heartbeat_at = now_utc()
                job.updated_at = now_utc()
                session.add(job)
        if _WAKE_EVENT:
            _WAKE_EVENT.set()


def update_job(
    job_id: str,
    status: str = None,
    progress: int = None,
    message: str = None,
    result: Dict[str, Any] = None,
    error: str = None,
    checkpoint: Dict[str, Any] = None,
    worker_id: str = None,
    heartbeat: bool = False,
    expected_worker_id: str = None,
) -> bool:
    with session_scope() as session:
        job = session.exec(select(Job).where(Job.id == job_id)).one_or_none()
        if job is None:
            return False
        if expected_worker_id is not None and (
            job.status != "running" or job.worker_id != expected_worker_id
        ):
            return False
        if status is not None:
            job.status = status
        if progress is not None:
            job.progress = max(0, min(100, progress))
        if message is not None:
            job.message = message
        if result is not None:
            job.result_json = json_dumps(result)
        if error is not None:
            job.error = error
        if checkpoint is not None:
            current = safe_json_loads(job.checkpoint_json, {})
            current.update(checkpoint)
            job.checkpoint_json = json_dumps(current)
        if worker_id is not None:
            job.worker_id = worker_id
        if heartbeat:
            job.heartbeat_at = now_utc()
        job.updated_at = now_utc()
        session.add(job)
    return True


def ensure_job_active(job_id: str) -> None:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if not job or job.cancel_requested:
            raise JobCancelled("Job cancellation requested.")


def ensure_current_job_active() -> None:
    job_id = _CURRENT_JOB_ID.get()
    if job_id:
        ensure_job_active(job_id)


def get_job_checkpoint(job_id: str) -> Dict[str, Any]:
    with session_scope() as session:
        job = session.get(Job, job_id)
        return safe_json_loads(job.checkpoint_json, {}) if job else {}


def request_job_cancellation(job_id: str) -> bool:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if not job or job.status in {"done", "failed", "cancelled"}:
            return False
        job.cancel_requested = True
        job.message = "正在取消任务"
        job.updated_at = now_utc()
        session.add(job)
    return True


def retry_job(job_id: str) -> bool:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if not job or not job.resumable or job.job_type not in _HANDLERS:
            return False
        if job.status not in {"failed", "cancelled", "interrupted"}:
            return False
        job.status = "queued"
        job.progress = 0
        job.message = "任务已重新入队"
        job.error = ""
        job.cancel_requested = False
        job.attempts = 0
        job.next_run_at = None
        job.updated_at = now_utc()
        session.add(job)
    if _WAKE_EVENT:
        _WAKE_EVENT.set()
    return True


def _recover_interrupted_jobs() -> None:
    now = now_utc()
    stale_after = timedelta(minutes=max(1, get_settings().job_stale_after_minutes))
    with session_scope() as session:
        queued = session.exec(select(Job).where(Job.status == "queued")).all()
        for job in queued:
            if job.job_type in _HANDLERS:
                continue
            session.execute(
                update(Job)
                .where(Job.id == job.id, Job.status == "queued")
                .values(
                    status="interrupted",
                    message="缺少任务处理器，无法恢复",
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )

        running = session.exec(select(Job).where(Job.status == "running")).all()
        for job in running:
            if job.cancel_requested:
                job.status = "cancelled"
                job.message = "任务已取消，可从检查点恢复"
                job.worker_id = ""
                job.heartbeat_at = now
                job.updated_at = now
                session.add(job)
                continue
            if not _heartbeat_is_stale(job.heartbeat_at, now, stale_after):
                continue
            has_payload = bool(safe_json_loads(job.payload_json, {}))
            if job.resumable and has_payload and job.job_type in _HANDLERS:
                values = {
                    "status": "queued",
                    "message": "任务心跳超时，已恢复到队列",
                    "worker_id": "",
                    "next_run_at": None,
                    "updated_at": now,
                }
            else:
                values = {
                    "status": "interrupted",
                    "message": "任务心跳超时且无法恢复",
                    "updated_at": now,
                }
            conditions = [Job.id == job.id, Job.status == "running", Job.worker_id == job.worker_id]
            if job.heartbeat_at is None:
                conditions.append(Job.heartbeat_at.is_(None))
            else:
                conditions.append(Job.heartbeat_at == job.heartbeat_at)
            session.execute(
                update(Job)
                .where(*conditions)
                .values(**values)
                .execution_options(synchronize_session=False)
            )


async def _await_with_job_heartbeat(
    job_id: str,
    worker_id: str,
    operation: Awaitable[Dict[str, Any]],
) -> Dict[str, Any]:
    task = asyncio.create_task(_job_heartbeat_loop(job_id, worker_id))
    try:
        return await operation
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _job_heartbeat_loop(job_id: str, worker_id: str) -> None:
    stale_seconds = max(60.0, get_settings().job_stale_after_minutes * 60.0)
    interval = max(5.0, min(60.0, stale_seconds / 3.0))
    while True:
        await asyncio.sleep(interval)
        try:
            if not _touch_owned_job_heartbeat(job_id, worker_id):
                return
        except Exception:
            # A transient database lock should not cancel paid provider work.
            continue


def _touch_owned_job_heartbeat(job_id: str, worker_id: str) -> bool:
    with session_scope() as session:
        now = now_utc()
        result = session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "running", Job.worker_id == worker_id)
            .values(heartbeat_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1


def _heartbeat_is_stale(
    heartbeat_at: Optional[datetime],
    now: datetime,
    stale_after: timedelta,
) -> bool:
    if heartbeat_at is None:
        return True
    heartbeat = heartbeat_at
    current = now
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return heartbeat <= current - stale_after


def _job_error_is_retryable(exc: BaseException) -> bool:
    if is_retryable_llm_error(exc):
        return True
    if isinstance(exc, OperationalError):
        return "locked" in str(exc).lower() or "busy" in str(exc).lower()
    if isinstance(exc, RuntimeError):
        message = str(exc).lower()
        return "refusing to save a partial chapter" in message or "draft segment returned only" in message
    return False
