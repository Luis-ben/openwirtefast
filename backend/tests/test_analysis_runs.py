from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.analysis_runs import (
    complete_analysis_run,
    fail_analysis_run,
    prepare_analysis_run,
    update_analysis_run,
)
from backend.app.analyzer import activate_analysis_chapters, upsert_chapter_analysis_record
from backend.app.migrations import backfill_analysis_runs, backfill_writing_plans, backfill_writing_statuses
from backend.app.models import AnalysisRun, Chapter, ChapterAnalysis, ChapterPlan, Draft, Job, QualityReport, SceneCard, SourceBook, StyleProfile, WritingProject
from backend.app.utils import safe_json_loads


def _engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    return engine


def test_failed_new_run_does_not_replace_active_success():
    engine = _engine()
    with Session(engine) as session:
        book = SourceBook(
            title="版本保护",
            filename="version.txt",
            file_path="version.txt",
            status="analyzed",
            summary="旧成功总结",
            content_sha256="abc123",
        )
        session.add(book)
        session.commit()
        session.refresh(book)
        old = AnalysisRun(
            id="old-success",
            book_id=book.id,
            config_hash="old",
            mode="deep_layered",
            depth="deep",
            status="completed",
            stage="completed",
            progress=100,
            result_source="api",
            is_active=True,
            result_json='{"summary":"旧成功总结"}',
        )
        session.add(old)
        book.active_analysis_run_id = old.id
        session.add(book)
        session.commit()

        run = prepare_analysis_run(
            session,
            book,
            {"mode": "deep_layered", "depth": "deep"},
            {"mode": "api", "chat_model": "test-model"},
        )
        update_analysis_run(
            session,
            run,
            stage="chapters",
            progress=30,
            checkpoint={"completed_chapters": [1, 2]},
        )
        fail_analysis_run(session, run, RuntimeError("provider timeout"))
        session.refresh(book)
        session.refresh(old)

        assert run.status == "partial"
        assert run.result_source == "partial"
        assert not run.is_active
        assert old.is_active
        assert book.active_analysis_run_id == old.id
        assert book.summary == "旧成功总结"


def test_same_configuration_resumes_partial_run_and_activation_is_atomic():
    engine = _engine()
    with Session(engine) as session:
        book = SourceBook(
            title="断点恢复",
            filename="resume.txt",
            file_path="resume.txt",
            content_sha256="resume-hash",
        )
        session.add(book)
        session.commit()
        session.refresh(book)
        chapter = Chapter(book_id=book.id, chapter_index=1, title="开端", content="林澈进入旧街。")
        session.add(chapter)
        session.commit()
        session.refresh(chapter)

        config = {"mode": "layered", "depth": "standard", "chunk_chars": 3200}
        first = prepare_analysis_run(
            session,
            book,
            config,
            {"mode": "api", "chat_model": "test-model"},
        )
        update_analysis_run(
            session,
            first,
            stage="chapters",
            progress=45,
            checkpoint={"completed_chapters": [1]},
        )
        fail_analysis_run(session, first, "interrupted")

        resumed = prepare_analysis_run(
            session,
            book,
            config,
            {"mode": "api", "chat_model": "test-model"},
        )
        assert resumed.id == first.id
        assert resumed.status == "running"

        upsert_chapter_analysis_record(
            session,
            resumed.id,
            book.id,
            chapter,
            {"summary": "新版本章节摘要"},
            rendered_summary="完整的新版本章节摘要",
        )
        result = {"book_id": book.id, "summary": "新成功总结", "style_profile": {"tone": "克制"}}
        book.summary = result["summary"]
        activate_analysis_chapters(session, book.id, resumed.id)
        complete_analysis_run(session, resumed, book, result, result_source="api")
        session.refresh(chapter)
        session.refresh(book)

        assert resumed.status == "completed"
        assert resumed.is_active
        assert book.active_analysis_run_id == resumed.id
        assert chapter.summary == "完整的新版本章节摘要"


def test_legacy_analysis_is_backfilled_as_active_run():
    engine = _engine()
    with Session(engine) as session:
        book = SourceBook(
            title="旧报告",
            filename="legacy.txt",
            file_path="legacy.txt",
            status="analyzed",
            summary="历史总结",
            style_profile_json='{"tone":"清爽"}',
            analysis_version="layered-v3",
            analysis_mode="deep_layered",
            llm_mode="api",
        )
        session.add(book)
        session.commit()
        session.refresh(book)
        session.add(StyleProfile(book_id=book.id, tone="清爽"))
        session.add(ChapterAnalysis(book_id=book.id, chapter_index=1, story_summary="历史章节"))
        session.commit()
        book_id = book.id

    backfill_analysis_runs(engine)

    with Session(engine) as session:
        book = session.get(SourceBook, book_id)
        run = session.get(AnalysisRun, f"legacy-book-{book_id}")
        profile = session.exec(select(StyleProfile).where(StyleProfile.book_id == book_id)).one()
        chapter = session.exec(select(ChapterAnalysis).where(ChapterAnalysis.book_id == book_id)).one()

        assert run is not None
        assert run.status == "completed"
        assert run.result_source == "api"
        assert run.is_active
        assert book.active_analysis_run_id == run.id
        assert profile.run_id == run.id
        assert chapter.run_id == run.id
        assert safe_json_loads(run.result_json, {})["summary"] == "历史总结"


def test_legacy_project_target_chapters_comes_from_marathon_job():
    engine = _engine()
    with Session(engine) as session:
        project = WritingProject(title="两百万字项目", target_words=2_000_000, target_chapters=0)
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(
            Job(
                id="marathon-target",
                job_type="novel_marathon",
                status="done",
                payload_json=f'{{"project_id":{project.id},"minimum_chapter":650}}',
            )
        )
        session.add(ChapterPlan(project_id=project.id, chapter_no=1, status="planned"))
        session.add(SceneCard(project_id=project.id, chapter_no=1, scene_index=1, status="planned"))
        session.add(Draft(project_id=project.id, chapter_no=1, content="旧正文", word_count=3))
        session.add(QualityReport(project_id=project.id, chapter_no=1, score=62))
        session.commit()
        project_id = project.id

    backfill_writing_plans(engine)
    backfill_writing_statuses(engine)

    with Session(engine) as session:
        project = session.get(WritingProject, project_id)
        assert project.target_chapters == 650
        assert safe_json_loads(project.planning_json, {})["result_source"] == "legacy_backfill"
        assert session.exec(select(ChapterPlan).where(ChapterPlan.project_id == project_id)).one().status == "needs_revision"
        assert session.exec(select(SceneCard).where(SceneCard.project_id == project_id)).one().status == "needs_revision"
