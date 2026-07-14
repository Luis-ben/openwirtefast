import re
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .models import Character, Draft, Fact, PlotArc, Relation, WritingProject


def character_task_board(
    session: Session,
    project_id: int,
    before_chapter: Optional[int] = None,
) -> Dict[str, Any]:
    project = session.get(WritingProject, project_id)
    if not project:
        raise ValueError("Project not found.")

    characters = session.exec(select(Character).where(Character.project_id == project_id).order_by(Character.id)).all()
    relations = session.exec(select(Relation).where(Relation.project_id == project_id).order_by(Relation.id)).all()
    arcs = session.exec(
        select(PlotArc).where(PlotArc.project_id == project_id).order_by(PlotArc.order_index, PlotArc.chapter_start)
    ).all()
    facts = session.exec(select(Fact).where(Fact.project_id == project_id).order_by(Fact.chapter_no, Fact.id)).all()
    drafts = session.exec(select(Draft).where(Draft.project_id == project_id).order_by(Draft.chapter_no, Draft.version)).all()
    if before_chapter is not None:
        characters = [item for item in characters if _marker_before(item.first_seen, before_chapter)]
        relations = [
            item
            for item in relations
            if item.chapter_start is None or item.chapter_start < before_chapter
        ]
        facts = [
            item
            for item in facts
            if item.chapter_no is None or item.chapter_no < before_chapter
        ]
        drafts = [item for item in drafts if item.chapter_no < before_chapter]
    latest = _latest_draft_by_chapter(drafts)

    tasks = [_character_task(project, character, relations, arcs, facts, latest) for character in characters]
    protagonist_name = _protagonist_name(project.protagonist)
    if protagonist_name and not any(task["name"] == protagonist_name for task in tasks):
        tasks.insert(
            0,
            {
                "name": protagonist_name,
                "role": "主角",
                "narrative_task": "推动主线目标，承担读者代入和阶段兑现。",
                "arc_focus": _active_arc_title(arcs),
                "motivation": project.requirements[:120],
                "current_state": "待写作推进",
                "relations": [],
                "next_use": "下一章应明确目标、阻碍、选择和章末推进点。",
                "risk": "主角动机尚未沉淀到人物表，建议在正文后更新人物状态。",
            },
        )

    return {
        "project_id": project_id,
        "protagonist": protagonist_name,
        "tasks": tasks,
        "summary": {
            "character_count": len(tasks),
            "relation_count": len(relations),
            "arc_count": len(arcs),
            "missing_motivation": len([task for task in tasks if not task.get("motivation")]),
            "missing_state": len([task for task in tasks if not task.get("current_state")]),
        },
        "next_actions": _next_actions(tasks),
    }


def _character_task(
    project: WritingProject,
    character: Character,
    relations: List[Relation],
    arcs: List[PlotArc],
    facts: List[Fact],
    drafts: List[Draft],
) -> Dict[str, Any]:
    related = [
        relation
        for relation in relations
        if relation.source_name == character.name or relation.target_name == character.name
    ]
    fact_hits = [fact for fact in facts if character.name and character.name in fact.content]
    draft_hits = [draft for draft in drafts if character.name and character.name in (draft.summary + draft.content[:600])]
    role = character.role or _infer_role(project, character.name, related)
    narrative_task = _narrative_task(role, character, related, fact_hits)
    arc_focus = _arc_focus(character, arcs, fact_hits, draft_hits)
    current_state = character.state or _latest_state_from_facts(fact_hits)
    next_use = _next_use(role, character, arc_focus, related)
    risk = _risk(character, related, fact_hits)

    return {
        "name": character.name,
        "role": role,
        "narrative_task": narrative_task,
        "arc_focus": arc_focus,
        "motivation": character.motivation,
        "current_state": current_state,
        "first_seen": character.first_seen,
        "relations": [
            {
                "with": relation.target_name if relation.source_name == character.name else relation.source_name,
                "type": relation.relation_type,
                "evidence": relation.evidence,
            }
            for relation in related[:8]
        ],
        "recent_evidence": [fact.content for fact in fact_hits[-3:]],
        "next_use": next_use,
        "risk": risk,
    }


def _infer_role(project: WritingProject, name: str, relations: List[Relation]) -> str:
    if project.protagonist and name in project.protagonist:
        return "主角"
    relation_text = " ".join(relation.relation_type for relation in relations)
    if any(word in relation_text for word in ["敌", "仇", "反派", "追查", "压迫"]):
        return "对手"
    if any(word in relation_text for word in ["盟友", "伙伴", "青梅", "朋友", "师"]):
        return "盟友"
    return "关键人物"


def _narrative_task(role: str, character: Character, relations: List[Relation], facts: List[Fact]) -> str:
    text = f"{role} {character.notes} {character.motivation} " + " ".join(relation.relation_type for relation in relations)
    if "主角" in text:
        return "推动主线目标，承担选择、成长和阶段兑现。"
    if any(word in text for word in ["敌", "反派", "压迫", "追查", "对手"]):
        return "制造外部压力，逼迫主角暴露能力、付出代价或做出选择。"
    if any(word in text for word in ["盟友", "伙伴", "朋友", "青梅", "师"]):
        return "提供支援、信息差或情感牵引，同时带出支线压力。"
    if any("秘密" in fact.content or "暗号" in fact.content or "线索" in fact.content for fact in facts):
        return "持有秘密或关键线索，用于悬念推进和伏笔回收。"
    return "承担支线推进、信息补充或关系变化。"


def _arc_focus(character: Character, arcs: List[PlotArc], facts: List[Fact], drafts: List[Draft]) -> str:
    evidence = " ".join([fact.content for fact in facts] + [draft.summary for draft in drafts[-3:]])
    for arc in arcs:
        if character.name and character.name in f"{arc.title} {arc.goal} {arc.conflict} {arc.payoff} {evidence}":
            return arc.title
    return _active_arc_title(arcs)


def _active_arc_title(arcs: List[PlotArc]) -> str:
    for arc in arcs:
        if arc.status in {"writing", "active", "planned"}:
            return arc.title
    return arcs[0].title if arcs else "主线"


def _latest_state_from_facts(facts: List[Fact]) -> str:
    for fact in reversed(facts):
        if fact.fact_type in {"人物", "状态", "关系", "时间线"}:
            return fact.content
    return ""


def _next_use(role: str, character: Character, arc_focus: str, relations: List[Relation]) -> str:
    if "主角" in role:
        return f"在“{arc_focus}”中给出明确行动目标、阻碍和选择。"
    if any("敌" in relation.relation_type or "对手" in relation.relation_type for relation in relations):
        return f"在“{arc_focus}”中制造压力或信息差，推动章末钩子。"
    if relations:
        return f"通过与{relations[0].target_name if relations[0].source_name == character.name else relations[0].source_name}的关系变化推动支线。"
    return f"在“{arc_focus}”中补充动机、状态或关键线索。"


def _risk(character: Character, relations: List[Relation], facts: List[Fact]) -> str:
    if not character.motivation:
        return "缺少明确动机，后续写作可能变成工具人。"
    if not character.state and not facts:
        return "缺少当前状态，容易出现前后记忆错乱。"
    if not relations and character.role != "主角":
        return "关系网较弱，建议绑定主角、对手或势力。"
    return ""


def _next_actions(tasks: List[Dict[str, Any]]) -> List[str]:
    actions = []
    weak = [task for task in tasks if task.get("risk")]
    if weak:
        actions.append(f"优先补强 {weak[0]['name']}：{weak[0]['risk']}")
    protagonist = next((task for task in tasks if "主角" in task.get("role", "")), None)
    if protagonist:
        actions.append(f"下一章让 {protagonist['name']} 承担清晰目标和选择。")
    pressure = next((task for task in tasks if "压力" in task.get("narrative_task", "")), None)
    if pressure:
        actions.append(f"安排 {pressure['name']} 制造阻碍或信息差。")
    return actions or ["继续更新人物动机、关系和章末状态。"]


def _latest_draft_by_chapter(drafts: List[Draft]) -> List[Draft]:
    latest: Dict[int, Draft] = {}
    for draft in drafts:
        current = latest.get(draft.chapter_no)
        if current is None or (draft.version, draft.id or 0) >= (current.version, current.id or 0):
            latest[draft.chapter_no] = draft
    return [latest[key] for key in sorted(latest)]


def _protagonist_name(value: str) -> str:
    text = str(value or "").strip()
    return re.split(r"[，,、；;（(\s]", text, maxsplit=1)[0][:30] if text else ""


def _marker_before(value: str, chapter_no: int) -> bool:
    if not str(value or "").strip():
        return True
    try:
        return int(str(value).strip()) < chapter_no
    except ValueError:
        return True
