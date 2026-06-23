from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .analyzer import persist_extractions
from .character_tasks import character_task_board
from .llm import LLMClient
from .market import project_market_reference
from .models import (
    Character,
    ChapterPlan,
    Clue,
    Draft,
    Fact,
    QualityReport,
    Relation,
    PlotArc,
    SceneCard,
    SourceBook,
    TrendSnapshot,
    WritingProject,
    now_utc,
)
from .presets import get_preset, preset_instruction
from .progress import project_board
from .rag import MemoryIndex, search_project_memory
from .schemas import QualityCheckSchema
from .utils import count_cjk_words, json_dumps, safe_json_loads


SYSTEM_WRITER = """你是中文商业长篇小说策划与写作 Agent。
必须坚持原创，不复刻具体作者表达，不引用参考文本原句。
输出要服务长篇连载：全局一致、人物动机清晰、章节目标明确、每章结尾有推进。"""


async def plan_project_from_material(
    session: Session,
    material: str,
    title_hint: str = "",
    trend_snapshot_id: Optional[int] = None,
    style_reference_book_id: Optional[int] = None,
    preset_id: str = "",
    target_words: int = 300000,
) -> WritingProject:
    llm = LLMClient()
    style = _style_reference(session, style_reference_book_id)
    trend = _trend_reference(session, trend_snapshot_id)
    preset = _preset_reference(preset_id)
    prompt = f"""请把用户提供的故事素材、话本、片段或灵感，规划成一个原创长篇网文项目，输出 JSON：
{{
  "title": "项目标题",
  "genre": "题材分类",
  "audience": "目标受众",
  "protagonist": "主角设定",
  "requirements": "写作要求，包含故事卖点、爽点、视角、节奏和必须保留元素",
  "taboo": "禁忌和需要避免的内容",
  "bible": "创作圣经：题材定位、核心欲望、世界观规则、主要势力、人物关系、主题承诺、文风方向",
  "outline": "全书大纲：按大故事/分卷组织，每个大故事下包含3-8章小故事节奏",
  "plot_arcs": [{{"arc_type":"major/minor/branch/instance","title":"故事线","chapter_start":1,"chapter_end":8,"goal":"目标","conflict":"冲突","payoff":"兑现"}}],
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"初始状态"}}],
  "facts": [{{"type":"世界观/规则/人物","content":"事实"}}],
  "clues": [{{"content":"长线伏笔","payoff_hint":"回收方向"}}]
}}

硬性要求：
- 必须原创规划，不照搬素材中的具体长段表达。
- 如果素材很散，要主动补齐主角目标、冲突、阶段奖励、伏笔和大故事结构。
- 保持适合长篇连载：每3-8章一个小故事，每15-30章一个大故事。
- 输出只使用合法 JSON。

标题提示：{title_hint}
目标字数：{target_words}

素材：
{material[:12000]}

趋势分析：
{trend}

题材/风格模板：
{preset}

参考文风特征：
{style}"""
    fallback_title = title_hint or "素材规划项目"
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback={
            "title": fallback_title,
            "genre": "都市奇幻",
            "audience": "中文网文读者",
            "protagonist": "主角",
            "requirements": "根据素材建立强目标、持续冲突、阶段爽点和章末钩子。",
            "taboo": "避免照搬素材原句和未授权文本表达。",
            "bible": "素材规划创作圣经：主角在高压事件中获得核心线索，围绕身份秘密、阶段升级、势力对抗和真相反转推进。",
            "outline": "第一大故事：目标建立与压力升级。第二大故事：扩大冲突与阵营。第三大故事：真相反转与阶段胜利。",
            "plot_arcs": [
                {
                    "arc_type": "major",
                    "title": "第一大故事：目标建立与压力升级",
                    "chapter_start": 1,
                    "chapter_end": 20,
                    "goal": "主角获得核心线索并明确长期目标",
                    "conflict": "身份秘密、外部追查与资源压力同时逼近",
                    "payoff": "完成第一次阶段胜利，并揭开更大真相",
                }
            ],
            "characters": [],
            "facts": [],
            "clues": [],
        },
        temperature=0.45,
    )
    protagonist = _project_protagonist(data, material)
    project = WritingProject(
        title=str(data.get("title") or fallback_title),
        genre=str(data.get("genre") or ""),
        audience=str(data.get("audience") or ""),
        protagonist=protagonist,
        requirements=str(data.get("requirements") or material[:2000]),
        taboo=str(data.get("taboo") or "避免照搬素材原文。"),
        target_words=target_words,
        style_reference_book_id=style_reference_book_id,
        bible=str(data.get("bible") or ""),
        outline=str(data.get("outline") or ""),
        status="outlined",
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    persist_plot_arcs(session, project.id, data.get("plot_arcs", []))
    persist_extractions(session, project_id=project.id, data=data)
    ensure_project_protagonist(session, project, material)
    project.updated_at = now_utc()
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


async def polish_project_material(
    session: Session,
    material: str,
    title_hint: str = "",
    genre: str = "",
    world_type: str = "",
    world_map: str = "",
    writing_style: str = "",
    preset_id: str = "",
    trend_snapshot_id: Optional[int] = None,
    style_reference_book_id: Optional[int] = None,
    target_words: int = 300000,
    chapter_count: int = 120,
) -> Dict[str, Any]:
    llm = LLMClient()
    trend = _trend_reference(session, trend_snapshot_id)
    style = _style_reference(session, style_reference_book_id)
    preset = _preset_reference(preset_id)
    fallback = _fallback_polished_material(
        material=material,
        title_hint=title_hint,
        genre=genre,
        world_type=world_type,
        world_map=world_map,
        writing_style=writing_style,
        target_words=target_words,
        chapter_count=chapter_count,
    )
    prompt = f"""请把用户输入的一段小说灵感润色、扩展成可直接进入长篇规划的原创素材，输出 JSON：
{{
  "title_candidates": ["标题1", "标题2", "标题3"],
  "expanded_material": "扩展后的故事素材，保留用户核心想法，补齐主角目标、冲突、阶段爽点、长线悬念、世界规则和情绪方向",
  "core_hook": "一句话核心钩子",
  "world_setup": "世界/底图/规则",
  "character_seeds": ["主角", "对手", "盟友"],
  "plot_engine": "驱动长篇连载的核心机制",
  "selling_points": ["卖点"],
  "risks": ["需要避免的问题"],
  "requirements_block": "可粘入项目写作要求的结构化要求",
  "next_questions": ["后续可追问的问题"]
}}

硬性要求：
- 必须原创，不复刻具体作者表达或榜单作品设定。
- 不要把素材写成完整正文，而是扩展成可规划的项目素材。
- 适配长篇连载：每3-8章小故事、每15-30章大故事，保留事实与伏笔账本。
- 输出只使用合法 JSON。

标题提示：{title_hint}
题材：{genre}
世界类型：{world_type}
底图：{world_map}
文风方向：{writing_style}
目标字数：{target_words}
章节数：{chapter_count}

题材/风格模板：
{preset}

趋势分析：
{trend}

参考文风：
{style}

用户素材：
{material[:12000]}"""
    data = await llm.chat_json(SYSTEM_WRITER, prompt, fallback=fallback, temperature=0.45)
    if not data.get("expanded_material"):
        data["expanded_material"] = fallback["expanded_material"]
    if not data.get("requirements_block"):
        data["requirements_block"] = fallback["requirements_block"]
    return data


def _fallback_polished_material(
    material: str,
    title_hint: str,
    genre: str,
    world_type: str,
    world_map: str,
    writing_style: str,
    target_words: int,
    chapter_count: int,
) -> Dict[str, Any]:
    clean = re.sub(r"\s+", " ", material).strip()
    hook = clean[:120] or "主角在高压开局中获得关键线索，被迫进入更大的冲突。"
    world = "；".join(part for part in [world_type, world_map] if part) or "现实底图上叠加原创规则"
    style = writing_style or "清晰、流畅、强目标、章末留钩"
    title = title_hint or "未命名长篇项目"
    expanded = (
        f"标题方向：{title}\n"
        f"原始核心：{clean}\n\n"
        f"扩展素材：主角从一个明确压力事件进入故事，开篇先给读者一个可感知的问题：{hook}。"
        f"故事以“{world}”为底层舞台，围绕主角的核心欲望、外部阻碍、身份/规则信息差和阶段奖励推进。"
        "第一阶段让主角完成目标建立、第一次选择和第一次小兑现；中段扩大势力、关系和规则代价；"
        "后段通过旧事实反转、伏笔回收和人物代价完成阶段胜利，并抛出下一卷问题。"
        "每个小故事必须有目标、阻碍、转折、兑现和章末推进点。"
    )
    requirements = (
        f"题材：{genre or '待定'}\n"
        f"世界/底图：{world}\n"
        f"文风方向：{style}\n"
        f"目标规模：约 {target_words} 字，{chapter_count} 章，平均每章约 {max(1, target_words // max(1, chapter_count))} 字。\n"
        "结构：每3-8章形成小故事闭环，每15-30章形成大故事阶段兑现；持续维护人物动机、事实、伏笔和关系账本。\n"
        "禁忌：避免照搬原素材长句、避免无铺垫反转、避免主角目标漂移。"
    )
    return {
        "title_candidates": [title, f"{title}：第一卷", f"{title}旧事"],
        "expanded_material": expanded,
        "core_hook": hook,
        "world_setup": world,
        "character_seeds": ["主角：带着明确欲望进入高压事件", "对手：掌握资源或信息差", "盟友：提供情感与行动支点"],
        "plot_engine": "目标推进、信息差揭露、阶段奖励、关系拉扯和伏笔回收共同驱动长篇连载。",
        "selling_points": ["强开篇压力", "阶段爽点", "规则/身份悬念", "人物关系推进"],
        "risks": ["素材过散时先锁定主角长期目标", "世界规则需要限制与代价", "榜单趋势只能做高层信号"],
        "requirements_block": requirements,
        "next_questions": ["主角最想要什么？", "开篇第一阻碍是谁制造的？", "世界规则的代价是什么？"],
    }


def _project_protagonist(data: Dict[str, Any], material: str) -> str:
    value = str(data.get("protagonist") or "").strip()
    if value and value not in {"主角", "主人公", "男主", "女主"}:
        return value[:40]
    for item in data.get("characters", []) or []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", ""))
        name = str(item.get("name", "")).strip()
        if name and ("主" in role or not value):
            return name[:40]
    match = re.search(r"([\u4e00-\u9fff]{2,4})(?:在|于|从|被|捡到|得到|醒来|重生|穿越|发现|必须|为了)", material)
    if match:
        return match.group(1)
    return value or "主角"


def ensure_project_protagonist(session: Session, project: WritingProject, material: str = "") -> Character:
    name = (project.protagonist or _project_protagonist({}, material)).strip() or "主角"
    project.protagonist = name
    existing = session.exec(
        select(Character).where(Character.project_id == project.id, Character.name == name)
    ).first()
    if existing:
        if "主角" not in existing.role:
            existing.role = "主角"
        if not existing.motivation:
            existing.motivation = _infer_protagonist_motivation(project, material)
        if not existing.state:
            existing.state = "开篇待行动"
        session.add(existing)
        return existing

    character = Character(
        project_id=project.id,
        name=name,
        role="主角",
        motivation=_infer_protagonist_motivation(project, material),
        state="开篇待行动",
        first_seen="规划阶段",
        notes="自动规划兜底生成，供人物任务分配和上下文记忆使用。",
    )
    session.add(character)
    return character


def _infer_protagonist_motivation(project: WritingProject, material: str) -> str:
    if project.requirements:
        return project.requirements[:160]
    for marker in ["必须", "为了", "目标", "查清", "保护", "寻找"]:
        index = material.find(marker)
        if index >= 0:
            return material[index : index + 120]
    return "推动主线目标，完成阶段兑现。"


async def generate_bible_and_outline(
    session: Session,
    project_id: int,
    trend_snapshot_id: Optional[int] = None,
    extra_requirements: str = "",
    preset_id: str = "",
) -> WritingProject:
    llm = LLMClient()
    project = _get_project(session, project_id)
    style = _style_reference(session, project.style_reference_book_id)
    trend = _trend_reference(session, trend_snapshot_id)
    preset = _preset_reference(preset_id)
    prompt = f"""请为一个原创长篇网文项目生成“创作圣经”和全书大纲，输出 JSON：
{{
  "bible": "包含题材定位、主角、核心欲望、世界观、主要势力、能力/规则、禁忌、文风特征、主题承诺",
  "outline": "全书大纲，按大故事/分卷组织，每个大故事下包含 3-8 章小故事节奏",
  "plot_arcs": [{{"arc_type":"major/minor/branch/instance","title":"故事线","chapter_start":1,"chapter_end":8,"goal":"目标","conflict":"冲突","payoff":"兑现"}}],
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"初始状态"}}],
  "facts": [{{"type":"世界观/规则/人物","content":"事实"}}],
  "clues": [{{"content":"长线伏笔","payoff_hint":"回收方向"}}]
}}

项目：
标题：{project.title}
题材：{project.genre}
受众：{project.audience}
主角：{project.protagonist}
目标字数：{project.target_words}
用户要求：{project.requirements}
禁忌：{project.taboo}
补充要求：{extra_requirements}

参考文风特征：
{style}

题材/风格模板：
{preset}

趋势分析：
{trend}"""
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback={
            "bible": f"{project.title} 的创作圣经：围绕 {project.protagonist or '主角'} 建立阶段目标、成长线和持续冲突。",
            "outline": "第一大故事：建立目标与压力。第二大故事：扩大冲突与阵营。第三大故事：真相反转与阶段胜利。",
            "plot_arcs": [
                {
                    "arc_type": "major",
                    "title": "第一大故事：目标建立与压力升级",
                    "chapter_start": 1,
                    "chapter_end": 20,
                    "goal": "主角明确长期目标并获得核心线索",
                    "conflict": "资源、身份和外部势力持续施压",
                    "payoff": "完成第一次阶段胜利并抛出更大真相",
                }
            ],
            "characters": [],
            "facts": [],
            "clues": [],
        },
        temperature=0.5,
    )
    project.bible = str(data.get("bible", ""))
    project.outline = str(data.get("outline", ""))
    project.status = "outlined"
    project.updated_at = now_utc()
    session.add(project)
    persist_plot_arcs(session, project.id, data.get("plot_arcs", []))
    persist_extractions(session, project_id=project.id, data=data)
    session.commit()
    session.refresh(project)
    return project


async def generate_chapter_plan(
    session: Session,
    project_id: int,
    chapter_no: int,
    user_direction: str = "",
) -> ChapterPlan:
    llm = LLMClient()
    project = _get_project(session, project_id)
    recent = _recent_context(session, project_id, chapter_no)
    memory = _ledger_context(session, project_id)
    board = project_board(session, project_id)
    board_context = _format_board_context(board)
    task_context = _format_character_tasks(character_task_board(session, project_id))
    query = f"{project.title} {project.genre} {project.protagonist} {project.requirements} {user_direction}"
    project_hits = search_project_memory(session, project_id, query, limit=8, before_chapter=chapter_no)
    project_memory_context = _format_memory_hits(project_hits)
    prompt = f"""请生成第 {chapter_no} 章章纲，输出 JSON：
{{
  "title": "章节标题",
  "arc": "本章所处大故事/小故事位置",
  "brief": "大致剧情走向，200-400字",
  "detailed": "细纲，按场景列出目标、阻碍、冲突、反转、结尾钩子",
  "scenes": [{{"title":"场景标题","pov":"视角人物","location":"地点","goal":"场景目标","obstacle":"阻碍","conflict":"冲突","turn":"转折","hook":"钩子"}}]
}}

创作圣经：
{project.bible}

全书大纲：
{project.outline}

最近章节：
{recent}

事实与伏笔：
{memory}

阶段看板：
{board_context}

人物任务板：
{task_context}

检索到的项目旧记忆：
{project_memory_context}

用户本章方向：
{user_direction}"""
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback={
            "title": f"第{chapter_no}章 新的阻碍",
            "arc": "第一大故事：目标建立与压力升级",
            "brief": "主角承接上一章问题，尝试推进目标，却遇到新的信息差与人物阻碍。",
            "detailed": "场景一：明确本章目标。场景二：遭遇阻碍并暴露关系。场景三：以新发现或危机收尾。",
            "scenes": [
                {
                    "title": "目标建立",
                    "pov": project.protagonist or "主角",
                    "location": "关键地点",
                    "goal": "明确本章行动目标",
                    "obstacle": "信息差和外部阻力",
                    "conflict": "目标与阻碍正面碰撞",
                    "turn": "发现新线索",
                    "hook": "结尾出现新危机",
                }
            ],
        },
        temperature=0.45,
    )
    plan = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id, ChapterPlan.chapter_no == chapter_no)
    ).first()
    if not plan:
        plan = ChapterPlan(project_id=project_id, chapter_no=chapter_no)
    plan.title = str(data.get("title", f"第{chapter_no}章"))
    plan.arc = str(data.get("arc", ""))
    plan.brief = str(data.get("brief", ""))
    plan.detailed = str(data.get("detailed", ""))
    plan.status = "planned"
    plan.updated_at = now_utc()
    session.add(plan)
    persist_scene_cards(session, project_id, chapter_no, data.get("scenes", []))
    session.commit()
    session.refresh(plan)
    return plan


async def generate_draft(
    session: Session,
    project_id: int,
    chapter_no: int,
    rewrite: bool = False,
    user_direction: str = "",
) -> Draft:
    llm = LLMClient()
    memory_index = MemoryIndex(llm)
    project = _get_project(session, project_id)
    plan = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id, ChapterPlan.chapter_no == chapter_no)
    ).first()
    if not plan:
        plan = await generate_chapter_plan(session, project_id, chapter_no, user_direction)

    recent = _recent_context(session, project_id, chapter_no, limit=3)
    ledger = _ledger_context(session, project_id)
    style = _style_reference(session, project.style_reference_book_id)
    board = project_board(session, project_id)
    board_context = _format_board_context(board)
    task_context = _format_character_tasks(character_task_board(session, project_id))
    query = f"{project.title} {project.genre} {project.protagonist} {plan.title} {plan.brief} {plan.detailed} {user_direction}"
    project_hits = search_project_memory(session, project_id, query, limit=10, before_chapter=chapter_no)
    project_memory_context = _format_memory_hits(project_hits)
    retrieved = await memory_index.search(
        session,
        query,
        book_id=project.style_reference_book_id,
        limit=5,
    )
    reference_memory = "\n".join(item["content"] for item in retrieved)[:5000]
    prompt = f"""请写第 {chapter_no} 章正文，输出 JSON：
{{
  "title": "章节标题",
  "content": "正文，中文网文连载风格，先完成流畅叙事，不要夹杂分析说明",
  "summary": "本章摘要",
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态"}}],
  "facts": [{{"type":"人物/世界观/因果/时间线","content":"新增或改变的事实"}}],
  "clues": [{{"content":"新增或推进的伏笔","payoff_hint":"回收方向"}}]
}}

硬性要求：
- 原创表达，不复制参考文本句子。
- 严格承接最近章节和事实账本，避免人物状态错乱。
- 先按章纲完成主线，再补足细节、动作、心理和对话。
- 章节末尾要留下下一章推进点。

项目圣经：
{project.bible}

全书大纲：
{project.outline}

本章大致走向：
{plan.brief}

本章细纲：
{plan.detailed}

最近章节：
{recent}

事实与伏笔账本：
{ledger}

阶段看板：
{board_context}

人物任务板：
{task_context}

检索到的项目旧记忆：
{project_memory_context}

参考风格特征：
{style}

参考文本检索片段，仅用于高层节奏学习，不可复述：
{reference_memory}

用户补充：
{user_direction}

是否重写：{rewrite}"""
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback={
            "title": plan.title or f"第{chapter_no}章",
            "content": "夜色压低下来，主角终于把散乱的线索连成一条线。上一章留下的问题没有消失，反而在新的证据面前变得更加锋利。他知道自己必须做出选择，否则所有人都会被拖进更深的局里。\n\n门外传来脚步声，他把信收好，迎向那个本不该出现的人。",
            "summary": "主角承接前文危机，发现新的线索，并被迫面对下一步选择。",
            "characters": [],
            "facts": [],
            "clues": [],
        },
        temperature=0.7,
    )
    last = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc())
    ).first()
    version = (last.version + 1) if last else 1
    draft = Draft(
        project_id=project_id,
        chapter_no=chapter_no,
        title=str(data.get("title", plan.title or f"第{chapter_no}章")),
        content=str(data.get("content", "")),
        summary=str(data.get("summary", "")),
        word_count=count_cjk_words(str(data.get("content", ""))),
        version=version,
    )
    session.add(draft)
    session.commit()
    persist_extractions(session, project_id=project_id, chapter_no=chapter_no, data=data)
    await quality_check(session, project_id, chapter_no, draft.id)
    session.refresh(draft)
    return draft


async def extract_draft_memory(session: Session, project_id: int, chapter_no: int, draft: Draft) -> Dict[str, Any]:
    project = _get_project(session, project_id)
    llm = LLMClient()
    prompt = f"""请从用户修订后的章节正文中抽取长篇写作记忆，输出 JSON：
{{
  "summary": "本章摘要",
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"关系","evidence":"证据"}}],
  "facts": [{{"type":"人物/世界观/因果/时间线/道具/能力","content":"事实","evidence":"证据"}}],
  "clues": [{{"content":"新增或推进的伏笔","payoff_hint":"回收方向"}}]
}}

项目圣经：
{project.bible}

章节：
标题：{draft.title}
摘要：{draft.summary}
正文：
{draft.content[:12000]}"""
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback={
            "summary": draft.summary or _manual_summary(draft.content),
            "characters": [],
            "relations": [],
            "facts": [{"type": "人工修订", "content": draft.summary or _manual_summary(draft.content), "evidence": "人工保存正文"}],
            "clues": [],
        },
        temperature=0.2,
    )
    if not data.get("facts"):
        data["facts"] = [
            {
                "type": "章节摘要",
                "content": str(data.get("summary") or draft.summary or _manual_summary(draft.content)),
                "evidence": "人工保存正文",
            }
        ]
    if data.get("summary"):
        draft.summary = str(data.get("summary", draft.summary))
        session.add(draft)
        session.commit()
        session.refresh(draft)
    persist_extractions(session, project_id=project_id, chapter_no=chapter_no, data=data)
    return data


def update_chapter_plan(
    session: Session,
    project_id: int,
    chapter_no: int,
    title: str = "",
    arc: str = "",
    brief: str = "",
    detailed: str = "",
) -> ChapterPlan:
    _get_project(session, project_id)
    plan = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id, ChapterPlan.chapter_no == chapter_no)
    ).first()
    if not plan:
        plan = ChapterPlan(project_id=project_id, chapter_no=chapter_no)
    plan.title = title or plan.title or f"第{chapter_no}章"
    plan.arc = arc
    plan.brief = brief
    plan.detailed = detailed
    plan.status = "edited"
    plan.updated_at = now_utc()
    session.add(plan)
    session.commit()
    session.refresh(plan)
    return plan


def save_manual_draft_only(
    session: Session,
    project_id: int,
    chapter_no: int,
    title: str,
    content: str,
    summary: str = "",
) -> Draft:
    _get_project(session, project_id)
    last = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc())
    ).first()
    draft = Draft(
        project_id=project_id,
        chapter_no=chapter_no,
        title=title or (last.title if last else f"第{chapter_no}章"),
        content=content,
        summary=summary or _manual_summary(content),
        word_count=count_cjk_words(content),
        version=(last.version + 1) if last else 1,
    )
    session.add(draft)
    session.commit()
    session.refresh(draft)
    return draft


async def save_manual_draft(
    session: Session,
    project_id: int,
    chapter_no: int,
    title: str,
    content: str,
    summary: str = "",
) -> Draft:
    draft = save_manual_draft_only(session, project_id, chapter_no, title, content, summary)
    await extract_draft_memory(session, project_id, chapter_no, draft)
    await quality_check(session, project_id, chapter_no, draft.id)
    session.refresh(draft)
    return draft


async def quality_check(
    session: Session,
    project_id: int,
    chapter_no: int,
    draft_id: int,
) -> QualityReport:
    llm = LLMClient()
    project = _get_project(session, project_id)
    draft = session.get(Draft, draft_id)
    if not draft:
        raise ValueError("Draft not found.")
    ledger = _ledger_context(session, project_id)
    originality = await originality_check(session, project, draft)
    market = project_market_reference(session, project_id)
    prompt = f"""请检查章节质量，输出 JSON：
{{
  "score": 0-100,
  "dimensions": {{
    "coherence": {{"score": 0-100, "comment": "情节连贯性（事件因果是否自洽）"}},
    "character_consistency": {{"score": 0-100, "comment": "人物一致性（性格/动机/状态是否前后一致）"}},
    "pacing": {{"score": 0-100, "comment": "节奏爽点（推进与张力，是否有爽点/钩子）"}},
    "prose": {{"score": 0-100, "comment": "文笔质量（句式/描写/对话）"}},
    "theme_fit": {{"score": 0-100, "comment": "主题与设定贴合度"}},
    "originality": {{"score": 0-100, "comment": "原创性（与参考文本的边界）"}}
  }},
  "theme_fit": "主题贴合度",
  "continuity": "上下文连续性",
  "motivation": "人物动机",
  "pacing": "节奏爽点",
  "trend_fit": "是否贴合榜单趋势与目标受众",
  "originality": "原创性与参考文本边界",
  "risks": ["风险"],
  "issues": ["问题"],
  "suggestions": ["具体修改建议"]
}}

评分要求：dimensions 中每个维度给出 0-100 的独立分数与一句话评语；score 为综合分，应与各维度大致吻合。

创作圣经：
{project.bible}

事实与伏笔：
{ledger}

本地原创风险初检：
{json_dumps(originality)}

市场趋势参考：
{json_dumps(market)}

章节：
标题：{draft.title}
正文：
{draft.content[:12000]}"""
    data = await llm.chat_structured(
        SYSTEM_WRITER,
        prompt,
        schema=QualityCheckSchema,
        fallback={
            "score": 76,
            "dimensions": {
                "coherence": {"score": 76, "comment": "因果基本自洽，建议人工确认细节。"},
                "character_consistency": {"score": 75, "comment": "人物状态延续可继续加强。"},
                "pacing": {"score": 74, "comment": "具备推进点，结尾钩子可加强。"},
                "prose": {"score": 75, "comment": "句式与描写中规中矩。"},
                "theme_fit": {"score": 78, "comment": "基本贴合主题设定。"},
                "originality": {"score": 80, "comment": "未发现明显照搬风险。"},
            },
            "theme_fit": "基本贴合",
            "continuity": "需人工确认细节",
            "motivation": "主角目标清晰度可继续加强",
            "pacing": "具备推进点",
            "trend_fit": f"趋势贴合分 {market.get('trend_fit_score', 0)}，需结合项目定位持续强化读者钩子。",
            "originality": "未发现明显照搬风险",
            "risks": originality.get("risks", []),
            "issues": [],
            "suggestions": ["加强结尾钩子", "补充人物选择的代价"],
        },
        temperature=0.2,
    )
    data["originality_check"] = originality
    data["market_reference"] = market
    report = QualityReport(
        project_id=project_id,
        chapter_no=chapter_no,
        draft_id=draft_id,
        score=_to_int(data.get("score"), 0),
        report_json=json_dumps(data),
    )
    session.add(report)
    session.commit()
    session.refresh(report)
    return report


async def continuity_audit(session: Session, project_id: int) -> Dict[str, Any]:
    llm = LLMClient()
    project = _get_project(session, project_id)
    drafts = _latest_drafts(session, project_id)
    characters = session.exec(select(Character).where(Character.project_id == project_id).limit(120)).all()
    relations = session.exec(select(Relation).where(Relation.project_id == project_id).limit(160)).all()
    facts = session.exec(select(Fact).where(Fact.project_id == project_id).order_by(Fact.chapter_no, Fact.id).limit(240)).all()
    clues = session.exec(select(Clue).where(Clue.project_id == project_id).order_by(Clue.introduced_chapter, Clue.id).limit(160)).all()
    structure = project_structure(session, project_id)
    board = project_board(session, project_id)
    character_tasks = character_task_board(session, project_id)
    market = project_market_reference(session, project_id)
    local = _local_continuity_risks(characters, facts, clues, drafts)
    prompt = f"""请做一次长篇小说项目的全局连续性审计，输出 JSON：
{{
  "score": 0-100,
  "status": "green/yellow/red",
  "continuity_risks": ["跨章节连续性风险"],
  "character_risks": ["人物动机/状态风险"],
  "logic_conflicts": ["事实、因果、时间线冲突"],
  "open_clues": ["长期未回收或需要推进的伏笔"],
  "pacing_notes": ["大故事/小故事节奏建议"],
  "market_fit": "与趋势和目标受众的整体贴合",
  "next_actions": ["下一步修正动作"]
}}

项目：
标题：{project.title}
题材：{project.genre}
受众：{project.audience}
主角：{project.protagonist}
要求：{project.requirements}
禁忌：{project.taboo}

创作圣经：
{project.bible}

全书大纲：
{project.outline}

故事线与场景：
{json_dumps(structure)}

最新章节摘要：
{json_dumps([{"chapter_no": draft.chapter_no, "title": draft.title, "summary": draft.summary, "word_count": draft.word_count} for draft in drafts[-20:]])}

人物：
{json_dumps([_serializable_model(character) for character in characters])}

关系：
{json_dumps([_serializable_model(relation) for relation in relations])}

事实：
{json_dumps([_serializable_model(fact) for fact in facts])}

伏笔：
{json_dumps([_serializable_model(clue) for clue in clues])}

本地风险初检：
{json_dumps(local)}

趋势参考：
{json_dumps(market)}"""
    fallback_score = max(45, 88 - len(local["risks"]) * 8)
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback={
            "score": fallback_score,
            "status": "yellow" if local["risks"] else "green",
            "continuity_risks": local["risks"],
            "character_risks": local["character_risks"],
            "logic_conflicts": local["logic_conflicts"],
            "open_clues": local["open_clues"],
            "pacing_notes": local["pacing_notes"],
            "market_fit": f"趋势贴合分 {market.get('trend_fit_score', 0)}。",
            "next_actions": local["next_actions"],
        },
        temperature=0.2,
    )
    data["local_checks"] = local
    data["market_reference"] = market
    data["project_id"] = project_id
    data["chapters_audited"] = len(drafts)
    return data


async def originality_check(session: Session, project: WritingProject, draft: Draft) -> Dict[str, Any]:
    if not project.style_reference_book_id:
        return {
            "risk_level": "low",
            "max_similarity": 0.0,
            "matched_reference": "",
            "risks": [],
            "suggestions": ["未指定参考书，保持原创设定和表达即可。"],
        }
    memory = MemoryIndex(LLMClient())
    matches = await memory.search(
        session,
        f"{draft.title}\n{draft.summary}\n{draft.content[:2000]}",
        book_id=project.style_reference_book_id,
        limit=6,
    )
    max_score = 0.0
    best = ""
    for item in matches:
        score = text_similarity(draft.content, item["content"])
        if score > max_score:
            max_score = score
            best = item["content"][:260]
    if max_score >= 0.38:
        level = "high"
    elif max_score >= 0.22:
        level = "medium"
    else:
        level = "low"
    risks = []
    if level == "high":
        risks.append("与参考文本局部表达或场景组织相似度偏高。")
    elif level == "medium":
        risks.append("与参考文本存在一定相似结构，建议重写关键段落。")
    return {
        "risk_level": level,
        "max_similarity": round(max_score, 4),
        "matched_reference": best,
        "risks": risks,
        "suggestions": [
            "只保留节奏、冲突密度、描写比例等高层特征。",
            "替换具体场景道具、人物关系、句式节奏和段落表达。",
            "避免连续复用参考书的事件顺序和独特设定组合。",
        ],
    }


def text_similarity(left: str, right: str, n: int = 5) -> float:
    left_tokens = _char_ngrams(left, n)
    right_tokens = _char_ngrams(right, n)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = len(left_tokens.intersection(right_tokens))
    union = len(left_tokens.union(right_tokens))
    return overlap / union if union else 0.0


def _char_ngrams(text: str, n: int) -> set:
    normalized = re.sub(r"\s+", "", text)
    normalized = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", normalized)
    if len(normalized) < n:
        return set()
    return {normalized[index : index + n] for index in range(len(normalized) - n + 1)}


def delete_chapter(session: Session, project_id: int, chapter_no: int) -> Dict[str, int]:
    _get_project(session, project_id)
    plans = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id, ChapterPlan.chapter_no == chapter_no)
    ).all()
    drafts = session.exec(select(Draft).where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)).all()
    reports = session.exec(
        select(QualityReport).where(QualityReport.project_id == project_id, QualityReport.chapter_no == chapter_no)
    ).all()
    scenes = session.exec(
        select(SceneCard).where(SceneCard.project_id == project_id, SceneCard.chapter_no == chapter_no)
    ).all()
    for item in plans + drafts + reports + scenes:
        session.delete(item)
    session.commit()
    return {"plans": len(plans), "drafts": len(drafts), "reports": len(reports), "scenes": len(scenes)}


def delete_project(session: Session, project_id: int) -> Dict[str, int]:
    project = session.get(WritingProject, project_id)
    if not project:
        raise ValueError("Project not found.")
    buckets = {
        "reports": session.exec(select(QualityReport).where(QualityReport.project_id == project_id)).all(),
        "drafts": session.exec(select(Draft).where(Draft.project_id == project_id)).all(),
        "plans": session.exec(select(ChapterPlan).where(ChapterPlan.project_id == project_id)).all(),
        "facts": session.exec(select(Fact).where(Fact.project_id == project_id)).all(),
        "clues": session.exec(select(Clue).where(Clue.project_id == project_id)).all(),
        "characters": session.exec(select(Character).where(Character.project_id == project_id)).all(),
        "relations": session.exec(select(Relation).where(Relation.project_id == project_id)).all(),
        "arcs": session.exec(select(PlotArc).where(PlotArc.project_id == project_id)).all(),
        "scenes": session.exec(select(SceneCard).where(SceneCard.project_id == project_id)).all(),
    }
    for rows in buckets.values():
        for row in rows:
            session.delete(row)
    session.delete(project)
    session.commit()
    result = {name: len(rows) for name, rows in buckets.items()}
    result["projects"] = 1
    return result


async def continue_writing(
    session: Session,
    project_id: int,
    start_chapter: int,
    count: int,
    user_direction: str = "",
) -> List[Draft]:
    drafts: List[Draft] = []
    for offset in range(count):
        chapter_no = start_chapter + offset
        direction = user_direction
        if user_direction:
            direction = f"{user_direction}\n当前是连续写作的第 {offset + 1}/{count} 章，保持小故事连续推进。"
        plan = await generate_chapter_plan(session, project_id, chapter_no, direction)
        draft = await generate_draft(session, project_id, chapter_no, rewrite=False, user_direction=direction)
        drafts.append(draft)
    return drafts


async def auto_write_pipeline(
    session: Session,
    project_id: Optional[int] = None,
    material: str = "",
    title_hint: str = "",
    trend_snapshot_id: Optional[int] = None,
    style_reference_book_id: Optional[int] = None,
    preset_id: str = "",
    target_words: int = 300000,
    start_chapter: int = 1,
    count: int = 3,
    user_direction: str = "",
    progress_cb=None,
) -> Dict[str, Any]:
    if project_id is None:
        if len(material.strip()) < 20:
            raise ValueError("新项目自动写作需要至少20字素材。")
        if progress_cb:
            progress_cb(8, "正在根据素材创建项目")
        project = await plan_project_from_material(
            session,
            material=material,
            title_hint=title_hint,
            trend_snapshot_id=trend_snapshot_id,
            style_reference_book_id=style_reference_book_id,
            preset_id=preset_id,
            target_words=target_words,
        )
        project_id = project.id
    else:
        project = _get_project(session, project_id)

    if not project.bible or not project.outline:
        if progress_cb:
            progress_cb(18, "正在生成创作圣经和全书大纲")
        project = await generate_bible_and_outline(
            session,
            project_id,
            trend_snapshot_id=trend_snapshot_id,
            extra_requirements=user_direction,
            preset_id=preset_id,
        )

    drafts: List[Draft] = []
    for offset in range(count):
        chapter_no = start_chapter + offset
        chapter_progress = 25 + int(offset / max(1, count) * 65)
        direction_parts = [user_direction.strip()]
        if material.strip() and project_id:
            direction_parts.append(f"原始素材要点：{material[:1200]}")
        direction_parts.append(f"自动写作第 {offset + 1}/{count} 章，保持当前小故事连续推进并更新记忆。")
        direction = "\n".join(part for part in direction_parts if part)
        if progress_cb:
            progress_cb(chapter_progress, f"正在规划第 {chapter_no} 章")
        await generate_chapter_plan(session, project_id, chapter_no, direction)
        if progress_cb:
            progress_cb(min(95, chapter_progress + 5), f"正在生成第 {chapter_no} 章正文")
        draft = await generate_draft(session, project_id, chapter_no, rewrite=False, user_direction=direction)
        drafts.append(draft)

    board = project_board(session, project_id)
    audit = await continuity_audit(session, project_id)
    project = _get_project(session, project_id)
    return {
        "project": {
            "id": project.id,
            "title": project.title,
            "genre": project.genre,
            "status": project.status,
        },
        "drafts": [
            {
                "id": draft.id,
                "chapter_no": draft.chapter_no,
                "title": draft.title,
                "word_count": draft.word_count,
                "version": draft.version,
            }
            for draft in drafts
        ],
        "board": board,
        "audit": audit,
    }


def project_memory(session: Session, project_id: int) -> Dict[str, Any]:
    facts = session.exec(
        select(Fact).where(Fact.project_id == project_id).order_by(Fact.chapter_no, Fact.id)
    ).all()
    clues = session.exec(
        select(Clue).where(Clue.project_id == project_id).order_by(Clue.introduced_chapter, Clue.id)
    ).all()
    return {
        "facts": [fact.model_dump() for fact in facts],
        "clues": [clue.model_dump() for clue in clues],
        "ledger": _ledger_context(session, project_id),
    }


def project_structure(session: Session, project_id: int) -> Dict[str, Any]:
    arcs = session.exec(
        select(PlotArc).where(PlotArc.project_id == project_id).order_by(PlotArc.order_index, PlotArc.chapter_start)
    ).all()
    scenes = session.exec(
        select(SceneCard).where(SceneCard.project_id == project_id).order_by(SceneCard.chapter_no, SceneCard.scene_index)
    ).all()
    return {
        "arcs": [_serializable_model(arc) for arc in arcs],
        "scenes": [_serializable_model(scene) for scene in scenes],
    }


async def chapter_context_package(
    session: Session,
    project_id: int,
    chapter_no: int,
    user_direction: str = "",
) -> Dict[str, Any]:
    project = _get_project(session, project_id)
    plan = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id, ChapterPlan.chapter_no == chapter_no)
    ).first()
    structure = project_structure(session, project_id)
    board = project_board(session, project_id)
    character_tasks = character_task_board(session, project_id)
    active_arcs = [
        arc
        for arc in structure["arcs"]
        if int(arc.get("chapter_start", 0) or 0) <= chapter_no <= int(arc.get("chapter_end", 0) or 0)
    ]
    scenes = [
        scene for scene in structure["scenes"] if int(scene.get("chapter_no", 0) or 0) == chapter_no
    ]
    characters = session.exec(select(Character).where(Character.project_id == project_id).limit(80)).all()
    relations = session.exec(select(Relation).where(Relation.project_id == project_id).limit(120)).all()
    style = _style_reference(session, project.style_reference_book_id)
    query = f"{project.title} {project.genre} {project.protagonist} {plan.brief if plan else ''} {user_direction}"
    project_hits = search_project_memory(session, project_id, query, limit=10, before_chapter=chapter_no)
    reference_hits = await MemoryIndex(LLMClient()).search(
        session,
        query,
        book_id=project.style_reference_book_id,
        limit=5,
    )
    return {
        "project": {
            "id": project.id,
            "title": project.title,
            "genre": project.genre,
            "protagonist": project.protagonist,
            "requirements": project.requirements,
            "taboo": project.taboo,
        },
        "chapter_no": chapter_no,
        "user_direction": user_direction,
        "bible": project.bible,
        "outline": project.outline,
        "chapter_plan": plan.model_dump() if plan else None,
        "active_arcs": active_arcs,
        "scene_cards": scenes,
        "recent_context": _recent_context(session, project_id, chapter_no, limit=3),
        "ledger": _ledger_context(session, project_id),
        "characters": [character.model_dump() for character in characters],
        "relations": [relation.model_dump() for relation in relations],
        "style_reference": style,
        "reference_hits": reference_hits,
        "project_hits": project_hits,
        "board": board,
        "character_tasks": character_tasks,
    }


def persist_plot_arcs(session: Session, project_id: int, arcs: Any) -> None:
    if not isinstance(arcs, list):
        return
    existing = session.exec(select(PlotArc).where(PlotArc.project_id == project_id)).all()
    for row in existing:
        session.delete(row)
    for index, item in enumerate(arcs, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or f"故事线 {index}")
        session.add(
            PlotArc(
                project_id=project_id,
                arc_type=str(item.get("arc_type") or "major"),
                title=title,
                chapter_start=_to_int(item.get("chapter_start"), index),
                chapter_end=_to_int(item.get("chapter_end"), index),
                goal=str(item.get("goal") or ""),
                conflict=str(item.get("conflict") or ""),
                payoff=str(item.get("payoff") or ""),
                order_index=index,
            )
        )
    session.commit()


def persist_scene_cards(session: Session, project_id: int, chapter_no: int, scenes: Any) -> None:
    if not isinstance(scenes, list):
        return
    existing = session.exec(
        select(SceneCard).where(SceneCard.project_id == project_id, SceneCard.chapter_no == chapter_no)
    ).all()
    for row in existing:
        session.delete(row)
    for index, item in enumerate(scenes, start=1):
        if not isinstance(item, dict):
            continue
        session.add(
            SceneCard(
                project_id=project_id,
                chapter_no=chapter_no,
                scene_index=index,
                title=str(item.get("title") or f"场景 {index}"),
                pov=str(item.get("pov") or ""),
                location=str(item.get("location") or ""),
                goal=str(item.get("goal") or ""),
                obstacle=str(item.get("obstacle") or ""),
                conflict=str(item.get("conflict") or ""),
                turn=str(item.get("turn") or ""),
                hook=str(item.get("hook") or ""),
            )
        )
    session.commit()


def _to_int(value: Any, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _manual_summary(content: str) -> str:
    normalized = re.sub(r"\s+", " ", content).strip()
    return normalized[:260] if normalized else "人工保存章节，暂无摘要。"


def _latest_drafts(session: Session, project_id: int) -> List[Draft]:
    drafts = session.exec(
        select(Draft).where(Draft.project_id == project_id).order_by(Draft.chapter_no, Draft.version)
    ).all()
    latest: Dict[int, Draft] = {}
    for draft in drafts:
        current = latest.get(draft.chapter_no)
        if current is None or draft.version >= current.version:
            latest[draft.chapter_no] = draft
    return [latest[key] for key in sorted(latest)]


def _local_continuity_risks(
    characters: List[Character],
    facts: List[Fact],
    clues: List[Clue],
    drafts: List[Draft],
) -> Dict[str, Any]:
    risks: List[str] = []
    character_risks: List[str] = []
    logic_conflicts: List[str] = []
    open_clues: List[str] = []
    pacing_notes: List[str] = []

    chapters = [draft.chapter_no for draft in drafts]
    if chapters:
        missing = [num for num in range(min(chapters), max(chapters) + 1) if num not in chapters]
        if missing:
            risks.append(f"章节序号存在缺口：{missing[:12]}")
    if any(not draft.summary for draft in drafts):
        risks.append("存在缺少摘要的章节，后续上下文可能变弱。")

    states_by_name: Dict[str, set] = {}
    for character in characters:
        if character.name and character.state:
            states_by_name.setdefault(character.name, set()).add(character.state)
    for name, states in states_by_name.items():
        if len(states) >= 4:
            character_risks.append(f"{name} 出现多种状态记录，建议整理最新状态：{list(states)[:4]}")

    fact_seen: Dict[str, int] = {}
    for fact in facts:
        key = re.sub(r"\s+", "", fact.content)
        if not key:
            continue
        fact_seen[key] = fact_seen.get(key, 0) + 1
    repeated = [content for content, count in fact_seen.items() if count >= 3]
    if repeated:
        logic_conflicts.append(f"事实账本有重复记录，建议合并：{repeated[:5]}")

    current_chapter = max(chapters) if chapters else 0
    foreshadowing: Dict[str, Any] = {
        "open": [],
        "resolved": [],
        "stale": [],
        "open_count": 0,
        "resolved_count": 0,
    }
    STALE_GAP = 30  # 引入后超过 N 章仍未回收，视为陈旧伏笔
    for clue in clues:
        intro = clue.introduced_chapter or 0
        if clue.status == "open":
            open_clues.append(f"第{clue.introduced_chapter or '?'}章：{clue.content} -> {clue.payoff_hint or '未设回收'}")
            gap = current_chapter - intro if intro and current_chapter else 0
            entry = {
                "content": clue.content,
                "introduced_chapter": clue.introduced_chapter,
                "payoff_hint": clue.payoff_hint or "未设回收",
                "chapters_open": gap,
            }
            foreshadowing["open"].append(entry)
            foreshadowing["open_count"] += 1
            if intro and gap >= STALE_GAP:
                foreshadowing["stale"].append(entry)
        elif clue.status in {"resolved", "paid_off"}:
            foreshadowing["resolved"].append({
                "content": clue.content,
                "introduced_chapter": clue.introduced_chapter,
                "resolved_chapter": clue.resolved_chapter,
            })
            foreshadowing["resolved_count"] += 1
    if len(open_clues) > 12:
        risks.append("开放伏笔较多，建议在下一阶段大故事里安排回收。")
    if foreshadowing["stale"]:
        stale_intros = [str(item["introduced_chapter"]) for item in foreshadowing["stale"][:5]]
        risks.append(f"存在引入超过{STALE_GAP}章仍未回收的陈旧伏笔（第{'、'.join(stale_intros)}章），建议尽快回收或删除。")

    if len(drafts) >= 8:
        avg_words = sum(draft.word_count for draft in drafts[-8:]) / 8
        if avg_words < 800:
            pacing_notes.append("最近8章平均字数偏短，可能导致场景和情绪铺垫不足。")
    if not drafts:
        pacing_notes.append("尚未生成正文，先完成第1章章纲和正文。")

    next_actions = []
    if open_clues:
        next_actions.append("为最早引入的3个开放伏笔安排推进或回收章节。")
    if character_risks:
        next_actions.append("整理核心人物的最新状态，删除或覆盖过期状态。")
    if logic_conflicts:
        next_actions.append("合并重复事实，并在下一章上下文中只保留最新事实。")
    if not next_actions:
        next_actions.append("继续按大故事目标推进，并保持每章摘要、事实和伏笔更新。")

    risks.extend(character_risks[:3])
    risks.extend(logic_conflicts[:3])
    return {
        "risks": risks[:12],
        "character_risks": character_risks[:12],
        "logic_conflicts": logic_conflicts[:12],
        "open_clues": open_clues[:20],
        "foreshadowing": foreshadowing,
        "pacing_notes": pacing_notes[:8],
        "next_actions": next_actions[:8],
    }


def _serializable_model(model: Any) -> Dict[str, Any]:
    data = model.model_dump() if hasattr(model, "model_dump") else dict(model)
    for key, value in list(data.items()):
        if hasattr(value, "isoformat"):
            data[key] = value.isoformat()
    return data


def export_project_markdown(session: Session, project_id: int, output_dir: Path) -> Path:
    project = _get_project(session, project_id)
    latest_drafts = _latest_drafts(session, project_id)

    safe_title = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in project.title)[:60] or f"project_{project_id}"
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{safe_title}.md"
    lines = [
        f"# {project.title}",
        "",
        "## 创作圣经",
        project.bible or "未生成",
        "",
        "## 全书大纲",
        project.outline or "未生成",
        "",
        "## 故事线",
        "",
    ]
    structure = project_structure(session, project_id)
    for arc in structure["arcs"]:
        lines.append(
            f"- [{arc['arc_type']}] {arc['title']} ({arc['chapter_start']}-{arc['chapter_end']}): {arc['goal']} / {arc['payoff']}"
        )
    lines.extend([
        "",
        "## 正文",
        "",
    ])
    for draft in latest_drafts:
        chapter_no = draft.chapter_no
        lines.extend([f"### 第{chapter_no}章 {draft.title}", "", draft.content, ""])
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def _get_project(session: Session, project_id: int) -> WritingProject:
    project = session.get(WritingProject, project_id)
    if not project:
        raise ValueError("Project not found.")
    return project


def _style_reference(session: Session, book_id: Optional[int]) -> str:
    if not book_id:
        return "无指定参考文风。默认使用清晰、流畅、商业类型小说节奏。"
    book = session.get(SourceBook, book_id)
    if not book:
        return "参考书不存在。"
    return f"参考书：{book.title}\n总结：{book.summary}\n文风卡：{book.style_profile_json}"


def _trend_reference(session: Session, snapshot_id: Optional[int]) -> str:
    if not snapshot_id:
        snapshot = session.exec(select(TrendSnapshot).order_by(TrendSnapshot.captured_at.desc())).first()
    else:
        snapshot = session.get(TrendSnapshot, snapshot_id)
    if not snapshot:
        return "暂无榜单趋势分析。"
    return snapshot.analysis_json


def _preset_reference(preset_id: str = "") -> str:
    if not preset_id:
        return "无指定题材模板。"
    preset = get_preset(preset_id)
    if not preset:
        return f"未找到题材模板：{preset_id}"
    return preset_instruction(preset)


def _recent_context(session: Session, project_id: int, chapter_no: int, limit: int = 2) -> str:
    drafts = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no < chapter_no)
        .order_by(Draft.chapter_no.desc(), Draft.version.desc())
    ).all()
    seen = set()
    lines: List[str] = []
    for draft in drafts:
        if draft.chapter_no in seen:
            continue
        seen.add(draft.chapter_no)
        lines.append(f"第{draft.chapter_no}章《{draft.title}》：{draft.summary or draft.content[:300]}")
        if len(lines) >= limit:
            break
    return "\n".join(reversed(lines)) or "暂无前文章节。"


def _ledger_context(session: Session, project_id: int) -> str:
    facts = session.exec(
        select(Fact).where(Fact.project_id == project_id).order_by(Fact.chapter_no.desc()).limit(30)
    ).all()
    clues = session.exec(
        select(Clue).where(Clue.project_id == project_id, Clue.status == "open").limit(20)
    ).all()
    fact_lines = [f"- [{fact.fact_type}] {fact.content}" for fact in facts]
    clue_lines = [f"- {clue.content} -> {clue.payoff_hint}" for clue in clues]
    return "事实账本：\n" + ("\n".join(fact_lines) or "无") + "\n伏笔账本：\n" + ("\n".join(clue_lines) or "无")


def _format_memory_hits(hits: List[Dict[str, Any]], limit_chars: int = 5000) -> str:
    if not hits:
        return "无相关旧记忆。"
    lines = []
    for hit in hits:
        chapter = hit.get("chapter_no")
        chapter_text = f"第{chapter}章" if chapter else "项目级"
        lines.append(
            f"- [{hit.get('kind', 'memory')}] {chapter_text} score={hit.get('score')}: "
            f"{hit.get('content', '').strip()}"
        )
    return "\n".join(lines)[:limit_chars]


def _format_board_context(board: Dict[str, Any]) -> str:
    metrics = board.get("metrics", {})
    active_arc = board.get("active_arc") or {}
    active_small = board.get("active_small_story") or {}
    actions = board.get("next_actions", [])
    risks = board.get("risks", [])
    parts = [
        f"进度：已写 {metrics.get('draft_count', 0)} 章，约 {metrics.get('total_words', 0)} 字，下一章 {metrics.get('next_chapter', 1)}。",
        f"当前大故事：{active_arc.get('title') or '未命中'}；目标：{active_arc.get('goal') or '继续推进主线'}；完成度：{active_arc.get('completion', 0)}%。",
        f"当前小故事：{active_small.get('title') or '未命中'}；范围：第{active_small.get('chapter_start', '?')}-{active_small.get('chapter_end', '?')}章；完成度：{active_small.get('completion', 0)}%。",
    ]
    if actions:
        parts.append("下一步：" + "；".join(str(item) for item in actions[:3]))
    if risks:
        parts.append("风险：" + "；".join(str(item) for item in risks[:3]))
    return "\n".join(parts)


def _format_character_tasks(board: Dict[str, Any], limit: int = 8) -> str:
    tasks = board.get("tasks", [])
    if not tasks:
        return "暂无人物任务分配，下一章需要补充核心人物动机和状态。"
    lines = []
    for task in tasks[:limit]:
        lines.append(
            f"- {task.get('name')}（{task.get('role') or '人物'}）：{task.get('narrative_task')} "
            f"当前状态：{task.get('current_state') or '未记录'}；下一步：{task.get('next_use')}"
        )
    actions = board.get("next_actions") or []
    if actions:
        lines.append("人物调度建议：" + "；".join(str(item) for item in actions[:3]))
    return "\n".join(lines)
