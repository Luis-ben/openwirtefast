import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlmodel import Session, SQLModel, create_engine

from backend.app import jobs
from backend.app import workflow_handlers
from backend.app.main import _active_project_job
from backend.app.models import Draft, Job, WritingProject
from backend.app.utils import safe_json_loads


def test_retry_due_time_accepts_sqlite_naive_datetime():
    now = datetime.now(timezone.utc)
    assert jobs._job_is_due((now - timedelta(seconds=1)).replace(tzinfo=None), now)
    assert not jobs._job_is_due((now + timedelta(seconds=30)).replace(tzinfo=None), now)


def test_marathon_direction_uses_project_profile_without_foreign_story_rules():
    project = WritingProject(
        title="写字楼心事",
        genre="都市职场情感",
        audience="成年女性读者",
        protagonist="周宁",
        requirements="慢热现实主义，关系变化来自职业选择。",
        taboo="禁止修仙、系统和无脑打脸。",
    )
    guidance = workflow_handlers._marathon_project_guidance(project)
    direction = workflow_handlers._marathon_direction(
        "保持克制",
        11,
        30000,
        300000,
        100,
        [],
        guidance,
    )

    assert "都市职场情感" in direction
    assert "周宁" in direction
    assert "保持克制" in direction
    assert "番茄男频东方玄幻" not in direction
    assert "陆烬" not in direction
    assert "青霄" not in direction


def test_job_retry_policy_avoids_ambiguous_read_timeout_but_keeps_transient_failures():
    request = httpx.Request("POST", "https://relay.example/v1/chat/completions")
    assert not jobs._job_error_is_retryable(httpx.ReadTimeout("late response", request=request))
    assert jobs._job_error_is_retryable(
        httpx.HTTPStatusError(
            "failed dependency",
            request=request,
            response=httpx.Response(424, request=request),
        )
    )
    assert jobs._job_error_is_retryable(
        RuntimeError("Draft segment returned only 300 Chinese characters; refusing to save a partial chapter.")
    )
    assert not jobs._job_error_is_retryable(ValueError("invalid project id"))


def test_active_project_job_blocks_destructive_project_actions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Job(id="done", job_type="continue_writing", status="done", payload_json='{"project_id": 7}'))
        session.add(Job(id="other", job_type="continue_writing", status="running", payload_json='{"project_id": 8}'))
        session.add(Job(id="active", job_type="novel_marathon", status="running", payload_json='{"project_id": 7}'))
        session.commit()

        match = _active_project_job(session, 7)

    assert match is not None
    assert match.id == "active"


def test_recovery_only_requeues_stale_owned_jobs(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def local_scope():
        with Session(engine) as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    async def handler(_job_id, _payload):
        return {}

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(jobs, "session_scope", local_scope)
    monkeypatch.setattr(jobs, "get_settings", lambda: SimpleNamespace(job_stale_after_minutes=15))
    monkeypatch.setattr(jobs, "_HANDLERS", {"resume": handler})
    with Session(engine) as session:
        session.add(
            Job(
                id="fresh",
                job_type="resume",
                status="running",
                payload_json='{"ok": true}',
                worker_id="worker-a",
                heartbeat_at=now - timedelta(minutes=2),
            )
        )
        session.add(
            Job(
                id="stale",
                job_type="resume",
                status="running",
                payload_json='{"ok": true}',
                worker_id="worker-b",
                heartbeat_at=now - timedelta(minutes=30),
            )
        )
        session.add(
            Job(
                id="cancel-requested",
                job_type="resume",
                status="running",
                payload_json='{"ok": true}',
                worker_id="worker-c",
                heartbeat_at=now - timedelta(minutes=1),
                cancel_requested=True,
            )
        )
        session.add(Job(id="unknown", job_type="removed_handler", status="queued", payload_json='{"ok": true}'))
        session.commit()

    jobs._recover_interrupted_jobs()

    with Session(engine) as session:
        fresh = session.get(Job, "fresh")
        stale = session.get(Job, "stale")
        cancelled = session.get(Job, "cancel-requested")
        unknown = session.get(Job, "unknown")
        assert fresh.status == "running"
        assert fresh.worker_id == "worker-a"
        assert stale.status == "queued"
        assert stale.worker_id == ""
        assert cancelled.status == "cancelled"
        assert cancelled.worker_id == ""
        assert unknown.status == "interrupted"


@pytest.mark.asyncio
async def test_job_claim_is_conditional_and_single_owner(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def local_scope():
        with Session(engine) as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    async def handler(_job_id, _payload):
        return {}

    monkeypatch.setattr(jobs, "session_scope", local_scope)
    monkeypatch.setattr(jobs, "_HANDLERS", {"claim": handler})
    monkeypatch.setattr(jobs, "_CLAIM_LOCK", asyncio.Lock())
    with Session(engine) as session:
        session.add(Job(id="only-once", job_type="claim", status="queued", payload_json='{"ok": true}'))
        session.commit()

    first = await jobs._claim_next_job("pid-1-worker-1")
    second = await jobs._claim_next_job("pid-2-worker-1")

    assert first is not None
    assert first.worker_id == "pid-1-worker-1"
    assert first.attempts == 1
    assert second is None
    with Session(engine) as session:
        stored = session.get(Job, "only-once")
        assert stored.status == "running"
        assert stored.worker_id == "pid-1-worker-1"


@pytest.mark.asyncio
async def test_durable_job_persists_payload_and_result(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def local_scope():
        with Session(engine) as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    async def handler(job_id, payload):
        jobs.update_job(job_id, progress=60, message="处理中", heartbeat=True)
        return {"echo": payload["value"]}

    monkeypatch.setattr(jobs, "session_scope", local_scope)
    jobs._HANDLERS.clear()
    jobs.register_job_handler("test_durable", handler)
    await jobs.start_job_workers()
    try:
        job_id = await jobs.create_durable_job("test_durable", {"value": "ok"})
        for _ in range(30):
            with Session(engine) as session:
                job = session.get(Job, job_id)
                if job and job.status == "done":
                    break
            await asyncio.sleep(0.05)
        with Session(engine) as session:
            job = session.get(Job, job_id)
            assert job is not None
            assert job.status == "done"
            assert safe_json_loads(job.payload_json, {})["value"] == "ok"
            assert safe_json_loads(job.result_json, {})["echo"] == "ok"
            assert job.heartbeat_at is not None
    finally:
        await jobs.stop_job_workers()
        jobs._HANDLERS.clear()


@pytest.mark.asyncio
async def test_novel_marathon_fills_missing_chapters_until_both_targets(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def local_scope():
        with Session(engine) as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    calls = []
    checkpoints = {}

    async def fake_continue(session, project_id, chapter_no, count, direction):
        calls.append(chapter_no)
        draft = Draft(
            project_id=project_id,
            chapter_no=chapter_no,
            title=f"第{chapter_no}章",
            content="正文",
            summary="摘要",
            word_count=8000,
        )
        session.add(draft)
        session.commit()
        session.refresh(draft)
        return [draft]

    def fake_update(_job_id, **kwargs):
        checkpoints.update(kwargs.get("checkpoint") or {})

    monkeypatch.setattr(workflow_handlers, "session_scope", local_scope)
    monkeypatch.setattr(workflow_handlers, "continue_writing", fake_continue)
    monkeypatch.setattr(workflow_handlers, "ensure_job_active", lambda _job_id: None)
    monkeypatch.setattr(workflow_handlers, "get_job_checkpoint", lambda _job_id: {})
    monkeypatch.setattr(workflow_handlers, "update_job", fake_update)

    with Session(engine) as session:
        project = WritingProject(title="马拉松测试", target_words=10000)
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(Draft(project_id=project.id, chapter_no=1, content="正文", word_count=1000))
        session.add(Draft(project_id=project.id, chapter_no=2, content="正文", word_count=1000))
        session.commit()
        project_id = project.id

    result = await workflow_handlers._run_novel_marathon(
        "job-1",
        {
            "project_id": project_id,
            "start_chapter": 2,
            "target_words": 10000,
            "minimum_chapter": 4,
            "max_chapter": 5,
            "audit_every_chapters": 0,
        },
    )

    with Session(engine) as session:
        project = session.get(WritingProject, project_id)

    assert calls == [3, 4]
    assert result["target_reached"] is True
    assert result["total_words"] == 18000
    assert result["last_chapter"] == 4
    assert project.status == "completed"
    assert checkpoints["completed_chapter"] == 4
