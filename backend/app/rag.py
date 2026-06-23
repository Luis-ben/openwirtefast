import math
import re
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .llm import LLMClient
from .models import Character, ChapterPlan, Chunk, Clue, Draft, Fact, Relation, WritingProject


_CHROMA_CLIENT: Any = None
_CHROMA_INIT_DONE = False


def _get_chroma_client() -> Any:
    """Lazily create and cache a single PersistentClient. Returns None if chromadb is unavailable."""
    global _CHROMA_CLIENT, _CHROMA_INIT_DONE
    if _CHROMA_INIT_DONE:
        return _CHROMA_CLIENT
    _CHROMA_INIT_DONE = True
    try:
        import chromadb  # type: ignore

        from .config import get_settings

        settings = get_settings()
        _CHROMA_CLIENT = chromadb.PersistentClient(path=str(settings.chroma_dir))
    except Exception:
        _CHROMA_CLIENT = None
    return _CHROMA_CLIENT


class MemoryIndex:
    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or LLMClient()
        self.chroma = _get_chroma_client()

    async def add_chunks(self, session: Session, chunks: List[Chunk]) -> None:
        if not chunks:
            return
        embeddings = await self.llm.embed([chunk.content for chunk in chunks])
        for chunk, embedding in zip(chunks, embeddings):
            chunk.embedding_id = f"book-{chunk.book_id}-chunk-{chunk.id or chunk.chunk_index}"
            session.add(chunk)
        session.commit()
        if self.chroma:
            try:
                collection = self.chroma.get_or_create_collection("booker_memory")
                collection.upsert(
                    ids=[chunk.embedding_id for chunk in chunks],
                    documents=[chunk.content for chunk in chunks],
                    metadatas=[
                        {
                            "book_id": chunk.book_id,
                            "chapter_id": chunk.chapter_id or 0,
                            "chunk_index": chunk.chunk_index,
                        }
                        for chunk in chunks
                    ],
                    embeddings=embeddings,
                )
            except Exception:
                pass

    async def delete_book(self, book_id: int) -> None:
        if not self.chroma:
            return
        try:
            self.chroma.get_or_create_collection("booker_memory").delete(where={"book_id": book_id})
        except Exception:
            pass

    async def search(
        self,
        session: Session,
        query: str,
        book_id: Optional[int] = None,
        project_id: Optional[int] = None,
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        if project_id and not book_id:
            return search_project_memory(session, project_id, query, limit=limit)

        if self.chroma:
            try:
                query_embedding = (await self.llm.embed([query]))[0]
                where = {"book_id": book_id} if book_id else None
                results = self.chroma.get_or_create_collection("booker_memory").query(
                    query_embeddings=[query_embedding],
                    n_results=limit,
                    where=where,
                )
                documents = results.get("documents", [[]])[0]
                metadatas = results.get("metadatas", [[]])[0]
                return [
                    {"content": doc, "metadata": str(meta)}
                    for doc, meta in zip(documents, metadatas)
                ]
            except Exception:
                pass

        statement = select(Chunk)
        if book_id:
            statement = statement.where(Chunk.book_id == book_id)
        chunks = session.exec(statement).all()
        scored = []
        query_terms = set(query)
        for chunk in chunks:
            overlap = len(query_terms.intersection(set(chunk.content)))
            length_penalty = math.log(len(chunk.content) + 10)
            scored.append((overlap / length_penalty, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {"content": chunk.content[:1200], "metadata": f"book={chunk.book_id}, chapter={chunk.chapter_id}"}
            for score, chunk in scored[:limit]
            if score > 0
        ]


def search_project_memory(
    session: Session,
    project_id: int,
    query: str,
    limit: int = 10,
    before_chapter: Optional[int] = None,
) -> List[Dict[str, Any]]:
    if not query.strip():
        return []
    if not session.get(WritingProject, project_id):
        raise ValueError("Project not found.")

    query_tokens = _search_tokens(query)
    if not query_tokens:
        return []

    candidates: List[Dict[str, Any]] = []
    _add_project_candidate(session, project_id, candidates)
    _add_plan_candidates(session, project_id, candidates, before_chapter)
    _add_draft_candidates(session, project_id, candidates, before_chapter)
    _add_fact_candidates(session, project_id, candidates, before_chapter)
    _add_clue_candidates(session, project_id, candidates, before_chapter)
    _add_character_candidates(session, project_id, candidates)
    _add_relation_candidates(session, project_id, candidates)

    scored: List[Dict[str, Any]] = []
    normalized_query = _normalize(query)
    for candidate in candidates:
        score = _score(candidate["search_text"], query_tokens, normalized_query)
        if score <= 0:
            continue
        payload = {
            "kind": candidate["kind"],
            "content": candidate["content"][:1200],
            "metadata": candidate["metadata"],
            "score": round(score, 4),
            "chapter_no": candidate.get("chapter_no"),
            "source_id": candidate.get("source_id"),
        }
        scored.append(payload)

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[: max(1, limit)]


def _add_project_candidate(session: Session, project_id: int, candidates: List[Dict[str, Any]]) -> None:
    project = session.get(WritingProject, project_id)
    if not project:
        return
    content = "\n".join(
        [
            f"标题：{project.title}",
            f"题材：{project.genre}",
            f"受众：{project.audience}",
            f"主角：{project.protagonist}",
            f"要求：{project.requirements}",
            f"禁忌：{project.taboo}",
            f"创作圣经：{project.bible}",
            f"全书大纲：{project.outline}",
        ]
    )
    candidates.append(
        {
            "kind": "project",
            "content": content,
            "metadata": f"project={project_id}",
            "search_text": content,
            "source_id": project_id,
        }
    )


def _add_plan_candidates(
    session: Session,
    project_id: int,
    candidates: List[Dict[str, Any]],
    before_chapter: Optional[int],
) -> None:
    plans = session.exec(select(ChapterPlan).where(ChapterPlan.project_id == project_id)).all()
    for plan in plans:
        if before_chapter is not None and plan.chapter_no >= before_chapter:
            continue
        content = "\n".join(
            [
                f"第{plan.chapter_no}章《{plan.title}》章纲",
                f"故事位置：{plan.arc}",
                f"大致走向：{plan.brief}",
                f"细纲：{plan.detailed}",
            ]
        )
        candidates.append(
            {
                "kind": "chapter_plan",
                "content": content,
                "metadata": f"chapter_plan chapter={plan.chapter_no}, status={plan.status}",
                "search_text": content,
                "chapter_no": plan.chapter_no,
                "source_id": plan.id,
            }
        )


def _add_draft_candidates(
    session: Session,
    project_id: int,
    candidates: List[Dict[str, Any]],
    before_chapter: Optional[int],
) -> None:
    for draft in _latest_project_drafts(session, project_id):
        if before_chapter is not None and draft.chapter_no >= before_chapter:
            continue
        content = "\n".join(
            [
                f"第{draft.chapter_no}章《{draft.title}》正文记忆",
                f"摘要：{draft.summary}",
                f"正文摘录：{draft.content[:1600]}",
            ]
        )
        candidates.append(
            {
                "kind": "draft",
                "content": content,
                "metadata": f"draft chapter={draft.chapter_no}, version={draft.version}, words={draft.word_count}",
                "search_text": f"{draft.title}\n{draft.summary}\n{draft.content}",
                "chapter_no": draft.chapter_no,
                "source_id": draft.id,
            }
        )


def _add_fact_candidates(
    session: Session,
    project_id: int,
    candidates: List[Dict[str, Any]],
    before_chapter: Optional[int],
) -> None:
    facts = session.exec(select(Fact).where(Fact.project_id == project_id)).all()
    for fact in facts:
        if before_chapter is not None and fact.chapter_no is not None and fact.chapter_no >= before_chapter:
            continue
        content = f"[{fact.fact_type}] {fact.content}"
        if fact.evidence:
            content += f"\n证据：{fact.evidence}"
        candidates.append(
            {
                "kind": "fact",
                "content": content,
                "metadata": f"fact chapter={fact.chapter_no or '-'}, status={fact.status}",
                "search_text": f"{fact.fact_type}\n{fact.content}\n{fact.evidence}",
                "chapter_no": fact.chapter_no,
                "source_id": fact.id,
            }
        )


def _add_clue_candidates(
    session: Session,
    project_id: int,
    candidates: List[Dict[str, Any]],
    before_chapter: Optional[int],
) -> None:
    clues = session.exec(select(Clue).where(Clue.project_id == project_id)).all()
    for clue in clues:
        if before_chapter is not None and clue.introduced_chapter is not None and clue.introduced_chapter >= before_chapter:
            continue
        content = f"{clue.content}\n回收方向：{clue.payoff_hint}"
        candidates.append(
            {
                "kind": "clue",
                "content": content,
                "metadata": f"clue introduced={clue.introduced_chapter or '-'}, status={clue.status}",
                "search_text": f"{clue.content}\n{clue.payoff_hint}\n{clue.status}",
                "chapter_no": clue.introduced_chapter,
                "source_id": clue.id,
            }
        )


def _add_character_candidates(session: Session, project_id: int, candidates: List[Dict[str, Any]]) -> None:
    characters = session.exec(select(Character).where(Character.project_id == project_id)).all()
    for character in characters:
        content = "\n".join(
            [
                f"人物：{character.name}",
                f"定位：{character.role}",
                f"动机：{character.motivation}",
                f"状态：{character.state}",
                f"备注：{character.notes}",
            ]
        )
        candidates.append(
            {
                "kind": "character",
                "content": content,
                "metadata": f"character first_seen={character.first_seen or '-'}",
                "search_text": content,
                "source_id": character.id,
            }
        )


def _add_relation_candidates(session: Session, project_id: int, candidates: List[Dict[str, Any]]) -> None:
    relations = session.exec(select(Relation).where(Relation.project_id == project_id)).all()
    for relation in relations:
        content = f"{relation.source_name} --{relation.relation_type}-- {relation.target_name}"
        if relation.evidence:
            content += f"\n证据：{relation.evidence}"
        candidates.append(
            {
                "kind": "relation",
                "content": content,
                "metadata": "relation",
                "search_text": f"{relation.source_name}\n{relation.target_name}\n{relation.relation_type}\n{relation.evidence}",
                "source_id": relation.id,
            }
        )


def _latest_project_drafts(session: Session, project_id: int) -> List[Draft]:
    drafts = session.exec(
        select(Draft).where(Draft.project_id == project_id).order_by(Draft.chapter_no, Draft.version, Draft.id)
    ).all()
    latest: Dict[int, Draft] = {}
    for draft in drafts:
        current = latest.get(draft.chapter_no)
        if current is None or (draft.version, draft.id or 0) >= (current.version, current.id or 0):
            latest[draft.chapter_no] = draft
    return [latest[key] for key in sorted(latest)]


def _score(text: str, query_tokens: set, normalized_query: str) -> float:
    text_tokens = _search_tokens(text)
    overlap = query_tokens.intersection(text_tokens)
    if not overlap:
        return 0.0
    score = len(overlap) / max(1.0, math.sqrt(len(query_tokens)))
    normalized_text = _normalize(text)
    if normalized_query and normalized_query in normalized_text:
        score += 2.0
    return score / math.log(len(normalized_text) + 30)


def _search_tokens(text: str) -> set:
    normalized = _normalize(text)
    tokens = set(re.findall(r"[a-z0-9_]{2,}", normalized))
    for run in re.findall(r"[\u4e00-\u9fff]+", normalized):
        if len(run) <= 8:
            tokens.add(run)
        for size in (2, 3, 4):
            if len(run) >= size:
                tokens.update(run[index : index + size] for index in range(len(run) - size + 1))
    return {token for token in tokens if token.strip()}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()
