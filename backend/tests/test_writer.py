import httpx
import re
from sqlmodel import Session, SQLModel, create_engine, select

import pytest

from backend.app.analyzer import persist_extractions
from backend.app.models import Character, ChapterPlan, Clue, Draft, Fact, PlotArc, QualityReport, Relation, SceneCard, WritingProject
from backend.app.trends import save_snapshot, seeded_trend_items
from backend.app.utils import safe_json_loads
from backend.app.writer import (
    _generate_segmented_draft,
    _ledger_context,
    _persist_complete_draft,
    _write_draft_segment,
    continue_writing,
    delete_chapter,
    delete_project,
    export_project_markdown,
    ensure_story_window,
    generate_story_architecture,
    chapter_context_package,
    continuity_audit,
    persist_plot_arcs,
    persist_scene_cards,
    plan_project_from_material,
    polish_project_material,
    project_memory,
    project_quality_debt,
    project_structure,
    quality_check,
    restore_draft_version,
    revise_chapter,
    save_manual_draft,
    save_manual_draft_only,
    text_similarity,
    update_chapter_plan,
)


def test_project_quality_debt_uses_latest_draft_report():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="质量债务")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=1, status="needs_revision"))
        session.add(ChapterPlan(project_id=project.id, chapter_no=3, status="written"))
        session.add(Draft(project_id=project.id, chapter_no=1, version=1, title="旧稿", content="旧", word_count=1))
        latest = Draft(project_id=project.id, chapter_no=1, version=2, title="新稿", content="新", word_count=1)
        unscored = Draft(project_id=project.id, chapter_no=2, version=1, title="未质检", content="正文", word_count=2)
        passed = Draft(project_id=project.id, chapter_no=3, version=1, title="通过", content="正文", word_count=2)
        session.add(latest)
        session.add(unscored)
        session.add(passed)
        session.commit()
        session.refresh(latest)
        session.refresh(passed)
        session.add(QualityReport(project_id=project.id, chapter_no=1, draft_id=latest.id, score=58, report_json='{"issues":["节奏松"],"suggestions":["压缩开场"]}'))
        session.add(QualityReport(project_id=project.id, chapter_no=3, draft_id=passed.id, score=86, report_json="{}"))
        session.commit()

        debt = project_quality_debt(session, project.id, threshold=70)

    assert debt["summary"]["chapter_count"] == 3
    assert debt["summary"]["passing_count"] == 1
    assert debt["summary"]["debt_count"] == 2
    assert debt["items"][0]["chapter_no"] in {1, 2}
    chapter_one = next(item for item in debt["items"] if item["chapter_no"] == 1)
    assert chapter_one["version"] == 2
    assert chapter_one["version_count"] == 2
    assert chapter_one["issues"] == ["节奏松"]


@pytest.mark.asyncio
async def test_restore_draft_version_creates_new_version_and_rebuilds_quality(monkeypatch):
    async def fake_extract(_session, _project, draft):
        return {"summary": draft.summary, "characters": [], "relations": [], "facts": [], "clues": []}

    async def fake_quality(_session, _project, _draft):
        return {"score": 88, "issues": [], "suggestions": [], "quality_mode": "test"}

    monkeypatch.setattr("backend.app.writer._extract_draft_memory_data", fake_extract)
    monkeypatch.setattr("backend.app.writer._quality_check_data", fake_quality)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="版本恢复")
        session.add(project)
        session.commit()
        session.refresh(project)
        source = Draft(project_id=project.id, chapter_no=7, title="原版", content="应当恢复的正文", summary="原摘要", word_count=8, version=1)
        session.add(source)
        session.add(Draft(project_id=project.id, chapter_no=7, title="改坏版", content="错误正文", summary="错误", word_count=4, version=2))
        session.commit()
        session.refresh(source)

        result = await restore_draft_version(session, project.id, 7, source.id)
        restored = session.get(Draft, result["draft"]["id"])

    assert restored.version == 3
    assert restored.content == "应当恢复的正文"
    assert safe_json_loads(restored.generation_json, {})["restored_from_draft_id"] == source.id
    assert result["report"]["score"] == 88


@pytest.mark.asyncio
async def test_revise_chapter_stops_when_target_is_reached(monkeypatch):
    calls = []

    async def fake_generate(session, project_id, chapter_no, rewrite=False, user_direction=""):
        calls.append(user_direction)
        draft = Draft(project_id=project_id, chapter_no=chapter_no, title="修订稿", content="完整修订正文", summary="摘要", word_count=8, version=2)
        session.add(draft)
        session.commit()
        session.refresh(draft)
        session.add(QualityReport(project_id=project_id, chapter_no=chapter_no, draft_id=draft.id, score=82, report_json='{"issues":[],"suggestions":[]}'))
        session.commit()
        return draft

    monkeypatch.setattr("backend.app.writer.generate_draft", fake_generate)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="自动修订")
        session.add(project)
        session.commit()
        session.refresh(project)
        initial = Draft(project_id=project.id, chapter_no=2, title="初稿", content="正文", summary="摘要", word_count=2, version=1)
        session.add(initial)
        session.commit()
        session.refresh(initial)
        session.add(QualityReport(project_id=project.id, chapter_no=2, draft_id=initial.id, score=61, report_json='{"issues":["动机弱"],"suggestions":["补足选择代价"]}'))
        session.commit()

        result = await revise_chapter(session, project.id, 2, target_score=78, max_rounds=3)

    assert len(calls) == 1
    assert "动机弱" in calls[0]
    assert result["initial_score"] == 61
    assert result["final_score"] == 82
    assert result["target_reached"] is True
    assert result["draft"]["version"] == 2


@pytest.mark.asyncio
async def test_segmented_draft_combines_halves_and_memory():
    first_text = "陆烬在前半章推进冲突。" * 180
    second_text = "苏晚照在后半章完成兑现。" * 180

    class FakeLLM:
        calls = 0

        async def chat(self, *args, **kwargs):
            self.calls += 1
            assert kwargs["stream"] is True
            if self.calls == 1:
                assert kwargs["max_output_tokens"] == 1400
                return first_text
            assert kwargs["max_output_tokens"] == 1700
            return second_text

        async def chat_json(self, _system, prompt, **kwargs):
            assert first_text in prompt
            assert second_text in prompt
            assert kwargs["max_output_tokens"] == 600
            assert kwargs["stream"] is True
            return {
                "title": "剥骨记债",
                "summary": "主角记下一笔因果债。",
                "relations": [{"source": "陆烬", "target": "苏晚照", "type": "决裂"}],
                "facts": [],
                "clues": [],
                "characters": [],
            }

    result = await _generate_segmented_draft(
        FakeLLM(),
        WritingProject(title="夺我仙骨后，我以因果炼诸天"),
        ChapterPlan(project_id=1, chapter_no=1, title="剥骨记债", brief="夺骨", detailed="觉醒"),
        1,
        "保持强钩子",
        "项目上下文",
        {"title": "兜底", "content": "兜底正文"},
    )

    assert result["title"] == "剥骨记债"
    assert result["content"] == f"{first_text}\n\n{second_text}"
    assert result["relations"][0]["type"] == "决裂"


def test_replacing_chapter_memory_removes_stale_extractions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="章节记忆替换")
        session.add(project)
        session.commit()
        session.refresh(project)
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=8,
            data={
                "characters": [{"name": "演示人物", "state": "错误状态"}],
                "relations": [{"source": "演示人物", "target": "虚构敌人", "type": "敌对"}],
                "facts": [{"type": "错误", "content": "演示道具出现"}],
                "clues": [{"content": "演示伏笔", "payoff_hint": "无"}],
            },
        )
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=8,
            replace_chapter=True,
            data={
                "characters": [{"name": "陆烬", "state": "查到义庄账页"}],
                "relations": [{"source": "陆烬", "target": "秦峥", "type": "协查"}],
                "facts": [{"type": "线索", "content": "青霄外务堂编号出现"}],
                "clues": [{"content": "韩照经手印", "payoff_hint": "追查材料链"}],
            },
        )
        characters = session.exec(select(Character).where(Character.project_id == project.id)).all()
        relations = session.exec(select(Relation).where(Relation.project_id == project.id)).all()
        facts = session.exec(select(Fact).where(Fact.project_id == project.id)).all()
        clues = session.exec(select(Clue).where(Clue.project_id == project.id)).all()

    assert [item.name for item in characters] == ["陆烬"]
    assert [(item.source_name, item.target_name) for item in relations] == [("陆烬", "秦峥")]
    assert [item.content for item in facts] == ["青霄外务堂编号出现"]
    assert [item.content for item in clues] == ["韩照经手印"]


def test_replacing_chapter_memory_replaces_character_state_snapshot():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="人物状态快照")
        session.add(project)
        session.commit()
        session.refresh(project)
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=7,
            data={"characters": [{"name": "陆烬", "state": "进入巡夜司"}]},
        )
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=8,
            data={"characters": [{"name": "陆烬", "state": "错误的章末状态"}]},
        )
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=8,
            replace_chapter=True,
            data={"characters": [{"name": "陆烬", "state": "查到韩照经手印"}]},
        )
        character = session.exec(
            select(Character).where(Character.project_id == project.id, Character.name == "陆烬")
        ).one()
        history = safe_json_loads(character.evidence_json, [])

    assert character.state == "查到韩照经手印"
    assert [(item["chapter"], item["state"]) for item in history] == [
        (7, "进入巡夜司"),
        (8, "查到韩照经手印"),
    ]


def test_character_aliases_are_canonicalized_in_extractions_and_relations():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="人物别名归一")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(
            Character(
                project_id=project.id,
                name="年轻脚夫",
                canonical_name="年轻脚夫",
                aliases_json='["活脚夫"]',
                first_seen="7",
                state="骨影消散",
            )
        )
        session.commit()
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=8,
            data={
                "characters": [{"name": "活脚夫", "state": "供出罗七"}],
                "relations": [
                    {
                        "source": "陆烬",
                        "target": "活脚夫",
                        "type": "施救者与证人",
                        "evidence": "陆烬稳住活脚夫骨债",
                    }
                ],
            },
        )
        characters = session.exec(select(Character).where(Character.project_id == project.id)).all()
        relation = session.exec(select(Relation).where(Relation.project_id == project.id)).one()

    assert [item.name for item in characters] == ["年轻脚夫"]
    assert characters[0].state == "供出罗七"
    assert relation.target_name == "年轻脚夫"


@pytest.mark.asyncio
async def test_draft_segment_rejects_repeated_short_output():
    class ShortLLM:
        calls = 0

        async def chat(self, *args, **kwargs):
            self.calls += 1
            return "只有一句。"

    llm = ShortLLM()
    with pytest.raises(RuntimeError, match="refusing to save a partial chapter"):
        await _write_draft_segment(
            llm,
            "写正文",
            max_output_tokens=200,
            min_chars=100,
            max_attempts=2,
        )
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_draft_segment_continues_useful_partial_output():
    first = "前段冲突持续升级。" * 12
    second = "后段完成转折并留下钩子。" * 12

    class PartialLLM:
        calls = 0

        async def chat(self, _system, prompt, **kwargs):
            self.calls += 1
            assert "temperature" not in kwargs
            if self.calls == 1:
                return first
            assert first in prompt
            assert "只输出新增正文" in prompt
            return second

    llm = PartialLLM()
    result = await _write_draft_segment(
        llm,
        "写正文",
        max_output_tokens=300,
        min_chars=180,
    )

    assert result == f"{first}\n\n{second}"
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_draft_segment_retries_transient_relay_error(monkeypatch):
    complete = "陆烬继续推进冲突并完成本段。" * 20
    request = httpx.Request("POST", "https://relay.example/v1/chat/completions")

    class FlakyLLM:
        calls = 0

        async def chat(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                response = httpx.Response(424, request=request)
                raise httpx.HTTPStatusError("failed dependency", request=request, response=response)
            return complete

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("backend.app.writer.asyncio.sleep", no_sleep)
    llm = FlakyLLM()
    result = await _write_draft_segment(
        llm,
        "写正文",
        max_output_tokens=300,
        min_chars=100,
    )

    assert result == complete
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_continue_writing_reuses_existing_chapter_plan(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    async def unexpected_plan(*args, **kwargs):
        raise AssertionError("existing plan should be reused")

    async def fake_draft(session, project_id, chapter_no, rewrite, user_direction):
        return Draft(
            project_id=project_id,
            chapter_no=chapter_no,
            title="已有章纲",
            content="正文",
            word_count=2,
        )

    monkeypatch.setattr("backend.app.writer.generate_chapter_plan", unexpected_plan)
    monkeypatch.setattr("backend.app.writer.generate_draft", fake_draft)
    with Session(engine) as session:
        project = WritingProject(title="断点续写")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=16, title="已有章纲"))
        session.commit()
        drafts = await continue_writing(session, project.id, 16, 1, "继续")

    assert drafts[0].chapter_no == 16


def test_delete_empty_chapter():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="测试")
        session.add(project)
        session.commit()
        session.refresh(project)
        result = delete_chapter(session, project.id, 1)
    assert result and all(value == 0 for value in result.values())


def test_complete_draft_transaction_rolls_back_everything(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def fail_after_memory_write(session, **kwargs):
        session.add(
            Fact(
                project_id=kwargs["project_id"],
                chapter_no=kwargs["chapter_no"],
                content="不应保留的事实",
            )
        )
        session.flush()
        raise RuntimeError("memory write failed")

    monkeypatch.setattr("backend.app.writer.persist_extractions", fail_after_memory_write)
    with Session(engine) as session:
        project = WritingProject(title="事务测试")
        session.add(project)
        session.commit()
        session.refresh(project)
        draft = Draft(project_id=project.id, chapter_no=1, title="第一章", content="正文", word_count=2)

        with pytest.raises(RuntimeError, match="memory write failed"):
            _persist_complete_draft(
                session,
                draft=draft,
                extraction_data={"facts": [{"content": "事实"}]},
                quality_data={"score": 80},
                replace_chapter=False,
            )

        assert session.exec(select(Draft).where(Draft.project_id == project.id)).all() == []
        assert session.exec(select(Fact).where(Fact.project_id == project.id)).all() == []
        assert session.exec(select(QualityReport).where(QualityReport.project_id == project.id)).all() == []


def test_fact_supersession_and_clue_resolution_are_reversible_on_delete():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="状态机测试")
        session.add(project)
        session.commit()
        session.refresh(project)
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=1,
            data={
                "facts": [{"type": "状态", "content": "林澈仍被困在旧街"}],
                "clues": [{"content": "铜钱背面藏着地宫坐标", "payoff_hint": "找到地宫"}],
            },
        )
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=5,
            data={
                "facts": [
                    {
                        "type": "状态",
                        "content": "林澈已经离开旧街",
                        "supersedes": ["林澈仍被困在旧街"],
                    }
                ],
                "clues": [
                    {
                        "content": "林澈按坐标找到地宫",
                        "action": "resolved",
                        "matches": "铜钱背面藏着地宫坐标",
                    }
                ],
            },
        )
        facts = session.exec(select(Fact).where(Fact.project_id == project.id).order_by(Fact.chapter_no)).all()
        clue = session.exec(select(Clue).where(Clue.project_id == project.id)).one()
        assert [(fact.content, fact.status, fact.valid_to_chapter) for fact in facts] == [
            ("林澈仍被困在旧街", "superseded", 4),
            ("林澈已经离开旧街", "active", None),
        ]
        assert clue.status == "resolved"
        assert clue.resolved_chapter == 5

        result = delete_chapter(session, project.id, 5)
        remaining = session.exec(select(Fact).where(Fact.project_id == project.id)).one()
        reopened = session.exec(select(Clue).where(Clue.project_id == project.id)).one()

    assert result["facts"] == 1
    assert result["facts_reactivated"] == 1
    assert result["clues_reopened"] == 1
    assert remaining.status == "active"
    assert remaining.valid_to_chapter is None
    assert reopened.status == "open"
    assert reopened.resolved_chapter is None


def test_ledger_balances_old_and_recent_clues_and_ignores_inactive_facts():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="长篇账本")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(Fact(project_id=project.id, chapter_no=1, content="有效规则", status="active"))
        session.add(Fact(project_id=project.id, chapter_no=2, content="已经失效", status="superseded"))
        for chapter_no in range(1, 31):
            session.add(
                Clue(
                    project_id=project.id,
                    introduced_chapter=chapter_no,
                    content=f"伏笔-{chapter_no}",
                    payoff_hint=f"回收-{chapter_no}",
                )
            )
        session.commit()
        ledger = _ledger_context(session, project.id, before_chapter=31)

    assert "有效规则" in ledger
    assert "已经失效" not in ledger
    assert "伏笔-1 " in ledger
    assert "伏笔-30 " in ledger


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
    assert project.target_chapters == 200
    assert safe_json_loads(project.planning_json, {})["target_chapters"] == 200
    assert project.bible
    assert project.protagonist == "林澈"
    assert any(character.name == "林澈" and character.role == "主角" for character in characters)
    assert structure["arcs"]


@pytest.mark.asyncio
async def test_story_architecture_covers_650_chapters_in_bounded_batches():
    class FakeLLM:
        calls = 0

        async def chat_json(self, _system, prompt, **_kwargs):
            self.calls += 1
            indexes = [int(value) for value in re.findall(r'"volume_index":\s*(\d+)', prompt.split("本批范围：", 1)[-1])]
            return {
                "volumes": [
                    {
                        "volume_index": index,
                        "title": f"卷{index}",
                        "chapter_start": 999,
                        "chapter_end": 1000,
                        "goal": f"目标{index}",
                        "conflict": f"冲突{index}",
                        "payoff": f"兑现{index}",
                        "major_stories": [
                            {"title": f"卷{index}故事{story}", "goal": "推进", "conflict": "受阻", "payoff": "完成"}
                            for story in range(1, 4)
                        ],
                    }
                    for index in indexes
                ]
            }

    llm = FakeLLM()
    project = WritingProject(
        id=1,
        title="长篇边界",
        protagonist="陆烬",
        target_words=2_000_000,
        target_chapters=650,
    )
    arcs = await generate_story_architecture(
        llm,
        project,
        seed={"bible": "圣经", "outline": "大纲"},
        target_chapters=650,
        style="",
        trend="",
        preset="",
    )

    volumes = [item for item in arcs if item["arc_type"] == "volume"]
    majors = [item for item in arcs if item["arc_type"] == "major"]
    assert llm.calls == 5
    assert len(volumes) == 13
    assert len(majors) == 39
    assert volumes[0]["chapter_start"] == 1
    assert volumes[-1]["chapter_end"] == 650
    assert all(item["generation_source"] == "api" for item in arcs)
    for volume in volumes:
        children = [item for item in majors if item["parent_title"] == volume["title"]]
        covered = [chapter for item in children for chapter in range(item["chapter_start"], item["chapter_end"] + 1)]
        assert covered == list(range(volume["chapter_start"], volume["chapter_end"] + 1))


@pytest.mark.asyncio
async def test_story_window_is_contiguous_and_not_generated_twice():
    class FakeLLM:
        calls = 0

        async def chat_json(self, *_args, **_kwargs):
            self.calls += 1
            return {
                "small_stories": [
                    {"title": f"小故事{index}", "goal": "目标", "conflict": "冲突", "turn": "转折", "payoff": "兑现"}
                    for index in range(1, 6)
                ]
            }

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    llm = FakeLLM()
    with Session(engine) as session:
        project = WritingProject(title="窗口测试", target_chapters=120, plan_version=2)
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(
            PlotArc(
                project_id=project.id,
                arc_type="major",
                title="第一大故事",
                chapter_start=1,
                chapter_end=50,
                order_index=1,
            )
        )
        session.commit()

        await ensure_story_window(session, llm, project, 17)
        await ensure_story_window(session, llm, project, 17)
        stories = session.exec(
            select(PlotArc)
            .where(PlotArc.project_id == project.id, PlotArc.arc_type == "small")
            .order_by(PlotArc.chapter_start)
        ).all()

    covered = [chapter for item in stories for chapter in range(item.chapter_start, item.chapter_end + 1)]
    assert llm.calls == 1
    assert covered == list(range(1, 25))
    assert all(item.parent_title == "第一大故事" for item in stories)


def test_low_quality_draft_marks_plan_and_scenes_for_revision():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="质量门禁")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=1, title="第一章"))
        session.add(SceneCard(project_id=project.id, chapter_no=1, scene_index=1, title="开场"))
        session.commit()

        draft = _persist_complete_draft(
            session,
            draft=Draft(project_id=project.id, chapter_no=1, title="第一章", content="正文", word_count=2),
            extraction_data={"facts": []},
            quality_data={"score": 62, "issues": ["冲突不足"]},
            replace_chapter=False,
        )
        plan = session.exec(select(ChapterPlan).where(ChapterPlan.project_id == project.id)).one()
        scene = session.exec(select(SceneCard).where(SceneCard.project_id == project.id)).one()

    assert draft.id is not None
    assert plan.status == "needs_revision"
    assert scene.status == "needs_revision"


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
async def test_chapter_context_package_contains_memory_sources(monkeypatch):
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

        async def unexpected_reference_search(*args, **kwargs):
            raise AssertionError("a project without a reference book must not search uploaded books")

        monkeypatch.setattr("backend.app.writer.MemoryIndex.search", unexpected_reference_search)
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
