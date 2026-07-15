from pathlib import Path
from typing import Any, Dict, Iterable

from sqlmodel import Session, select

from .graph import ranked_book_characters, ranked_book_relations
from .models import Chapter, Character, Clue, Fact, Relation, SourceBook, StyleProfile
from .utils import json_dumps, safe_json_loads


def export_book_report_markdown(session: Session, book_id: int, output_dir: Path) -> Path:
    """
    生成拆书报告Markdown文件

    RAG策略: 场景1 - 拆书报告生成
    - 使用SQL直接查询结构化数据（不走RAG）
    - 优点: 快速、确定性、完整
    - 适用: 需要完整数据的报告导出
    """
    book = session.get(SourceBook, book_id)
    if not book:
        raise ValueError("Book not found.")

    # 直接SQL查询，无需向量检索
    chapters = session.exec(
        select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.chapter_index)
    ).all()
    characters = ranked_book_characters(session, book_id, limit=160)
    relations = ranked_book_relations(session, book_id, {item.name for item in characters}, limit=240)
    fact_query = select(Fact).where(Fact.book_id == book_id)
    clue_query = select(Clue).where(Clue.book_id == book_id)
    if book.active_analysis_run_id:
        fact_query = fact_query.where(Fact.analysis_run_id == book.active_analysis_run_id)
        clue_query = clue_query.where(Clue.analysis_run_id == book.active_analysis_run_id)
    facts = session.exec(fact_query.order_by(Fact.chapter_no, Fact.id)).all()
    clues = session.exec(clue_query.order_by(Clue.introduced_chapter, Clue.id)).all()

    safe_title = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in book.title)[:60] or f"book_{book_id}"
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{safe_title}_拆书报告.md"

    style_query = select(StyleProfile).where(StyleProfile.book_id == book_id)
    if book.active_analysis_run_id:
        style_query = style_query.where(StyleProfile.run_id == book.active_analysis_run_id)
    style_record = session.exec(style_query.order_by(StyleProfile.id.desc())).first()
    style_profile = safe_json_loads(style_record.raw_json, {}) if style_record else safe_json_loads(book.style_profile_json, {})
    style_lessons = safe_json_loads(style_record.lessons_json, []) if style_record else []
    strategy = style_profile.get("analysis_strategy", {}) if isinstance(style_profile, dict) else {}
    arc_summaries = _record_list(style_profile.get("arc_summaries", [])) if isinstance(style_profile, dict) else []
    story_overview = style_profile.get("story_overview", {}) if isinstance(style_profile, dict) else {}
    protagonist_emotional_story = style_profile.get("protagonist_emotional_story", {}) if isinstance(style_profile, dict) else {}
    worldbuilding = style_profile.get("worldbuilding", {}) if isinstance(style_profile, dict) else {}
    golden_finger = style_profile.get("golden_finger", {}) if isinstance(style_profile, dict) else {}
    author_style = style_profile.get("author_style", {}) if isinstance(style_profile, dict) else {}
    reusable_skill = style_profile.get("reusable_skill", {}) if isinstance(style_profile, dict) else {}
    style_rows = [
        {"维度": "整体语气", "内容": style_profile.get("tone", "") if isinstance(style_profile, dict) else ""},
        {"维度": "节奏", "内容": style_profile.get("pacing", "") if isinstance(style_profile, dict) else ""},
        {"维度": "句式", "内容": style_profile.get("sentence", "") if isinstance(style_profile, dict) else ""},
        {"维度": "钩子", "内容": "；".join(_text_list(style_profile.get("hooks", []))) if isinstance(style_profile, dict) else ""},
        {"维度": "冲突", "内容": "；".join(_text_list(style_profile.get("conflicts", []))) if isinstance(style_profile, dict) else ""},
        {"维度": "爽点", "内容": "；".join(_text_list(style_profile.get("reader_rewards", []))) if isinstance(style_profile, dict) else ""},
    ]
    lines = [
        f"# {book.title} 拆书报告",
        "",
        "## 基础信息",
        f"- 文件：{book.filename}",
        f"- 状态：{book.status}",
        f"- 字数：{book.word_count}",
        f"- 章节数：{book.chapter_count}",
        "",
        "## 全局总结",
        book.summary or "尚未生成全书总结。",
        "",
        "## 主编核心拆书卡",
        "",
        "### 讲了什么故事",
        *_dict_lines(story_overview),
        "",
        "### 主角情感故事",
        *_dict_lines(protagonist_emotional_story),
        "",
        "### 世界观",
        *_dict_lines(worldbuilding),
        "",
        "### 金手指 / 核心能力",
        *_dict_lines(golden_finger),
        "",
        "### 作者文风",
        *_dict_lines(author_style),
        "",
        "### 可复用 Skill",
        *_dict_lines(reusable_skill),
        "",
        "## 拆书策略",
        f"- 模式：{strategy.get('mode', '未记录') if isinstance(strategy, dict) else '未记录'}",
        f"- 深度：{strategy.get('depth', '未记录') if isinstance(strategy, dict) else '未记录'}",
        f"- 分段字数：{strategy.get('chunk_chars', '未记录') if isinstance(strategy, dict) else '未记录'}",
        f"- 阶段跨度：{strategy.get('arc_chapters', '未记录') if isinstance(strategy, dict) else '未记录'}章",
        "",
        "## 文风特征卡",
        *_table(["维度", "内容"], style_rows),
        "",
        "## 阶段拆解",
        "",
        *(_stage_lines(arc_summaries) if arc_summaries else ["暂无阶段拆解数据。"]),
        "",
        "## 高层写作样本",
        "",
        *([f"- {lesson}" for lesson in style_lessons] if style_lessons else ["暂无数据。"]),
        "",
        "## 章节摘要",
        "",
    ]
    for chapter in chapters:
        lines.extend(
            [
                f"### 第{chapter.chapter_index}章 {chapter.title}",
                "",
                chapter.summary or "尚未生成摘要。",
                "",
            ]
        )

    lines.extend(["## 人物", ""])
    lines.extend(_table(["姓名", "定位", "动机", "状态", "首次出现"], [
        {
            "姓名": item.name,
            "定位": item.role,
            "动机": item.motivation,
            "状态": item.state,
            "首次出现": item.first_seen,
        }
        for item in characters
    ]))

    lines.extend(["", "## 关系", ""])
    lines.extend(_table(["人物A", "关系", "人物B", "证据"], [
        {
            "人物A": item.source_name,
            "关系": item.relation_type,
            "人物B": item.target_name,
            "证据": item.evidence,
        }
        for item in relations
    ]))

    lines.extend(["", "## 事实账本", ""])
    lines.extend(_table(["章节", "类型", "内容", "状态", "证据"], [
        {
            "章节": item.chapter_no or "",
            "类型": item.fact_type,
            "内容": item.content,
            "状态": item.status,
            "证据": item.evidence,
        }
        for item in facts
    ]))

    lines.extend(["", "## 伏笔账本", ""])
    lines.extend(_table(["引入章节", "回收章节", "状态", "内容", "回收提示"], [
        {
            "引入章节": item.introduced_chapter or "",
            "回收章节": item.resolved_chapter or "",
            "状态": item.status,
            "内容": item.content,
            "回收提示": item.payoff_hint,
        }
        for item in clues
    ]))

    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def _table(headers: list[str], rows: Iterable[Dict[str, Any]]) -> list[str]:
    rows = list(rows)
    if not rows:
        return ["暂无数据。"]

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(header, "")) for header in headers) + " |")
    return lines


def _cell(value: Any) -> str:
    text = str(value or "").replace("\n", " ").replace("|", "\\|")
    return text[:500]


def _record_list(value: Any) -> list[Dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, str):
            result.append(item)
        elif isinstance(item, dict):
            result.append(str(item.get("title") or item.get("summary") or item.get("content") or ""))
        else:
            result.append(str(item))
    return [item for item in result if item]


def _dict_lines(value: Any) -> list[str]:
    if not isinstance(value, dict) or not value:
        return ["暂无数据。"]
    lines: list[str] = []
    for key, item in value.items():
        label = _label(key)
        if isinstance(item, list):
            if item:
                lines.append(f"- **{label}**：" + "；".join(str(part) for part in item if str(part).strip()))
            else:
                lines.append(f"- **{label}**：")
        elif isinstance(item, dict):
            nested = "；".join(f"{_label(nested_key)}：{nested_value}" for nested_key, nested_value in item.items())
            lines.append(f"- **{label}**：{nested}")
        else:
            lines.append(f"- **{label}**：{item}")
    return lines or ["暂无数据。"]


def _label(key: Any) -> str:
    labels = {
        "what_story": "故事",
        "story_type": "类型",
        "core_conflict": "核心冲突",
        "reader_promise": "读者承诺",
        "protagonist": "主角",
        "outer_goal": "外在目标",
        "inner_need": "内在需求",
        "emotional_arc": "情感弧",
        "key_relationships": "关键关系",
        "turning_points": "关键转折",
        "world_type": "世界类型",
        "rules": "规则",
        "power_structure": "势力结构",
        "daily_texture": "日常质感",
        "freshness": "新鲜点",
        "risks": "风险",
        "name": "名称",
        "trigger": "触发",
        "costs": "代价",
        "growth_path": "成长路径",
        "story_function": "故事功能",
        "voice": "声音",
        "narration": "叙述",
        "dialogue": "对话",
        "pacing": "节奏",
        "description": "描写",
        "signature_moves": "标志写法",
        "use_when": "使用场景",
        "steps": "步骤",
        "prompt_template": "提示词模板",
        "avoid": "避坑",
    }
    return labels.get(str(key), str(key))


def _stage_lines(arcs: list[Dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for arc in arcs:
        lines.extend(
            [
                f"### 第{arc.get('chapter_start', '?')}-{arc.get('chapter_end', '?')}章 {arc.get('title', '阶段推进')}",
                "",
                str(arc.get("summary", "暂无摘要。")),
                "",
            ]
        )
        for label, key in [("关键事件", "major_events"), ("人物弧", "character_arcs"), ("因果逻辑", "logic_chain"), ("开放伏笔", "open_clues"), ("写作方法", "writing_lessons")]:
            values = _text_list(arc.get(key, []))[:8]
            if key == "character_arcs":
                values = [value for value in values if _looks_like_character_line(value)][:8]
            if values:
                lines.append(f"**{label}**")
                lines.extend(f"- {value}" for value in values)
                lines.append("")
    return lines


def _looks_like_character_line(value: str) -> bool:
    name = value.split("：", 1)[0].strip()
    if len(name) < 2 or len(name) > 6:
        return False
    bad = {"陶醉", "解释", "成功", "罗剑令", "方式", "平静", "元气", "方向", "时辰", "弟子", "王爷", "宗主"}
    if name in bad:
        return False
    if any(char in name for char in "的得着过在了不没很又还与和及或而其此他她你我咱俺们是就都个从也只"):
        return False
    return True
