import pytest
from sqlmodel import Session, SQLModel, create_engine

from backend.app.models import Character, ChapterPlan, Clue, Draft, Fact, Relation, SourceBook, WritingProject
from backend.app.rag import MemoryIndex, search_project_memory
from backend.app.writer import chapter_context_package


def test_search_project_memory_finds_project_ledgers_and_latest_draft():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="旧街铜钱", genre="都市奇幻", protagonist="林澈", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=1, title="雨夜", brief="林澈拿到铜钱"))
        session.add(Draft(project_id=project.id, chapter_no=1, title="雨夜", content="林澈在旧街捡到铜钱，许晚留下暗号。", summary="铜钱与暗号出现", version=1))
        session.add(Draft(project_id=project.id, chapter_no=1, title="雨夜修订", content="林澈在旧街捡到发光铜钱，许晚留下暗号。", summary="发光铜钱与暗号出现", version=2))
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="道具", content="铜钱会在旧街入口发光"))
        session.add(Clue(project_id=project.id, introduced_chapter=1, content="许晚留下暗号", payoff_hint="指向地宫入口"))
        session.add(Character(project_id=project.id, name="林澈", role="主角", state="持有铜钱"))
        session.add(Relation(project_id=project.id, source_name="林澈", target_name="许晚", relation_type="盟友"))
        session.commit()

        hits = search_project_memory(session, project.id, "铜钱 暗号 许晚", limit=8)

    assert hits
    assert any(hit["kind"] == "draft" and "雨夜修订" in hit["content"] for hit in hits)
    assert not any(hit["kind"] == "draft" and "雨夜》正文记忆" in hit["content"] for hit in hits)
    assert any(hit["kind"] == "fact" and "铜钱会在旧街入口发光" in hit["content"] for hit in hits)
    assert any(hit["kind"] == "clue" and "地宫入口" in hit["content"] for hit in hits)
    assert hits == sorted(hits, key=lambda item: item["score"], reverse=True)


@pytest.mark.asyncio
async def test_memory_index_project_search_and_context_respect_before_chapter():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="上下文记忆", genre="都市奇幻", protagonist="林澈", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=3, title="旧街入口", brief="铜钱指向地宫"))
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="道具", content="铜钱会发光"))
        session.add(Fact(project_id=project.id, chapter_no=4, fact_type="未来", content="未来章才出现的钥匙"))
        session.add(Draft(project_id=project.id, chapter_no=2, title="暗号", content="许晚留下暗号，暗号指向地宫。", summary="暗号指向地宫"))
        session.add(Draft(project_id=project.id, chapter_no=5, title="未来", content="未来章才出现的钥匙打开石门。", summary="未来钥匙"))
        session.add(Character(project_id=project.id, name="未来人物", first_seen="4", state="尚未登场"))
        session.add(Relation(project_id=project.id, source_name="未来人物", target_name="林澈", relation_type="未来盟友", chapter_start=4))
        session.commit()

        direct_hits = await MemoryIndex().search(session, "铜钱 地宫 钥匙", project_id=project.id, limit=10)
        package = await chapter_context_package(session, project.id, 3, "让铜钱和地宫线索回到主线")

    assert any(hit["kind"] == "fact" and "铜钱会发光" in hit["content"] for hit in direct_hits)
    assert any(hit["kind"] == "fact" and "未来章才出现的钥匙" in hit["content"] for hit in direct_hits)
    assert package["project_hits"]
    assert any("铜钱会发光" in hit["content"] or "暗号指向地宫" in hit["content"] for hit in package["project_hits"])
    assert not any("未来章才出现的钥匙" in hit["content"] for hit in package["project_hits"])
    assert not any("未来人物" in hit["content"] for hit in package["project_hits"])
    assert not any(item["name"] == "未来人物" for item in package["characters"])


@pytest.mark.asyncio
async def test_memory_index_rejects_unscoped_cross_book_search(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def unexpected_search(*args, **kwargs):
        raise AssertionError("unscoped search must stop before touching the shared book index")

    monkeypatch.setattr("backend.app.rag.search_chunks_fts", unexpected_search)
    with Session(engine) as session:
        memory = MemoryIndex()
        memory.chroma = None
        results = await memory.search(session, "其他项目的秘密", limit=5)

    assert results == []


@pytest.mark.asyncio
async def test_memory_index_does_not_accept_book_and_project_scope_together():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(ValueError, match="either book_id or project_id"):
            await MemoryIndex().search(session, "冲突作用域", book_id=1, project_id=2)


@pytest.mark.asyncio
async def test_book_semantic_search_is_scoped_to_active_analysis_run(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    class FakeCollection:
        where = None

        def query(self, **kwargs):
            self.where = kwargs.get("where")
            return {
                "documents": [["当前版本证据"]],
                "metadatas": [[{"book_id": 1, "analysis_run_id": "run-current", "chunk_id": 9}]],
                "distances": [[0.1]],
            }

    class FakeChroma:
        collection = FakeCollection()

        def get_or_create_collection(self, _name):
            return self.collection

    class FakeLLM:
        embedding_collection_name = "test"

        async def embed(self, _texts):
            return [[0.1, 0.2]]

    monkeypatch.setattr("backend.app.rag.search_chunks_fts", lambda *_args, **_kwargs: [])
    with Session(engine) as session:
        book = SourceBook(
            title="版本检索",
            filename="version.txt",
            file_path="version.txt",
            active_analysis_run_id="run-current",
        )
        session.add(book)
        session.commit()
        session.refresh(book)
        memory = MemoryIndex()
        memory.llm = FakeLLM()
        memory.chroma = FakeChroma()
        results = await memory.search(session, "证据", book_id=book.id, limit=3)

    assert results[0]["content"] == "当前版本证据"
    assert memory.chroma.collection.where == {
        "$and": [{"book_id": book.id}, {"analysis_run_id": "run-current"}]
    }
