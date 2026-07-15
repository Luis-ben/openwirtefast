from collections import Counter
from typing import Any, Dict, List, Optional, Set

from sqlmodel import Session, select

from .graph_analysis import analyze_social_graph
from .models import Character, Clue, Fact, PlotArc, Relation, SceneCard, SourceBook


def book_graph(session: Session, book_id: int, limit: int = 120) -> Dict[str, Any]:
    run_id = _active_book_run_id(session, book_id)
    characters = ranked_book_characters(session, book_id, limit=limit, run_id=run_id)
    character_names = {character.name for character in characters}
    relations = ranked_book_relations(session, book_id, character_names=character_names, limit=limit, run_id=run_id)
    fact_query = select(Fact).where(Fact.book_id == book_id)
    clue_query = select(Clue).where(Clue.book_id == book_id)
    if run_id:
        fact_query = fact_query.where(Fact.analysis_run_id == run_id)
        clue_query = clue_query.where(Clue.analysis_run_id == run_id)
    facts = session.exec(fact_query.order_by(Fact.chapter_no, Fact.id).limit(limit)).all()
    clues = session.exec(clue_query.order_by(Clue.introduced_chapter, Clue.id).limit(limit)).all()
    return _build_graph(characters=characters, relations=relations, facts=facts, clues=clues)


def ranked_book_characters(
    session: Session,
    book_id: int,
    limit: int = 120,
    run_id: Optional[str] = None,
) -> List[Character]:
    run_id = run_id if run_id is not None else _active_book_run_id(session, book_id)
    character_query = select(Character).where(Character.book_id == book_id)
    relation_query = select(Relation).where(Relation.book_id == book_id)
    if run_id:
        character_query = character_query.where(Character.analysis_run_id == run_id)
        relation_query = relation_query.where(Relation.analysis_run_id == run_id)
    characters = session.exec(character_query).all()
    relations = session.exec(relation_query).all()
    degree: Counter[str] = Counter()
    for relation in relations:
        if _display_name_score(relation.source_name) > 0 and _display_name_score(relation.target_name) > 0:
            degree[relation.source_name] += 1
            degree[relation.target_name] += 1

    ranked = [
        character
        for character in characters
        if _display_name_score(character.name) > 0
        and (not character.confidence or character.confidence >= 0.35)
        and _display_name_score(character.name) + degree[character.name] * 8 > 8
    ]
    ranked.sort(
        key=lambda character: (
            degree[character.name],
            _display_name_score(character.name),
            -(character.id or 0),
        ),
        reverse=True,
    )
    return ranked[:limit]


def ranked_book_relations(
    session: Session,
    book_id: int,
    character_names: Optional[Set[str]] = None,
    limit: int = 120,
    run_id: Optional[str] = None,
) -> List[Relation]:
    run_id = run_id if run_id is not None else _active_book_run_id(session, book_id)
    query = select(Relation).where(Relation.book_id == book_id)
    if run_id:
        query = query.where(Relation.analysis_run_id == run_id)
    relations = session.exec(query).all()
    character_names = character_names or set()
    filtered = [
        relation
        for relation in relations
        if _display_name_score(relation.source_name) > 0
        and _display_name_score(relation.target_name) > 0
        and (not relation.confidence or relation.confidence >= 0.35)
        and (not character_names or (relation.source_name in character_names and relation.target_name in character_names))
    ]
    degree: Counter[str] = Counter()
    for relation in filtered:
        degree[relation.source_name] += 1
        degree[relation.target_name] += 1
    filtered.sort(
        key=lambda relation: (
            degree[relation.source_name] + degree[relation.target_name],
            _display_name_score(relation.source_name) + _display_name_score(relation.target_name),
            -(relation.id or 0),
        ),
        reverse=True,
    )
    return filtered[:limit]


def _active_book_run_id(session: Session, book_id: int) -> Optional[str]:
    book = session.get(SourceBook, book_id)
    return book.active_analysis_run_id if book else None


def project_graph(session: Session, project_id: int, limit: int = 160) -> Dict[str, Any]:
    characters = session.exec(select(Character).where(Character.project_id == project_id).limit(limit)).all()
    relations = session.exec(select(Relation).where(Relation.project_id == project_id).limit(limit)).all()
    facts = session.exec(select(Fact).where(Fact.project_id == project_id).order_by(Fact.chapter_no, Fact.id).limit(limit)).all()
    clues = session.exec(select(Clue).where(Clue.project_id == project_id).order_by(Clue.introduced_chapter, Clue.id).limit(limit)).all()
    arcs = session.exec(
        select(PlotArc).where(PlotArc.project_id == project_id).order_by(PlotArc.order_index, PlotArc.chapter_start).limit(limit)
    ).all()
    scenes = session.exec(
        select(SceneCard).where(SceneCard.project_id == project_id).order_by(SceneCard.chapter_no, SceneCard.scene_index).limit(limit)
    ).all()
    return _build_graph(characters=characters, relations=relations, facts=facts, clues=clues, arcs=arcs, scenes=scenes)


def _build_graph(
    characters: List[Character],
    relations: List[Relation],
    facts: List[Fact],
    clues: List[Clue],
    arcs: Optional[List[PlotArc]] = None,
    scenes: Optional[List[SceneCard]] = None,
) -> Dict[str, Any]:
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []

    def add_node(node_id: str, label: str, kind: str, meta: Optional[Dict[str, Any]] = None) -> None:
        if node_id not in nodes:
            nodes[node_id] = {"id": node_id, "label": label, "kind": kind, "meta": meta or {}}

    def add_edge(source: str, target: str, label: str, kind: str = "related", meta: Optional[Dict[str, Any]] = None) -> None:
        if source == target:
            return
        edges.append({"source": source, "target": target, "label": label, "kind": kind, "meta": meta or {}})

    for character in characters:
        add_node(
            f"character:{character.name}",
            character.name,
            "character",
            {
                "role": character.role,
                "motivation": character.motivation,
                "state": character.state,
                "first_seen": character.first_seen,
                "confidence": character.confidence,
                "aliases": character.aliases_json,
                "evidence": character.evidence_json,
            },
        )

    for relation in relations:
        source = f"character:{relation.source_name}"
        target = f"character:{relation.target_name}"
        add_node(source, relation.source_name, "character")
        add_node(target, relation.target_name, "character")
        add_edge(source, target, relation.relation_type or "关系", "relation", {"evidence": relation.evidence})

    for fact in facts:
        node_id = f"fact:{fact.id}"
        add_node(
            node_id,
            _short_label(fact.content),
            "fact",
            {
                "chapter_no": fact.chapter_no,
                "fact_type": fact.fact_type,
                "status": fact.status,
                "content": fact.content,
                "evidence": fact.evidence,
            },
        )
        linked = _match_character(fact.content, nodes)
        if linked:
            add_edge(linked, node_id, fact.fact_type or "事实", "fact")

    for clue in clues:
        node_id = f"clue:{clue.id}"
        add_node(
            node_id,
            _short_label(clue.content),
            "clue",
            {
                "introduced_chapter": clue.introduced_chapter,
                "resolved_chapter": clue.resolved_chapter,
                "status": clue.status,
                "content": clue.content,
                "payoff_hint": clue.payoff_hint,
            },
        )
        linked = _match_character(clue.content, nodes)
        if linked:
            add_edge(linked, node_id, "伏笔", "clue")

    for arc in arcs or []:
        node_id = f"arc:{arc.id}"
        add_node(
            node_id,
            arc.title,
            "arc",
            {
                "arc_type": arc.arc_type,
                "chapter_start": arc.chapter_start,
                "chapter_end": arc.chapter_end,
                "goal": arc.goal,
                "conflict": arc.conflict,
                "payoff": arc.payoff,
                "status": arc.status,
            },
        )

    for scene in scenes or []:
        node_id = f"scene:{scene.id}"
        add_node(
            node_id,
            scene.title or f"第{scene.chapter_no}章场景{scene.scene_index}",
            "scene",
            {
                "chapter_no": scene.chapter_no,
                "scene_index": scene.scene_index,
                "pov": scene.pov,
                "location": scene.location,
                "goal": scene.goal,
                "obstacle": scene.obstacle,
                "conflict": scene.conflict,
                "turn": scene.turn,
                "hook": scene.hook,
            },
        )
        if scene.pov:
            character_id = f"character:{scene.pov}"
            add_node(character_id, scene.pov, "character")
            add_edge(character_id, node_id, "视角", "scene")
        matching_arc = _find_scene_arc(scene, arcs or [])
        if matching_arc:
            add_edge(f"arc:{matching_arc.id}", node_id, "包含", "arc_scene")

    return {
        "nodes": list(nodes.values()),
        "edges": edges[:240],
        "analysis": analyze_social_graph(list(nodes.values()), edges),
        "summary": {
            "characters": len([node for node in nodes.values() if node["kind"] == "character"]),
            "relations": len([edge for edge in edges if edge["kind"] == "relation"]),
            "facts": len([node for node in nodes.values() if node["kind"] == "fact"]),
            "clues": len([node for node in nodes.values() if node["kind"] == "clue"]),
            "arcs": len([node for node in nodes.values() if node["kind"] == "arc"]),
            "scenes": len([node for node in nodes.values() if node["kind"] == "scene"]),
        },
    }


def _short_label(text: str, limit: int = 28) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "..."


def _display_name_score(name: str) -> int:
    name = (name or "").strip()
    if len(name) < 2 or len(name) > 6:
        return -100
    bad_fragments = (
        "本片段",
        "结构",
        "节拍",
        "伏笔",
        "逻辑",
        "平日",
        "陶醉",
        "解释",
        "明显",
        "平台",
        "合理",
        "重要",
        "正常",
        "简单",
        "复杂",
        "成功",
        "失败",
        "时间",
        "地方",
        "东西",
        "事情",
        "问题",
        "声音",
        "目光",
        "身影",
        "动作",
        "力量",
        "气息",
        "心中",
        "眼前",
        "成功",
        "回头",
        "余裕",
        "何用",
        "水响",
        "水潭",
        "好为",
        "多谢",
        "严重",
        "方式",
        "平静",
        "荣华",
        "童年",
        "石头",
        "方法",
        "皮肤",
        "明白",
        "弟子",
        "王爷",
        "高手",
        "颜色",
        "张望",
        "金星",
        "宗师",
        "宣扬",
        "时刻",
        "元气",
        "方向",
        "应该",
        "宗主",
        "许多",
        "范围",
        "时辰",
    )
    if any(fragment in name for fragment in bad_fragments):
        return -100
    if any(char in name for char in "的得着过在了不没很又还与和及或而其此他她你我咱俺们是就都个从也吗只"):
        return -100
    if name.endswith(("吧", "日", "手", "扬", "刻", "色", "望", "星", "处", "由", "正", "潭", "为", "谢", "肤", "子", "白", "爷", "法", "点", "入", "无", "大", "高", "强", "起", "开", "里", "来", "去", "上", "下", "中", "前", "后", "边", "外", "内", "些", "界", "宗")):
        return -100

    score = 8
    if any(name.endswith(suffix) for suffix in ("散人", "真人", "道人", "老祖", "先生")):
        score += 18
    if len(name) in (2, 3):
        score += 6
    if name in {"李珣", "血散人", "阴散人", "玉散人", "灵机", "单智", "古音", "清虚真人"}:
        score += 40
    return score


def _match_character(text: str, nodes: Dict[str, Dict[str, Any]]) -> Optional[str]:
    for node_id, node in nodes.items():
        if node["kind"] == "character" and node["label"] and node["label"] in text:
            return node_id
    return None


def _find_scene_arc(scene: SceneCard, arcs: List[PlotArc]) -> Optional[PlotArc]:
    for arc in arcs:
        if arc.chapter_start <= scene.chapter_no <= arc.chapter_end:
            return arc
    return None
