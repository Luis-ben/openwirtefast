from sqlmodel import Session, SQLModel, create_engine, select

import pytest

from backend.app.models import Character, ChapterPlan, Clue, Draft, Fact, PlotArc, QualityReport, Relation, SceneCard, WritingProject
from backend.app.trends import save_snapshot, seeded_trend_items
from backend.app.utils import safe_json_loads
from backend.app.writer import (
    delete_chapter,
    delete_project,
    export_project_markdown,
    chapter_context_package,
    continuity_audit,
    persist_plot_arcs,
    persist_scene_cards,
    plan_project_from_material,
    polish_project_material,
    project_memory,
    project_structure,
    quality_check,
    save_manual_draft,
    save_manual_draft_only,
    text_similarity,
    update_chapter_plan,
)


def test_delete_empty_chapter():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="测试")
        session.add(project)
        session.commit()
        session.refresh(project)
        result = delete_chapter(session, project.id, 1)
    assert result == {"plans": 0, "drafts": 0, "reports": 0, "scenes": 0}


def test_project_memory_and_export(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="星图旧街", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="人物", content="主角得到铜钱"))
        session.add(Draft(project_id=project.id, chapter_no=1, title="风起", content="正文", summary="摘要", word_count=2))
        session.commit()

        memory = project_memory(session, project.id)
        target = export_project_markdown(session, project.id, tmp_path)

    assert memory["facts"][0]["content"] == "主角得到铜钱"
    assert target.exists()
    assert "第1章 风起" in target.read_text(encoding="utf-8")


def test_update_plan_and_save_manual_draft_versions(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="人工修订")
        session.add(project)
        session.commit()
        session.refresh(project)

        plan = update_chapter_plan(
            session,
            project.id,
            2,
            title="暗门",
            arc="第一大故事",
            brief="主角发现暗门。",
            detailed="场景一发现线索，场景二进入暗门。",
        )
        first = save_manual_draft_only(session, project.id, 2, "暗门", "主角推开暗门，看见旧街深处的灯。")
        second = save_manual_draft_only(session, project.id, 2, "暗门修订", "主角推开暗门，看见旧街深处的灯。许晚留下的记号正在发亮。")
        target = export_project_markdown(session, project.id, tmp_path)
        plan_status = plan.status
        first_version = first.version
        second_version = second.version
        first_words = first.word_count
        second_words = second.word_count

    assert plan_status == "edited"
    assert first_version == 1
    assert second_version == 2
    assert second_words > first_words
    exported = target.read_text(encoding="utf-8")
    assert "暗门修订" in exported
    assert "许晚留下的记号" in exported


@pytest.mark.asyncio
async def test_save_manual_draft_updates_memory_and_quality(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="人工记忆", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)

        draft = await save_manual_draft(
            session,
            project.id,
            1,
            "铜钱发光",
            "林澈推开旧街暗门，看见铜钱发光。许晚留下的暗号指向地宫。",
        )
        memory = project_memory(session, project.id)
        reports = session.exec(select(QualityReport).where(QualityReport.project_id == project.id)).all()

    assert draft.summary
    assert any("演示模式摘要" in fact["content"] or "铜钱" in fact["content"] for fact in memory["facts"])
    assert reports


def test_delete_project_cascades():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="删除测试")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=1))
        session.add(Draft(project_id=project.id, chapter_no=1, title="一", content="正文"))
        session.add(QualityReport(project_id=project.id, chapter_no=1, score=80))
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="人物", content="事实"))
        session.commit()

        result = delete_project(session, project.id)
        remaining = session.get(WritingProject, project.id)

    assert result["projects"] == 1
    assert result["drafts"] == 1
    assert result["plans"] == 1
    assert result["reports"] == 1
    assert result["facts"] == 1
    assert remaining is None


def test_text_similarity_detects_overlap():
    left = "林澈沿着旧街向前，雨水落在铜钱边缘，星图亮起微光。"
    right = "林澈沿着旧街向前，雨水落在铜钱边缘，星图亮起微光。新的脚步声逼近。"
    other = "完全不同的现代办公室谈判场景，主角正在处理合同。"

    assert text_similarity(left, right) > 0.5
    assert text_similarity(left, other) < 0.1


def test_project_structure_persistence():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="结构测试")
        session.add(project)
        session.commit()
        session.refresh(project)
        persist_plot_arcs(
            session,
            project.id,
            [
                {
                    "arc_type": "major",
                    "title": "旧街大故事",
                    "chapter_start": 1,
                    "chapter_end": 20,
                    "goal": "找到星图秘密",
                    "conflict": "巡夜司施压",
                    "payoff": "第一次真相揭露",
                }
            ],
        )
        persist_scene_cards(
            session,
            project.id,
            1,
            [
                {
                    "title": "雨夜开局",
                    "pov": "林澈",
                    "location": "旧街",
                    "goal": "藏起铜钱",
                    "obstacle": "巡夜司敲门",
                    "conflict": "搜查与隐瞒",
                    "turn": "铜钱发光",
                    "hook": "门外的人知道真相",
                }
            ],
        )
        structure = project_structure(session, project.id)

    assert structure["arcs"][0]["title"] == "旧街大故事"
    assert structure["scenes"][0]["hook"] == "门外的人知道真相"


@pytest.mark.asyncio
async def test_plan_project_from_material_demo_mode(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    material = "林澈在雨夜旧街捡到铜钱，许晚留下暗号，巡夜司追查，他必须查清地宫秘密并保护家人。"
    with Session(engine) as session:
        project = await plan_project_from_material(session, material, title_hint="旧街铜钱", target_words=500000)
        structure = project_structure(session, project.id)
        characters = session.exec(select(Character).where(Character.project_id == project.id)).all()

    assert project.id is not None
    assert project.title
    assert project.status == "outlined"
    assert project.target_words == 500000
    assert project.bible
    assert project.protagonist == "林澈"
    assert any(character.name == "林澈" and character.role == "主角" for character in characters)
    assert structure["arcs"]


@pytest.mark.asyncio
async def test_polish_project_material_demo_mode(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    material = "一个普通修理师发现坏掉的法宝里藏着旧案证据。"
    with Session(engine) as session:
        result = await polish_project_material(
            session,
            material,
            title_hint="法宝修理师",
            world_type="仙侠宗门",
            world_map="宗门坊市和旧案档案库",
            writing_style="悬疑递进",
            target_words=600000,
            chapter_count=180,
        )

    assert result["expanded_material"]
    assert "仙侠宗门" in result["requirements_block"]
    assert result["selling_points"]


@pytest.mark.asyncio
async def test_chapter_context_package_contains_memory_sources():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="上下文测试", genre="都市奇幻", protagonist="林澈", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=3, title="第三章", brief="进入旧街"))
        session.add(Character(project_id=project.id, name="林澈", role="主角", state="持有铜钱"))
        session.add(Relation(project_id=project.id, source_name="林澈", target_name="许晚", relation_type="青梅"))
        session.add(Fact(project_id=project.id, chapter_no=2, fact_type="道具", content="铜钱会发光"))
        session.commit()
        persist_plot_arcs(session, project.id, [{"title": "旧街大故事", "chapter_start": 1, "chapter_end": 5}])
        persist_scene_cards(session, project.id, 3, [{"title": "旧街入口", "hook": "门后有光"}])

        package = await chapter_context_package(session, project.id, 3, "保持悬疑")

    assert package["chapter_no"] == 3
    assert package["active_arcs"][0]["title"] == "旧街大故事"
    assert package["scene_cards"][0]["title"] == "旧街入口"
    assert package["characters"][0]["name"] == "林澈"
    assert package["relations"][0]["relation_type"] == "青梅"
    assert "铜钱会发光" in package["ledger"]


@pytest.mark.asyncio
async def test_quality_check_includes_market_reference(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        save_snapshot(session, "seed", seeded_trend_items())
        project = WritingProject(title="重生旧街", genre="都市异能", requirements="重生 异能 爽点")
        session.add(project)
        session.commit()
        session.refresh(project)
        draft = Draft(project_id=project.id, chapter_no=1, title="归来", content="林澈重生回到旧街，觉醒异能。")
        session.add(draft)
        session.commit()
        session.refresh(draft)

        report = await quality_check(session, project.id, 1, draft.id)
        payload = safe_json_loads(report.report_json, {})

    assert "market_reference" in payload
    assert payload["market_reference"]["trend_fit_score"] > 0


@pytest.mark.asyncio
async def test_continuity_audit_reports_project_risks(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        save_snapshot(session, "seed", seeded_trend_items())
        project = WritingProject(title="审计测试", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(Draft(project_id=project.id, chapter_no=1, title="一", content="正文", summary="第一章", word_count=1000))
        session.add(Draft(project_id=project.id, chapter_no=3, title="三", content="正文", summary="", word_count=500))
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="道具", content="铜钱会发光"))
        session.add(Fact(project_id=project.id, chapter_no=2, fact_type="道具", content="铜钱会发光"))
        session.add(Fact(project_id=project.id, chapter_no=3, fact_type="道具", content="铜钱会发光"))
        session.add(Clue(project_id=project.id, introduced_chapter=1, content="许晚留下暗号", payoff_hint="地宫入口"))
        session.commit()

        audit = await continuity_audit(session, project.id)

    assert audit["project_id"] == project.id
    assert audit["chapters_audited"] == 2
    assert "local_checks" in audit
    assert audit["local_checks"]["open_clues"]
    assert audit["local_checks"]["logic_conflicts"]
    assert any("章节序号存在缺口" in item for item in audit["local_checks"]["risks"])
