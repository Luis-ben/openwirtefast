"""
RAG场景应用示例

场景区分说明：
- 场景1: 拆书报告生成 → 直接SQL（book_reports.py）
- 场景2: 用户对话查询 → RAG检索（见下方示例）
- 场景3: 写作辅助 → RAG + SQL混合（rag.py::search_project_memory）
"""
from typing import Any, Dict, List

from sqlmodel import Session, select

from backend.app.llm import LLMClient
from backend.app.models import Character, Fact, Clue, SourceBook
from backend.app.rag import MemoryIndex


async def query_book_knowledge(
    session: Session,
    book_id: int,
    user_question: str,
    llm: LLMClient = None
) -> Dict[str, Any]:
    """
    场景2: 用户对话查询（使用RAG）

    示例问题：
    - "这本书的主角有什么特殊能力？"
    - "林漱和许晚的关系如何发展？"
    - "书中有哪些未回收的伏笔？"
    """
    if llm is None:
        llm = LLMClient()

    memory = MemoryIndex(llm)
    book = session.get(SourceBook, book_id)
    active_run_id = book.active_analysis_run_id if book else None

    # 1. 向量检索相关chunk
    relevant_chunks = await memory.search(
        session=session,
        query=user_question,
        book_id=book_id,
        limit=5
    )

    # 2. 从关系数据库补充结构化数据
    if "人物" in user_question or "角色" in user_question or "主角" in user_question:
        character_query = select(Character).where(Character.book_id == book_id)
        if active_run_id:
            character_query = character_query.where(Character.analysis_run_id == active_run_id)
        characters = session.exec(character_query).all()
    else:
        characters = []

    if "能力" in user_question or "设定" in user_question:
        fact_query = select(Fact).where(
            Fact.book_id == book_id,
            Fact.fact_type.in_(["能力", "设定", "道具/术法"])
        )
        if active_run_id:
            fact_query = fact_query.where(Fact.analysis_run_id == active_run_id)
        facts = session.exec(fact_query).all()
    else:
        facts = []

    if "伏笔" in user_question or "悬念" in user_question:
        clue_query = select(Clue).where(Clue.book_id == book_id, Clue.status == "open")
        if active_run_id:
            clue_query = clue_query.where(Clue.analysis_run_id == active_run_id)
        clues = session.exec(clue_query).all()
    else:
        clues = []

    # 3. 组合上下文
    context_parts = []

    if relevant_chunks:
        context_parts.append("相关文本片段：")
        for chunk in relevant_chunks[:3]:
            context_parts.append(f"- {chunk['content'][:200]}...")

    if characters:
        context_parts.append("\n人物信息：")
        for char in characters[:5]:
            context_parts.append(
                f"- {char.name}: {char.role}, {char.motivation}, 状态：{char.state}"
            )

    if facts:
        context_parts.append("\n设定/能力：")
        for fact in facts[:5]:
            context_parts.append(f"- {fact.content}")

    if clues:
        context_parts.append("\n开放伏笔：")
        for clue in clues[:5]:
            context_parts.append(f"- {clue.content}")

    context = "\n".join(context_parts)

    # 4. LLM生成回答
    answer = await llm.chat(
        "你是拆书助手，基于提供的上下文回答问题。回答要准确、简洁。",
        f"上下文：\n{context}\n\n问题：{user_question}",
        temperature=0.3
    )

    return {
        "question": user_question,
        "answer": answer,
        "sources": {
            "chunks_used": len(relevant_chunks),
            "characters_used": len(characters),
            "facts_used": len(facts),
            "clues_used": len(clues),
        }
    }


async def query_writing_context(
    session: Session,
    project_id: int,
    current_chapter: int,
    writing_goal: str,
    llm: LLMClient = None
) -> Dict[str, Any]:
    """
    场景3: 写作时上下文检索（RAG + SQL混合）

    用途：创作第N章时，检索前N-1章的相关记忆
    """
    if llm is None:
        llm = LLMClient()

    from backend.app.rag import search_project_memory

    # 1. RAG检索相关记忆
    memory_results = search_project_memory(
        session=session,
        project_id=project_id,
        query=writing_goal,
        before_chapter=current_chapter,
        limit=8
    )

    # 2. SQL查询相关人物状态
    # 从writing_goal中提取人物名
    character_names = _extract_character_names(writing_goal)

    if character_names:
        characters = session.exec(
            select(Character).where(
                Character.project_id == project_id,
                Character.name.in_(character_names)
            )
        ).all()
    else:
        characters = []

    # 3. SQL查询开放伏笔
    open_clues = session.exec(
        select(Clue).where(
            Clue.project_id == project_id,
            Clue.status == "open"
        ).limit(10)
    ).all()

    # 4. SQL查询活跃事实
    active_facts = session.exec(
        select(Fact).where(
            Fact.project_id == project_id,
            Fact.status == "active"
        ).limit(15)
    ).all()

    return {
        "relevant_memory": memory_results[:5],
        "character_states": [
            {
                "name": c.name,
                "role": c.role,
                "motivation": c.motivation,
                "state": c.state,
            }
            for c in characters
        ],
        "open_clues": [cl.content for cl in open_clues],
        "active_facts": [f.content for f in active_facts],
    }


def _extract_character_names(text: str) -> List[str]:
    """
    从文本中提取人物名（简单实现）
    """
    # 这里可以使用更复杂的NER，暂时用简单匹配
    import re

    # 匹配中文姓名模式
    pattern = r'([一-鿿]{2,4})(?:的|说|想|做|去|来|是)'
    matches = re.findall(pattern, text)

    return list(set(matches))[:10]
