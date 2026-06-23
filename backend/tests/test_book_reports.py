import pytest
from sqlmodel import Session, SQLModel, create_engine

from backend.app.analyzer import upsert_style_profile
from backend.app.book_reports import export_book_report_markdown
from backend.app.main import to_style_profile_read
from backend.app.models import Chapter, Character, Chunk, Clue, Fact, Relation, SourceBook, StyleProfile
from backend.app.rag import MemoryIndex
from backend.app.utils import json_dumps


def test_export_book_report_markdown(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        book = SourceBook(
            title="旧街拆书",
            filename="old-street.txt",
            file_path="old-street.txt",
            status="analyzed",
            word_count=1200,
            chapter_count=1,
            summary="全书围绕旧街秘密推进。",
            style_profile_json=json_dumps({"pacing": "快节奏", "hooks": ["秘密揭露"]}),
        )
        session.add(book)
        session.commit()
        session.refresh(book)
        session.add(Chapter(book_id=book.id, chapter_index=1, title="风起", content="正文", summary="主角发现铜钱。"))
        session.add(Character(book_id=book.id, name="林澈", role="主角", state="持有铜钱"))
        session.add(Relation(book_id=book.id, source_name="林澈", target_name="许晚", relation_type="盟友"))
        session.add(Fact(book_id=book.id, chapter_no=1, fact_type="道具", content="铜钱会发光"))
        session.add(Clue(book_id=book.id, introduced_chapter=1, content="门外脚步声", payoff_hint="巡夜司登场"))
        upsert_style_profile(
            session,
            book.id,
            {
                "tone": "商业类型小说语气",
                "pacing": "快节奏",
                "hooks": ["秘密揭露"],
                "conflicts": ["阵营对抗"],
                "reader_rewards": ["阶段奖励"],
                "story_overview": {
                    "what_story": "林澈追查旧街铜钱秘密。",
                    "story_type": "都市异能",
                    "core_conflict": "旧街秘密与主角选择",
                    "reader_promise": "线索兑现",
                },
                "protagonist_emotional_story": {
                    "protagonist": "林澈",
                    "outer_goal": "查清铜钱",
                    "inner_need": "学会承担",
                    "emotional_arc": "从逃避到主动",
                },
                "worldbuilding": {"world_type": "旧街异能", "rules": ["铜钱会发光"]},
                "golden_finger": {"name": "铜钱", "rules": ["提示隐藏线索"]},
                "author_style": {"voice": "快节奏清爽", "signature_moves": ["章尾钩子"]},
                "reusable_skill": {"name": "物件钩子法", "steps": ["给物件", "设限制", "推线索"]},
            },
            ["每章建立目标与阻碍"],
        )
        session.commit()

        target = export_book_report_markdown(session, book.id, tmp_path)

    content = target.read_text(encoding="utf-8")
    assert "# 旧街拆书 拆书报告" in content
    assert "全书围绕旧街秘密推进。" in content
    assert "快节奏" in content
    assert "主编核心拆书卡" in content
    assert "林澈追查旧街铜钱秘密。" in content
    assert "物件钩子法" in content
    assert "高层写作样本" in content
    assert "每章建立目标与阻碍" in content
    assert "主角发现铜钱。" in content
    assert "林澈" in content
    assert "铜钱会发光" in content
    assert "门外脚步声" in content


def test_style_profile_read_model():
    profile = StyleProfile(
        id=7,
        book_id=3,
        tone="紧张",
        pacing="快",
        hooks_json='["身份钩子"]',
        conflicts_json='["资源争夺"]',
        reader_rewards_json='["升级"]',
        lessons_json='["章末保留悬念"]',
        raw_json='{"tone":"紧张","pacing":"快"}',
    )

    payload = to_style_profile_read(profile)

    assert payload.book_id == 3
    assert payload.hooks == ["身份钩子"]
    assert payload.lessons == ["章末保留悬念"]
    assert payload.raw["tone"] == "紧张"


@pytest.mark.asyncio
async def test_memory_index_search_sqlite_fallback():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        book = SourceBook(title="检索测试", filename="search.txt", file_path="search.txt")
        session.add(book)
        session.commit()
        session.refresh(book)
        session.add(Chunk(book_id=book.id, chunk_index=1, content="林澈在旧街找到会发光的铜钱。"))
        session.add(Chunk(book_id=book.id, chunk_index=2, content="办公室里讨论普通合同，没有奇幻线索。"))
        session.commit()

        memory = MemoryIndex()
        memory.chroma = None
        results = await memory.search(session, "铜钱旧街", book_id=book.id, limit=3)

    assert results
    assert "铜钱" in results[0]["content"]
