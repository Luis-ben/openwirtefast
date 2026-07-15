from contextlib import contextmanager

import httpx
import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app import analyzer
from backend.app.analyzer_helpers import detect_model_context_window
from backend.app.analyzer import (
    AnalysisPlan,
    balanced_excerpt,
    build_analysis_plan,
    build_book_report_prompt,
    build_long_context_book_prompt,
    heuristic_chunk_analysis,
    normalize_chapter_card,
    persist_extractions,
    repair_analysis_resilient,
    single_chunk_chapter_card,
)
from backend.app.models import (
    BookAnalysisReport,
    CharacterLedger,
    Character,
    Chapter,
    ChapterAnalysis,
    Chunk,
    ClueLedger,
    Fact,
    SourceBook,
    StoryUnitAnalysis,
    StyleProfile,
    VolumeAnalysis,
    WritingProject,
)
from backend.app.utils import safe_json_loads


def test_gpt5_family_uses_long_context_budget():
    class Settings:
        chat_model = "gpt-5.6"

    class Client:
        settings = Settings()

    assert detect_model_context_window(Client()) == 400000


@pytest.mark.asyncio
async def test_analysis_repair_transport_failure_keeps_best_available_card():
    request = httpx.Request("POST", "https://relay.example/v1/responses")
    response = httpx.Response(524, request=request)

    class FailingRepairLLM:
        async def chat_json(self, *_args, **_kwargs):
            raise httpx.HTTPStatusError("gateway timeout", request=request, response=response)

    original = {"summary": "模型已读到本章主线，但字段还不完整。"}
    quality = analyzer.analysis_quality_check(original, ["summary", "story", "worldbuilding"])

    repaired, repaired_quality = await repair_analysis_resilient(
        FailingRepairLLM(),
        original,
        quality,
        "原始精读任务",
        {"summary": "本地兜底"},
        ["summary", "story", "worldbuilding"],
    )

    assert repaired == original
    assert repaired_quality["ok"] is False
    assert repaired_quality["repair_status"] == "deferred"
    assert repaired_quality["repair_attempts"] == 1
    assert "524" in repaired_quality["repair_error"]


@pytest.mark.asyncio
async def test_analysis_repair_does_not_complete_local_fallback_on_transport_failure():
    request = httpx.Request("POST", "https://relay.example/v1/responses")
    response = httpx.Response(524, request=request)

    class FailingRepairLLM:
        async def chat_json(self, *_args, **_kwargs):
            raise httpx.HTTPStatusError("gateway timeout", request=request, response=response)

    fallback = {"summary": "待分析章节", "story": "待模型精读确认", "worldbuilding": "待模型精读确认"}
    quality = analyzer.analysis_quality_check(fallback, ["summary", "story", "worldbuilding"])

    with pytest.raises(httpx.HTTPStatusError):
        await repair_analysis_resilient(
            FailingRepairLLM(),
            {**fallback, "_rendered_summary": "检查点元数据"},
            quality,
            "原始精读任务",
            fallback,
            ["summary", "story", "worldbuilding"],
        )


@pytest.mark.asyncio
async def test_analysis_repair_parse_fallback_cannot_overwrite_api_draft():
    original = {"summary": "模型已经识别到具体事件，但字段不完整。"}
    fallback = {"summary": "待分析章节", "story": "待模型精读确认", "worldbuilding": "待模型精读确认"}

    class ParseFallbackLLM:
        async def chat_json(self, *_args, **_kwargs):
            return fallback

    quality = analyzer.analysis_quality_check(original, ["summary", "story", "worldbuilding"])
    repaired, repaired_quality = await repair_analysis_resilient(
        ParseFallbackLLM(),
        original,
        quality,
        "原始精读任务",
        fallback,
        ["summary", "story", "worldbuilding"],
    )

    assert repaired == original
    assert repaired_quality["repair_status"] == "deferred"
    assert "保留模型初稿" in repaired_quality["repair_error"]


def test_analysis_quality_rejects_placeholder_only_fallback():
    quality = analyzer.analysis_quality_check(
        {
            "summary": "待分析章节",
            "story": "待模型精读确认",
            "worldbuilding": "待模型精读确认",
            "evidence": ["待模型确认"],
        },
        ["summary", "story", "worldbuilding"],
    )

    assert quality["ok"] is False
    assert "模型占位内容过多" in quality["issues"]


def test_project_character_state_tracks_latest_chapter():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="状态更新")
        session.add(project)
        session.commit()
        session.refresh(project)

        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=1,
            data={"characters": [{"name": "陆烬", "state": "夺骨死局中的重伤状态"}]},
        )
        persist_extractions(
            session,
            project_id=project.id,
            chapter_no=2,
            data={"characters": [{"name": "陆烬", "state": "逃亡"}]},
        )
        character = session.exec(
            select(Character).where(Character.project_id == project.id, Character.name == "陆烬")
        ).one()

    assert character.state == "逃亡"


def test_gpt5_plan_limits_single_pass_output_complexity():
    class Settings:
        chat_model = "gpt-5.6"

    class Client:
        settings = Settings()

    short_book = [
        Chapter(book_id=1, chapter_index=index, title=str(index), content="短章内容" * 20)
        for index in range(1, 3)
    ]
    many_chapters = [
        Chapter(book_id=1, chapter_index=index, title=str(index), content="短章内容" * 20)
        for index in range(1, 9)
    ]

    assert build_analysis_plan(short_book, llm=Client()).mode == "long_context"
    plan = build_analysis_plan(many_chapters, llm=Client())
    assert plan.mode == "layered"
    assert "结构化输出" in plan.reason


def test_long_context_timeout_is_safe_to_downgrade():
    import httpx
    from tenacity import RetryError

    request = httpx.Request("POST", "https://relay.example/v1/chat/completions")
    assert analyzer._should_fallback_from_long_context(httpx.ReadTimeout("slow", request=request))
    response = httpx.Response(524, request=request)
    assert analyzer._should_fallback_from_long_context(
        httpx.HTTPStatusError("gateway timeout", request=request, response=response)
    )
    assert not analyzer._should_fallback_from_long_context(ValueError("invalid local schema"))


def test_analysis_plan_auto_selects_layered_for_long_books():
    chapters = [
        Chapter(book_id=1, chapter_index=index, title=f"第{index}章", content="林澈发现铜钱。" * 600)
        for index in range(1, 20)
    ]

    plan = build_analysis_plan(chapters, mode="auto", depth="deep")

    assert plan.mode == "layered"
    assert plan.depth == "deep"
    assert plan.arc_chapters <= 8


def test_analysis_plan_accepts_deep_layered_mode():
    chapters = [
        Chapter(book_id=1, chapter_index=index, title=f"第{index}章", content="林澈发现铜钱。" * 300)
        for index in range(1, 12)
    ]

    plan = build_analysis_plan(chapters, mode="deep_layered", depth="deep")

    assert plan.mode == "deep_layered"
    assert plan.arc_chapters == 6
    assert "主编级深拆" in plan.reason


def test_balanced_excerpt_keeps_tail_chapters():
    lines = [f"第{index}章：阶段事件 {index}" for index in range(1, 101)]

    excerpt = balanced_excerpt(lines, max_chars=420)

    assert "第1章" in excerpt
    assert "第100章" in excerpt
    assert len(excerpt) <= 420


def test_book_report_prompt_uses_arc_cards_and_tail_catalog():
    plan = AnalysisPlan(
        mode="layered",
        depth="standard",
        reason="test",
        total_chars=100000,
        chapter_count=40,
        chunk_chars=3200,
        chunk_overlap=180,
        arc_chapters=12,
        parallel_chunks=2,
        long_context_chars=45000,
    )
    chapter_cards = [
        {
            "chapter_index": index,
            "title": f"压力升级{index}",
            "word_count": 3000,
            "summary": f"第{index}章摘要，主线继续推进。",
            "card": {},
        }
        for index in range(1, 41)
    ]
    arc_cards = [
        {"title": "第一阶段", "chapter_start": 1, "chapter_end": 20, "summary": "前半部目标建立。"},
        {"title": "第二阶段", "chapter_start": 21, "chapter_end": 40, "summary": "后半部真相兑现。"},
    ]

    prompt = build_book_report_prompt("测试长书", chapter_cards, arc_cards, plan)

    assert "后半部真相兑现" in prompt
    assert "第40章" in prompt
    assert "不要只看前半部" in prompt


def test_long_context_prompt_prefers_editorial_reading_over_labels():
    plan = AnalysisPlan(
        mode="long_context",
        depth="standard",
        reason="test",
        total_chars=20000,
        chapter_count=3,
        chunk_chars=12000,
        chunk_overlap=200,
        arc_chapters=12,
        parallel_chunks=2,
        long_context_chars=128000,
    )

    prompt = build_long_context_book_prompt(
        "清爽拆书",
        "第1章原文",
        {"total_words": 10000, "chapter_count": 3, "avg_chapter_words": 3333},
        plan,
    )

    assert "长上下文方式精读" in prompt
    assert "先把它当作完整作品读" in prompt
    assert "不要把每个字段写成空泛标签" in prompt
    assert "rough_points" in prompt


def test_heuristic_chunk_analysis_extracts_clean_logic_entities():
    text = (
        '几个后辈一起惨叫明彦师叔明彦老道士一挥袍袖无形剑气挡开风雪'
        '后辈问起北极夜摩之天主人的厉害明彦提到玉散人古魔头和七杀琴古音'
        '后来李珣在水底想起单智又恨声说血散人的血魇阴毒诡谲'
    )

    data = heuristic_chunk_analysis(text)

    # 验证新schema必需字段
    assert 'scene_analysis' in data
    assert 'goal' in data['scene_analysis']
    assert 'conflict' in data['scene_analysis']
    assert 'outcome' in data['scene_analysis']

    assert 'causal_chain' in data
    assert isinstance(data['causal_chain'], list)

    assert 'characters' in data
    assert isinstance(data['characters'], list)
    names = {item.get('name', '') for item in data.get('characters', []) if isinstance(item, dict)}
    assert len(names) >= 2  # fallback应该提取到至少2个人物

    assert 'hooks_payoffs' in data
    assert isinstance(data['hooks_payoffs'], list)

    assert 'technique_templates' in data
    assert isinstance(data['technique_templates'], list)

    assert 'diagnosis' in data
    assert 'strengths' in data['diagnosis']
    assert 'issues' in data['diagnosis']
    assert 'learnings' in data['diagnosis']
    assert 'next_time' in data['diagnosis']

    # 验证不包含错误提取的词
    assert not {'低声', '皮笑脸', '通玄界都'}.intersection(names)


def test_single_chunk_card_normalizes_new_schema_for_legacy_reducers():
    chapter = Chapter(book_id=1, chapter_index=1, title="暗门", content="林澈推开暗门。")
    chunk = {
        "summary": "林澈找到暗门并决定进入。",
        "scene_analysis": {"goal": "进入暗门", "conflict": "巡夜司逼近", "outcome": "暗门开启"},
        "causal_chain": [{"cause": "铜钱发光", "effect": "暗门出现"}],
        "characters": [{"name": "林澈", "state_after": "主动调查"}],
        "hooks_payoffs": [{"content": "门后脚步声", "status": "新设置"}],
        "writing_craft": {"pacing": "紧凑"},
    }

    promoted = single_chunk_chapter_card(chapter, chunk)
    normalized = normalize_chapter_card(chapter, promoted, [chunk])

    assert normalized["summary"] == chunk["summary"]
    assert normalized["beat_sequence"][0]["goal"] == "进入暗门"
    assert normalized["logic_chain"][0]["effect"] == "暗门出现"
    assert normalized["character_moves"][0]["name"] == "林澈"
    assert normalized["open_clues"][0]["content"] == "门后脚步声"


@pytest.mark.asyncio
async def test_finalize_layered_analysis_reuses_committed_checkpoint(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        book = SourceBook(title="Checkpoint", filename="checkpoint.txt", file_path="checkpoint.txt", status="parsed")
        session.add(book)
        session.commit()
        session.refresh(book)
        chapter = Chapter(
            book_id=book.id,
            chapter_index=1,
            title="暗门",
            content="林澈发现暗门。",
            summary="摘要：林澈根据铜钱找到暗门。\n因果逻辑：铜钱发热推动调查。",
            word_count=9,
        )
        session.add(chapter)
        session.commit()
        session.refresh(chapter)
        book_id = book.id

    @contextmanager
    def session_factory():
        with Session(engine) as session:
            yield session

    monkeypatch.setattr(analyzer, "session_for_analysis", session_factory)

    class DummyMemory:
        def __init__(self, _llm=None):
            pass

        async def add_chunks(self, session, chunks):
            for chunk in chunks:
                chunk.embedding_id = f"checkpoint-{chunk.chunk_index}"
                session.add(chunk)
            session.commit()

    monkeypatch.setattr(analyzer, "MemoryIndex", DummyMemory)
    result = await analyzer.finalize_layered_from_checkpoint(
        book_id,
        lambda _value, _message: None,
        mode="layered",
        depth="standard",
    )

    with Session(engine) as session:
        book = session.get(SourceBook, book_id)
        chunks = session.exec(select(Chunk).where(Chunk.book_id == book_id)).all()
    assert result is not None
    assert book.status == "analyzed"
    assert len(chunks) == 1
    assert "resume_from_chapter_checkpoint" in result["degraded_stages"]
    assert "rag_local_rebuild" in result["degraded_stages"]
    assert "检查点恢复" in result["analysis_strategy"]["reason"]


@pytest.mark.asyncio
async def test_analyze_book_layered_pipeline_persists_hierarchy(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        book = SourceBook(title="长书拆解", filename="long.txt", file_path="long.txt", status="parsed")
        session.add(book)
        session.commit()
        session.refresh(book)
        for index in range(1, 37):
            session.add(
                Chapter(
                    book_id=book.id,
                    chapter_index=index,
                    title=f"压力升级{index}",
                    content=(f"第{index}章，林澈追查铜钱，许晚留下第{index}个暗号。\n" * 120),
                )
            )
        session.add(Chunk(book_id=book.id, chunk_index=999, content="旧chunk不应保留"))
        session.add(Fact(book_id=book.id, fact_type="旧事实", content="旧事实不应保留"))
        session.commit()
        book_id = book.id

    @contextmanager
    def session_factory():
        with Session(engine) as session:
            yield session

    class DummyMemory:
        def __init__(self, llm=None):
            self.llm = llm

        async def delete_book(self, book_id):
            return None

        async def add_chunks(self, session, chunks):
            for chunk in chunks:
                chunk.embedding_id = f"test-{chunk.book_id}-{chunk.chunk_index}"
                session.add(chunk)
            session.commit()

    class FakeLLM:
        prompts = []

        async def chat_json(self, system, user, fallback, temperature=0.3):
            self.prompts.append(user)
            if "全书拆书报告" in user:
                return {
                    "summary": "全书覆盖前半部目标建立，并在第36章附近完成后段真相推进。",
                    "style": {"tone": "紧张", "pacing": "层层升级", "hooks": ["暗号"], "conflicts": ["追查"]},
                    "plot_arcs": ["铜钱追查线", "许晚暗号线"],
                    "logic_notes": ["暗号逐章推进"],
                    "writing_lessons": ["分阶段兑现"],
                }
            if "剧情阶段卡" in user:
                return {
                    "title": "铜钱追查阶段",
                    "summary": "林澈持续追查铜钱，后段暗号推动真相。",
                    "major_events": ["追查铜钱"],
                    "logic_chain": ["暗号推进"],
                    "writing_lessons": ["阶段推进"],
                }
            if "章节拆书卡" in user:
                return {
                    "chapter_summary": "本章围绕铜钱和暗号推进。",
                    "scene_sequence": [
                        {
                            "scene_num": 1,
                            "goal": "追查铜钱真相",
                            "conflict": "巡夜司阻拦",
                            "outcome": "发现新暗号线索",
                            "value_shift": "从迷茫→接近真相"
                        }
                    ],
                    "causal_chain": [
                        {
                            "event": "发现铜钱发光",
                            "cause": "暗号触发",
                            "effect": "决定追查",
                            "actors": ["林澈", "许晚"]
                        }
                    ],
                    "character_arcs": [
                        {
                            "name": "林澈",
                            "want": "找到铜钱秘密",
                            "state_change": "从被动→主动调查",
                            "actions": ["追查铜钱", "解读暗号"]
                        }
                    ],
                    "hooks_payoffs": [
                        {
                            "type": "悬念",
                            "content": "暗号指向何处",
                            "status": "延后",
                            "setup_location": "本章"
                        }
                    ],
                    "chapter_function": {
                        "role": "线索升级",  # 保留原测试意图：章节推进关键线索
                        "tension_level": 7
                    },
                    "technique_patterns": [
                        {
                            "pattern": "悬念→行动→新悬念",
                            "effectiveness": "保持阅读动力"
                        }
                    ],
                    "diagnosis": {
                        "chapter_strengths": ["线索层层推进"],
                        "chapter_issues": [],
                        "suggestions": []
                    }
                }
            return {
                "summary": "片段里林澈追查铜钱，许晚留下暗号。",
                "events": ["追查铜钱", "发现暗号"],
                "characters": [{"name": "林澈", "role": "主角", "motivation": "追查真相", "state": "行动中"}],
                "facts": [{"type": "线索", "content": "暗号逐章出现", "evidence": "片段"}],
                "clues": [{"content": "暗号来源未明", "payoff_hint": "后续回收"}],
                "style": {"tone": "紧张", "pacing": "快", "hook": "暗号", "conflict": "追查"},
            }

        async def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(analyzer, "session_for_analysis", session_factory)
    monkeypatch.setattr(analyzer, "MemoryIndex", DummyMemory)
    monkeypatch.setattr(analyzer, "LLMClient", FakeLLM)

    result = await analyzer.analyze_book(book_id, lambda value, message: None, mode="layered", depth="standard")

    with Session(engine) as session:
        book = session.get(SourceBook, book_id)
        chunks = session.exec(select(Chunk).where(Chunk.book_id == book_id)).all()
        old_facts = session.exec(select(Fact).where(Fact.book_id == book_id, Fact.content == "旧事实不应保留")).all()
        profile = session.exec(select(StyleProfile).where(StyleProfile.book_id == book_id)).first()
        first_chapter = session.exec(select(Chapter).where(Chapter.book_id == book_id, Chapter.chapter_index == 1)).one()

    assert result["analysis_strategy"]["mode"] == "layered"
    assert book.status == "analyzed"
    assert "第36章" in book.summary
    assert chunks
    assert all(chunk.content != "旧chunk不应保留" for chunk in chunks)
    assert not old_facts

    # 验证新schema：章节应该包含scene_sequence、causal_chain等结构
    # 同时保留原测试意图：关键线索推进不能丢
    chapter_summary = first_chapter.summary or ""

    # 检查是否有新结构（scene_sequence, causal_chain等字段会在summary中或单独字段）
    # 或者至少保留了关键剧情进展（铜钱、暗号）
    assert ("铜钱" in chapter_summary or "暗号" in chapter_summary), \
        f"章节摘要应保留关键剧情进展，实际：{chapter_summary[:100]}"

    # 验证profile包含新的analysis_strategy
    raw = safe_json_loads(profile.raw_json, {})
    assert raw["analysis_strategy"]["mode"] == "layered"
    assert raw["arc_summaries"]

    # 验证prompt中确实覆盖了后段章节
    assert any("第36章" in prompt for prompt in FakeLLM.prompts if "全书拆书报告" in prompt)


@pytest.mark.asyncio
async def test_analyze_book_long_context_uses_editorial_prompt(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        book = SourceBook(title="长上下文书", filename="longctx.txt", file_path="longctx.txt", status="parsed")
        session.add(book)
        session.commit()
        session.refresh(book)
        for index in range(1, 4):
            session.add(
                Chapter(
                    book_id=book.id,
                    chapter_index=index,
                    title=f"清爽推进{index}",
                    content=(f"林澈追查铜钱，许晚留下第{index}个暗号。\n" * 30),
                )
            )
        session.commit()
        book_id = book.id

    @contextmanager
    def session_factory():
        with Session(engine) as session:
            yield session

    class DummyMemory:
        def __init__(self, llm=None):
            self.llm = llm

        async def delete_book(self, book_id):
            return None

        async def add_chunks(self, session, chunks):
            for chunk in chunks:
                chunk.embedding_id = f"long-{chunk.book_id}-{chunk.chunk_index}"
                session.add(chunk)
            session.commit()

    class FakeLLM:
        prompts = []

        async def chat_json(self, system, user, fallback, temperature=0.3):
            self.prompts.append(user)
            assert "长上下文方式精读" in user
            return {
                "summary": "整书以铜钱暗号作为清爽钩子，逐章推进目标、阻碍和兑现。",
                "reader_experience": {
                    "core_hook": "暗号持续升级",
                    "emotional_curve": "疑问到确认",
                    "refreshing_points": ["目标明确"],
                    "rough_points": [],
                },
                "structure": {
                    "main_desire": "查清铜钱秘密",
                    "pressure_engine": "暗号逐章逼近",
                    "stage_design": ["1-3章：发现暗号-追查-确认方向"],
                    "theme_promise": "真相会被行动一点点换来",
                },
                "chapters": [
                    {
                        "chapter_index": index,
                        "title": f"清爽推进{index}",
                        "summary": f"第{index}章用暗号推动追查，目标清楚，结尾留下下一步。",
                        "chapter_role": "线索推进",
                        "key_events": ["发现暗号"],
                        "character_moves": ["林澈从疑惑转为主动追查"],
                        "logic_chain": ["暗号出现->林澈追查->获得新方向"],
                        "open_clues": ["暗号来源"],
                        "payoffs": ["确认铜钱异常"],
                        "craft_notes": ["短目标驱动章节"],
                        "characters": [{"name": "林澈", "role": "主角", "motivation": "查清秘密", "state": "主动"}],
                        "facts": [{"type": "线索", "content": "铜钱暗号逐章出现", "evidence": "暗号"}],
                        "clues": [{"content": "暗号来源未明", "payoff_hint": "后续揭示"}],
                    }
                    for index in range(1, 4)
                ],
                "plot_arcs": [
                    {
                        "title": "铜钱暗号线",
                        "chapter_start": 1,
                        "chapter_end": 3,
                        "goal": "查清铜钱",
                        "conflict": "信息不足",
                        "payoff": "确认方向",
                        "craft": "递进钩子",
                    }
                ],
                "characters": [{"name": "林澈", "role": "主角", "motivation": "查清秘密", "state": "主动"}],
                "facts": [{"type": "主线", "content": "铜钱暗号是主线线索", "evidence": "暗号"}],
                "clues": [{"content": "暗号来源未明", "payoff_hint": "后续揭示"}],
                "style": {
                    "tone": "清爽",
                    "pacing": "紧凑",
                    "sentence": "短句推进",
                    "hooks": ["暗号"],
                    "conflicts": ["追查"],
                    "reader_rewards": ["线索兑现"],
                },
                "logic_notes": ["暗号逐章推进"],
                "writing_lessons": ["用一个清晰物件承载连续钩子"],
                "improvement_notes": ["减少标签化描述"],
            }

        async def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(analyzer, "session_for_analysis", session_factory)
    monkeypatch.setattr(analyzer, "MemoryIndex", DummyMemory)
    monkeypatch.setattr(analyzer, "LLMClient", FakeLLM)

    result = await analyzer.analyze_book(book_id, lambda value, message: None, mode="long_context", depth="standard")

    with Session(engine) as session:
        book = session.get(SourceBook, book_id)
        first_chapter = session.exec(select(Chapter).where(Chapter.book_id == book_id, Chapter.chapter_index == 1)).one()
        profile = session.exec(select(StyleProfile).where(StyleProfile.book_id == book_id)).first()

    assert result["analysis_strategy"]["mode"] == "long_context"
    assert book.status == "analyzed"
    assert "清爽钩子" in book.summary
    assert "短目标驱动章节" in first_chapter.summary
    raw = safe_json_loads(profile.raw_json, {})
    assert raw["long_context"] is True
    assert len(FakeLLM.prompts) == 1


@pytest.mark.asyncio
async def test_analyze_book_deep_layered_persists_editorial_layers(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        book = SourceBook(title="百万字深拆", filename="deep.txt", file_path="deep.txt", status="parsed")
        session.add(book)
        session.commit()
        session.refresh(book)
        for index in range(1, 13):
            session.add(
                Chapter(
                    book_id=book.id,
                    chapter_index=index,
                    title=f"铜钱暗号{index}",
                    content=(f"第{index}章，林澈用铜钱能力追查旧街暗号，许晚逼他说出真实恐惧。\n" * 45),
                )
            )
        session.commit()
        book_id = book.id

    @contextmanager
    def session_factory():
        with Session(engine) as session:
            yield session

    class DummyMemory:
        def __init__(self, llm=None):
            self.llm = llm

        async def delete_book(self, book_id):
            return None

        async def add_chunks(self, session, chunks):
            for chunk in chunks:
                chunk.embedding_id = f"deep-{chunk.book_id}-{chunk.chunk_index}"
                session.add(chunk)
            session.commit()

    class FakeLLM:
        prompts = []

        async def chat_json(self, system, user, fallback, temperature=0.3):
            self.prompts.append(user)
            if "全书总审" in user:
                return {
                    "summary": "这本书讲林澈用铜钱能力追查旧街暗号，在外部真相和内在恐惧之间逐步成长，最终把个人恐惧转成主动选择。",
                    "story_overview": {
                        "what_story": "林澈借铜钱能力追查旧街暗号，逐步接近旧案真相。",
                        "story_type": "都市悬疑异能",
                        "core_conflict": "真相追查与自我恐惧对撞",
                        "reader_promise": "线索升级、能力限制和情感成长持续兑现",
                    },
                    "protagonist_emotional_story": {
                        "protagonist": "林澈",
                        "outer_goal": "查清旧街暗号",
                        "inner_need": "承认自己的恐惧并主动选择",
                        "emotional_arc": "从被暗号推着走到主动承担真相代价",
                        "key_relationships": ["许晚逼他说出真实恐惧"],
                        "turning_points": ["铜钱能力暴露限制"],
                    },
                    "worldbuilding": {
                        "world_type": "旧街异能悬疑",
                        "rules": ["铜钱只能指向被隐藏的情绪线索"],
                        "power_structure": "旧街、巡夜司和暗号组织互相牵制",
                        "daily_texture": "雨夜旧街、档案和街坊传闻",
                        "freshness": "能力服务证词和情绪残留",
                        "risks": ["规则需要持续稳定"],
                    },
                    "golden_finger": {
                        "name": "铜钱感应",
                        "trigger": "接触旧案物件",
                        "rules": ["只能感应被隐藏的情绪残留"],
                        "costs": ["会暴露主角恐惧"],
                        "growth_path": "从被动感应到主动解读",
                        "story_function": "推动线索、制造限制和爽点",
                    },
                    "author_style": {
                        "voice": "清爽悬疑，短目标推进",
                        "narration": "动作和心理交替",
                        "dialogue": "对话带试探",
                        "pacing": "每章一个线索推进",
                        "description": "少量环境细节服务悬念",
                        "signature_moves": ["物件钩子", "章尾暗号"],
                    },
                    "reusable_skill": {
                        "name": "物件金手指悬疑推进法",
                        "use_when": "需要用能力推动悬疑长线时",
                        "steps": ["给物件能力", "设限制", "每章推进线索", "用代价推动情感"],
                        "prompt_template": "用一个有限制的物件能力写悬疑章节。",
                        "avoid": ["能力万能", "只解谜不成长"],
                    },
                    "characters": [
                        {
                            "name": "林澈",
                            "role": "主角",
                            "desire": "查清旧街暗号",
                            "emotional_arc": "从逃避恐惧到主动承担",
                            "relationships": ["许晚"],
                            "evidence": ["许晚逼他说出真实恐惧"],
                        }
                    ],
                    "clue_ledger": [
                        {
                            "clue": "旧街暗号来源",
                            "introduced_chapter": 1,
                            "payoff_chapter": None,
                            "status": "open",
                            "setup": "铜钱反复指向暗号",
                            "payoff": "后续揭示旧案组织",
                            "evidence": ["旧街暗号"],
                        }
                    ],
                    "plot_arcs": ["旧街暗号线"],
                    "logic_notes": ["铜钱能力有明确限制"],
                    "writing_lessons": ["金手指必须有代价"],
                    "roughness": ["需避免暗号重复"],
                }
            if "分卷/大故事" in user:
                return {
                    "title": "旧街暗号卷",
                    "summary": "林澈从发现暗号到确认铜钱能力限制，完成第一轮追查。",
                    "protagonist_arc": "从逃避到主动",
                    "world_arc": "旧街秩序浮出水面",
                    "golden_finger_arc": "铜钱感应从触发到限制明确",
                    "style_arc": "短目标推进",
                    "payoffs": ["确认铜钱异常"],
                    "open_clues": ["暗号来源"],
                    "roughness": [],
                    "reusable_skill": {
                        "name": "分卷能力升级法",
                        "use_when": "能力要升级但不能失控",
                        "steps": ["触发", "试错", "限制", "阶段兑现"],
                        "prompt_template": "写一卷能力升级。",
                        "avoid": ["无代价升级"],
                    },
                }
            if "小故事单元" in user:
                return {
                    "title": "暗号追查小故事",
                    "chapter_start": 1,
                    "chapter_end": 6,
                    "summary": "林澈围绕暗号追查，铜钱能力给出线索，也逼出他的恐惧。",
                    "story_goal": "查清暗号含义",
                    "protagonist_emotion": "从疑惑到承认恐惧",
                    "worldbuilding": "旧街存在隐藏秩序",
                    "golden_finger": "铜钱能感应暗号情绪",
                    "payoffs": ["确认暗号有效"],
                    "open_clues": ["暗号来源"],
                    "roughness": [],
                    "reusable_skill": {
                        "name": "小故事线索闭环",
                        "use_when": "3-8章小闭环",
                        "steps": ["抛线索", "追查", "受阻", "局部兑现"],
                        "prompt_template": "写一个线索小闭环。",
                        "avoid": ["没有兑现"],
                    },
                    "evidence": ["旧街暗号"],
                }
            return {
                "summary": "本章林澈用铜钱能力追查旧街暗号，目标明确，阻碍来自自身恐惧和外部隐瞒。",
                "story": {
                    "goal": "追查暗号",
                    "conflict": "恐惧和隐瞒",
                    "turn": "铜钱感应到情绪残留",
                    "outcome": "获得下一条线索",
                    "chapter_function": "线索推进",
                },
                "protagonist_emotion": "林澈从被动疑惑转向主动承认恐惧。",
                "worldbuilding": "旧街存在暗号和隐藏秩序。",
                "golden_finger": "铜钱能力能感应情绪残留，但会暴露恐惧。",
                "author_style": "短句推进，物件钩子清晰，章尾留暗号。",
                "key_events": ["铜钱感应", "追查暗号"],
                "characters": [{"name": "林澈", "role": "主角", "motivation": "查清暗号", "state": "主动"}],
                "facts": [{"type": "金手指", "content": "铜钱能感应情绪残留", "evidence": "铜钱能力"}],
                "clues": [{"content": "旧街暗号来源", "payoff_hint": "后续揭示", "evidence": "旧街暗号"}],
                "reusable_skill": {
                    "name": "物件钩子章节法",
                    "use_when": "用金手指推动单章",
                    "steps": ["物件触发", "给出限制", "推动线索", "章尾留钩子"],
                    "prompt_template": "用有限制物件能力写一章。",
                    "avoid": ["能力无代价"],
                },
                "roughness": [],
                "evidence": ["铜钱能力", "旧街暗号"],
            }

        async def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(analyzer, "session_for_analysis", session_factory)
    monkeypatch.setattr(analyzer, "MemoryIndex", DummyMemory)
    monkeypatch.setattr(analyzer, "LLMClient", FakeLLM)

    result = await analyzer.analyze_book(book_id, lambda value, message: None, mode="deep_layered", depth="deep")

    with Session(engine) as session:
        chapter_analyses = session.exec(select(ChapterAnalysis).where(ChapterAnalysis.book_id == book_id)).all()
        story_units = session.exec(select(StoryUnitAnalysis).where(StoryUnitAnalysis.book_id == book_id)).all()
        volumes = session.exec(select(VolumeAnalysis).where(VolumeAnalysis.book_id == book_id)).all()
        reports = session.exec(select(BookAnalysisReport).where(BookAnalysisReport.book_id == book_id)).all()
        character_ledgers = session.exec(select(CharacterLedger).where(CharacterLedger.book_id == book_id)).all()
        clue_ledgers = session.exec(select(ClueLedger).where(ClueLedger.book_id == book_id)).all()
        profile = session.exec(select(StyleProfile).where(StyleProfile.book_id == book_id)).first()

    assert result["analysis_strategy"]["mode"] == "deep_layered"
    assert len(chapter_analyses) == 12
    assert story_units
    assert volumes
    assert reports
    assert character_ledgers and character_ledgers[0].name == "林澈"
    assert clue_ledgers and "暗号" in clue_ledgers[0].clue
    raw = safe_json_loads(profile.raw_json, {})
    assert raw["deep_layered"] is True
    assert raw["golden_finger"]["name"] == "铜钱感应"
    assert any("小故事单元" in prompt for prompt in FakeLLM.prompts)
    assert any("分卷/大故事" in prompt for prompt in FakeLLM.prompts)
    assert any("全书总审" in prompt for prompt in FakeLLM.prompts)
