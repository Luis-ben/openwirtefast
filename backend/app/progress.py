import math
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .models import ChapterPlan, Clue, Draft, Fact, PlotArc, SceneCard, WritingProject


def project_board(session: Session, project_id: int) -> Dict[str, Any]:
    project = session.get(WritingProject, project_id)
    if not project:
        raise ValueError("Project not found.")

    drafts = _latest_drafts(session, project_id)
    plans = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id).order_by(ChapterPlan.chapter_no)
    ).all()
    arcs = session.exec(
        select(PlotArc).where(PlotArc.project_id == project_id).order_by(PlotArc.order_index, PlotArc.chapter_start)
    ).all()
    scenes = session.exec(
        select(SceneCard).where(SceneCard.project_id == project_id).order_by(SceneCard.chapter_no, SceneCard.scene_index)
    ).all()
    facts = session.exec(select(Fact).where(Fact.project_id == project_id).order_by(Fact.chapter_no, Fact.id)).all()
    clues = session.exec(
        select(Clue).where(Clue.project_id == project_id).order_by(Clue.introduced_chapter, Clue.id)
    ).all()

    chapter_span = _chapter_span(project, arcs, plans, drafts)
    latest_chapter = max([draft.chapter_no for draft in drafts] or [0])
    next_chapter = _next_missing_chapter(drafts)
    total_words = sum(draft.word_count or len(draft.content) for draft in drafts)
    target_words = project.target_words or 0
    avg_words = int(total_words / len(drafts)) if drafts else 0
    estimated_target_chapters = project.target_chapters or _estimated_target_chapters(target_words, avg_words, chapter_span)

    arc_rows = _arc_rows(arcs, plans, drafts, scenes, facts, clues, latest_chapter, next_chapter)
    small_stories = _small_story_rows(arcs, plans, drafts, scenes, clues, chapter_span, next_chapter)
    active_arc = _active_item(arc_rows, next_chapter)
    active_small_story = _active_item(small_stories, next_chapter)
    risks = _board_risks(drafts, plans, clues, arc_rows, small_stories)

    return {
        "project_id": project_id,
        "project": {
            "title": project.title,
            "genre": project.genre,
            "target_words": target_words,
            "target_chapters": project.target_chapters,
            "status": project.status,
        },
        "metrics": {
            "draft_count": len(drafts),
            "planned_count": len(plans),
            "scene_count": len(scenes),
            "total_words": total_words,
            "target_words": target_words,
            "avg_words_per_chapter": avg_words,
            "latest_chapter": latest_chapter,
            "next_chapter": next_chapter,
            "estimated_target_chapters": estimated_target_chapters,
            "word_completion": _ratio(total_words, target_words) if target_words else 0,
            "chapter_completion": _ratio(len(drafts), estimated_target_chapters) if estimated_target_chapters else 0,
            "open_clue_count": len([clue for clue in clues if clue.status == "open"]),
        },
        "active_arc": active_arc,
        "active_small_story": active_small_story,
        "arcs": arc_rows,
        "small_stories": small_stories,
        "next_actions": _next_actions(next_chapter, active_arc, active_small_story, risks),
        "risks": risks,
    }


def _arc_rows(
    arcs: List[PlotArc],
    plans: List[ChapterPlan],
    drafts: List[Draft],
    scenes: List[SceneCard],
    facts: List[Fact],
    clues: List[Clue],
    latest_chapter: int,
    next_chapter: int,
) -> List[Dict[str, Any]]:
    rows = []
    for arc in arcs:
        chapter_count = max(1, arc.chapter_end - arc.chapter_start + 1)
        range_plans = [plan for plan in plans if arc.chapter_start <= plan.chapter_no <= arc.chapter_end]
        range_drafts = [draft for draft in drafts if arc.chapter_start <= draft.chapter_no <= arc.chapter_end]
        range_scenes = [scene for scene in scenes if arc.chapter_start <= scene.chapter_no <= arc.chapter_end]
        range_facts = [fact for fact in facts if fact.chapter_no and arc.chapter_start <= fact.chapter_no <= arc.chapter_end]
        range_clues = [
            clue
            for clue in clues
            if clue.introduced_chapter and arc.chapter_start <= clue.introduced_chapter <= arc.chapter_end
        ]
        missing = _missing_chapters(arc.chapter_start, arc.chapter_end, range_drafts)
        rows.append(
            {
                "id": arc.id,
                "title": arc.title,
                "arc_type": arc.arc_type,
                "chapter_start": arc.chapter_start,
                "chapter_end": arc.chapter_end,
                "goal": arc.goal,
                "conflict": arc.conflict,
                "payoff": arc.payoff,
                "summary": arc.summary,
                "promise": arc.promise,
                "escalation": arc.escalation,
                "emotional_turn": arc.emotional_turn,
                "parent_title": arc.parent_title,
                "plan_version": arc.plan_version,
                "planned_count": len(range_plans),
                "draft_count": len(range_drafts),
                "scene_count": len(range_scenes),
                "fact_count": len(range_facts),
                "open_clue_count": len([clue for clue in range_clues if clue.status == "open"]),
                "word_count": sum(draft.word_count or len(draft.content) for draft in range_drafts),
                "completion": _ratio(len(range_drafts), chapter_count),
                "missing_chapters": missing[:12],
                "next_chapter": missing[0] if missing else None,
                "status": _arc_status(arc.chapter_start, arc.chapter_end, latest_chapter, next_chapter, range_drafts),
            }
        )
    return rows


def _small_story_rows(
    arcs: List[PlotArc],
    plans: List[ChapterPlan],
    drafts: List[Draft],
    scenes: List[SceneCard],
    clues: List[Clue],
    chapter_span: int,
    next_chapter: int,
) -> List[Dict[str, Any]]:
    explicit = [arc for arc in arcs if arc.arc_type in {"minor", "branch", "instance", "small"}]
    source_ranges = explicit or _synthetic_small_story_ranges(arcs, chapter_span)
    rows = []
    for index, item in enumerate(source_ranges, start=1):
        if isinstance(item, PlotArc):
            title = item.title
            start = item.chapter_start
            end = item.chapter_end
            parent = item.parent_title or _parent_arc_title(item, arcs)
        else:
            title = item["title"]
            start = item["chapter_start"]
            end = item["chapter_end"]
            parent = item.get("parent_arc", "")
        chapter_count = max(1, end - start + 1)
        range_drafts = [draft for draft in drafts if start <= draft.chapter_no <= end]
        range_plans = [plan for plan in plans if start <= plan.chapter_no <= end]
        range_scenes = [scene for scene in scenes if start <= scene.chapter_no <= end]
        range_clues = [clue for clue in clues if clue.introduced_chapter and start <= clue.introduced_chapter <= end]
        missing = _missing_chapters(start, end, range_drafts)
        rows.append(
            {
                "title": title or f"小故事 {index}",
                "parent_arc": parent,
                "chapter_start": start,
                "chapter_end": end,
                "planned_count": len(range_plans),
                "draft_count": len(range_drafts),
                "scene_count": len(range_scenes),
                "hook_count": len([scene for scene in range_scenes if scene.hook]),
                "open_clue_count": len([clue for clue in range_clues if clue.status == "open"]),
                "key_scenes": [scene.title for scene in range_scenes[:4] if scene.title],
                "completion": _ratio(len(range_drafts), chapter_count),
                "missing_chapters": missing[:8],
                "next_chapter": missing[0] if missing else None,
                "status": "active" if start <= next_chapter <= end else ("done" if not missing else "planned"),
            }
        )
    return rows


def _synthetic_small_story_ranges(arcs: List[PlotArc], chapter_span: int) -> List[Dict[str, Any]]:
    major_arcs = [arc for arc in arcs if arc.arc_type in {"major", "volume", "main"}] or arcs
    if not major_arcs:
        major_arcs = [PlotArc(project_id=0, title="第一大故事", chapter_start=1, chapter_end=max(5, chapter_span))]
    ranges: List[Dict[str, Any]] = []
    for arc in major_arcs:
        start = arc.chapter_start
        index = 1
        while start <= arc.chapter_end:
            end = min(arc.chapter_end, start + 4)
            ranges.append(
                {
                    "title": f"{arc.title} · 小故事{index}",
                    "parent_arc": arc.title,
                    "chapter_start": start,
                    "chapter_end": end,
                }
            )
            start = end + 1
            index += 1
    return ranges


def _board_risks(
    drafts: List[Draft],
    plans: List[ChapterPlan],
    clues: List[Clue],
    arc_rows: List[Dict[str, Any]],
    small_stories: List[Dict[str, Any]],
) -> List[str]:
    risks: List[str] = []
    draft_chapters = {draft.chapter_no for draft in drafts}
    plan_chapters = {plan.chapter_no for plan in plans}
    if draft_chapters:
        gaps = [chapter for chapter in range(min(draft_chapters), max(draft_chapters) + 1) if chapter not in draft_chapters]
        if gaps:
            risks.append(f"正文章节存在缺口：{gaps[:12]}")
    planned_without_draft = sorted(plan_chapters - draft_chapters)
    if planned_without_draft:
        risks.append(f"已有章纲但未生成正文：{planned_without_draft[:12]}")
    open_clues = [clue for clue in clues if clue.status == "open"]
    if len(open_clues) >= 10:
        risks.append("开放伏笔较多，下一阶段应安排推进或回收。")
    for row in arc_rows:
        if row["status"] == "writing" and row["open_clue_count"] >= 5:
            risks.append(f"{row['title']} 的开放伏笔偏多。")
    for row in small_stories:
        if row["status"] == "active" and row["scene_count"] == 0:
            risks.append(f"{row['title']} 缺少场景卡，容易写散。")
    return risks[:12]


def _next_actions(
    next_chapter: int,
    active_arc: Optional[Dict[str, Any]],
    active_small_story: Optional[Dict[str, Any]],
    risks: List[str],
) -> List[str]:
    actions = [f"优先完成第 {next_chapter} 章章纲、细纲和正文，并在章末更新摘要、事实和伏笔。"]
    if active_arc:
        actions.append(f"当前大故事是“{active_arc['title']}”，本章要服务目标：{active_arc.get('goal') or '推进主线目标'}。")
    if active_small_story:
        actions.append(
            f"当前小故事范围为第 {active_small_story['chapter_start']}-{active_small_story['chapter_end']} 章，保持3-8章内有起承转合和阶段兑现。"
        )
    if risks:
        actions.append(f"优先处理风险：{risks[0]}")
    return actions[:6]


def _chapter_span(
    project: WritingProject,
    arcs: List[PlotArc],
    plans: List[ChapterPlan],
    drafts: List[Draft],
) -> int:
    candidates = [arc.chapter_end for arc in arcs] + [plan.chapter_no for plan in plans] + [draft.chapter_no for draft in drafts]
    if candidates:
        return max(candidates)
    if project.target_words:
        return max(5, math.ceil(project.target_words / 2000))
    return 5


def _estimated_target_chapters(target_words: int, avg_words: int, chapter_span: int) -> int:
    if target_words <= 0:
        return max(chapter_span, 1)
    words_per_chapter = avg_words if avg_words >= 800 else 2000
    return max(chapter_span, math.ceil(target_words / words_per_chapter))


def _latest_drafts(session: Session, project_id: int) -> List[Draft]:
    drafts = session.exec(
        select(Draft).where(Draft.project_id == project_id).order_by(Draft.chapter_no, Draft.version, Draft.id)
    ).all()
    latest: Dict[int, Draft] = {}
    for draft in drafts:
        current = latest.get(draft.chapter_no)
        if current is None or (draft.version, draft.id or 0) >= (current.version, current.id or 0):
            latest[draft.chapter_no] = draft
    return [latest[key] for key in sorted(latest)]


def _next_missing_chapter(drafts: List[Draft]) -> int:
    chapters = {draft.chapter_no for draft in drafts}
    chapter = 1
    while chapter in chapters:
        chapter += 1
    return chapter


def _missing_chapters(start: int, end: int, drafts: List[Draft]) -> List[int]:
    chapters = {draft.chapter_no for draft in drafts}
    return [chapter for chapter in range(start, end + 1) if chapter not in chapters]


def _arc_status(start: int, end: int, latest_chapter: int, next_chapter: int, drafts: List[Draft]) -> str:
    if len({draft.chapter_no for draft in drafts}) >= max(1, end - start + 1):
        return "done"
    if start <= next_chapter <= end or (start <= latest_chapter <= end):
        return "writing"
    if end < latest_chapter:
        return "missing"
    return "planned"


def _active_item(rows: List[Dict[str, Any]], chapter_no: int) -> Optional[Dict[str, Any]]:
    for row in rows:
        if int(row.get("chapter_start", 0) or 0) <= chapter_no <= int(row.get("chapter_end", 0) or 0):
            return row
    return None


def _parent_arc_title(arc: PlotArc, arcs: List[PlotArc]) -> str:
    for parent in arcs:
        if parent.id == arc.id:
            continue
        if parent.arc_type in {"major", "volume", "main"} and parent.chapter_start <= arc.chapter_start <= parent.chapter_end:
            return parent.title
    return ""


def _ratio(value: int, total: int) -> int:
    if total <= 0:
        return 0
    return min(100, int(round(value / total * 100)))
