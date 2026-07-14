from sqlmodel import Session, SQLModel, create_engine

from backend.app.models import Chunk
from backend.app.retrieval import search_chunks_fts, upsert_chunk_fts


def test_chinese_fts_returns_chunk_citation():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        chunk = Chunk(book_id=9, chapter_id=3, chunk_index=1, content="风雪荒原上，李珣听见师叔在远处呼喊。")
        session.add(chunk)
        session.commit()
        session.refresh(chunk)
        assert upsert_chunk_fts(session, [chunk]) is True
        results = search_chunks_fts(session, "风雪 师叔", book_id=9, limit=3)

    assert results
    assert results[0]["chunk_id"] == chunk.id
    assert results[0]["chapter_id"] == 3
    assert results[0]["retrieval"] == "bm25"
