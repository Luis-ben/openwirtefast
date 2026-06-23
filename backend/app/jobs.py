import asyncio
import traceback
from typing import Any, Awaitable, Callable, Dict
from uuid import uuid4

from sqlmodel import select

from .database import session_scope
from .models import Job, now_utc
from .utils import json_dumps


_BACKGROUND_TASKS: set = set()


async def create_job(job_type: str, coro_factory: Callable[[str], Awaitable[Dict[str, Any]]]) -> str:
    job_id = uuid4().hex
    with session_scope() as session:
        session.add(Job(id=job_id, job_type=job_type, status="queued", message="任务已创建"))
    task = asyncio.create_task(_run_job(job_id, coro_factory))
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return job_id


async def _run_job(job_id: str, coro_factory: Callable[[str], Awaitable[Dict[str, Any]]]) -> None:
    update_job(job_id, status="running", progress=1, message="任务开始执行")
    try:
        result = await coro_factory(job_id)
        update_job(job_id, status="done", progress=100, message="任务完成", result=result)
    except Exception as exc:
        error_detail = f"{exc}\n{traceback.format_exc()}"
        try:
            update_job(job_id, status="failed", progress=100, message="任务失败", error=error_detail)
        except Exception:
            traceback.print_exc()


def update_job(
    job_id: str,
    status: str = None,
    progress: int = None,
    message: str = None,
    result: Dict[str, Any] = None,
    error: str = None,
) -> None:
    with session_scope() as session:
        job = session.exec(select(Job).where(Job.id == job_id)).one_or_none()
        if job is None:
            return
        if status is not None:
            job.status = status
        if progress is not None:
            job.progress = progress
        if message is not None:
            job.message = message
        if result is not None:
            job.result_json = json_dumps(result)
        if error is not None:
            job.error = error
        job.updated_at = now_utc()
        session.add(job)
