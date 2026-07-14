from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.integrity import duplicate_groups, find_canonical_book, mark_analysis_provenance, sha256_path
from backend.app.migrations import backfill_book_hashes
from backend.app.models import SourceBook
from backend.app.utils import safe_json_loads


def test_book_hash_backfill_marks_duplicates_without_deleting(tmp_path):
    source = tmp_path / "novel.txt"
    source.write_text("第一章\n同一份小说内容", encoding="utf-8")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(SourceBook(title="A", filename="a.txt", file_path=str(source)))
        session.add(SourceBook(title="B", filename="b.txt", file_path=str(source)))
        session.commit()

    backfill_book_hashes(engine)

    with Session(engine) as session:
        books = session.exec(select(SourceBook).order_by(SourceBook.id)).all()
        assert books[0].content_sha256 == sha256_path(source)
        assert books[0].duplicate_of_id is None
        assert books[1].duplicate_of_id == books[0].id
        assert find_canonical_book(session, books[0].content_sha256).id == books[0].id
        assert duplicate_groups(session)[0]["canonical_id"] == books[0].id


def test_partial_api_analysis_is_explicit_in_provenance():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        book = SourceBook(title="Partial", filename="partial.txt", file_path="partial.txt")
        session.add(book)
        session.commit()
        session.refresh(book)
        mark_analysis_provenance(
            session,
            book.id,
            {
                "analysis_strategy": {"mode": "layered"},
                "degraded_stages": ["book_report_local_reduce"],
            },
            {"mode": "api", "chat_model": "gpt-5.6", "embedding_backend": "hash_ngram"},
        )
        session.commit()
        session.refresh(book)

        provenance = safe_json_loads(book.provenance_json, {})
        assert book.llm_mode == "api_partial"
        assert provenance["llm"]["provider_mode"] == "api"
        assert provenance["llm"]["degraded_stages"] == ["book_report_local_reduce"]
