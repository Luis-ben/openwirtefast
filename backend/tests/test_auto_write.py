from sqlmodel import Session, SQLModel, create_engine, select

import pytest

from backend.app.models import ChapterPlan, Draft, QualityReport, WritingProject
from backend.app.writer import auto_write_pipeline


@pytest.mark.asyncio
async def test_auto_write_pipeline_creates_project_and_chapters(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    progress_events = []

    with Session(engine) as session:
        result = await auto_write_pipeline(
            session,
            material="林澈在旧街得到铜钱，许晚留下暗号，巡夜司追查，他必须查清地宫秘密并保护家人。",
            title_hint="旧街铜钱",
            preset_id="suspense_mystery",
            count=2,
            progress_cb=lambda value, message: progress_events.append((value, message)),
        )
        project = session.get(WritingProject, result["project"]["id"])
        drafts = session.exec(select(Draft).where(Draft.project_id == project.id)).all()
        plans = session.exec(select(ChapterPlan).where(ChapterPlan.project_id == project.id)).all()
        reports = session.exec(select(QualityReport).where(QualityReport.project_id == project.id)).all()

    assert project is not None
    assert project.bible
    assert len(drafts) == 2
    assert len(plans) == 2
    assert len(reports) == 2
    assert result["board"]["metrics"]["draft_count"] == 2
    assert result["audit"]["chapters_audited"] == 2
    assert progress_events


@pytest.mark.asyncio
async def test_auto_write_pipeline_continues_existing_project(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        project = WritingProject(title="已有项目", bible="圣经", outline="大纲", target_words=100000)
        session.add(project)
        session.commit()
        session.refresh(project)

        result = await auto_write_pipeline(
            session,
            project_id=project.id,
            start_chapter=3,
            count=1,
            user_direction="承接前文，进入旧街入口。",
        )
        draft = session.exec(select(Draft).where(Draft.project_id == project.id, Draft.chapter_no == 3)).first()

    assert result["project"]["id"] == project.id
    assert draft is not None
    assert draft.chapter_no == 3
    assert result["board"]["metrics"]["next_chapter"] == 1
