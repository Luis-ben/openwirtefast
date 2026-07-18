import asyncio
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .analyzer import clear_project_chapter_extractions, persist_extractions
from .character_tasks import character_task_board
from .config import get_settings
from .context_compiler import ContextSection, compile_context, format_evidence_hits
from .llm import LLMClient, is_retryable_llm_error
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
    target_chapters: int = 0,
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
  "relations": [{{"source":"人物A","target":"人物B","type":"关系","evidence":"关系依据"}}],
  "facts": [{{"type":"世界观/规则/人物","content":"事实"}}],
  "clues": [{{"content":"长线伏笔","payoff_hint":"回收方向"}}]
}}

硬性要求：
- 必须原创规划，不照搬素材中的具体长段表达。
- 如果素材很散，要主动补齐主角目标、冲突、阶段奖励、伏笔和大故事结构。
- 保持适合长篇连载：每3-8章一个小故事，每15-30章一个大故事。
- 总输出控制在 1200 个汉字以内；大纲只写阶段骨架，逐章细节留给章纲生成。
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
            "relations": [],
            "facts": [],
            "clues": [],
        },
        temperature=0.45,
        max_output_tokens=1400,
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
        target_chapters=target_chapters or max(1, round(target_words / 2500)),
        style_reference_book_id=style_reference_book_id,
        bible=str(data.get("bible") or ""),
        outline=str(data.get("outline") or ""),
        status="outlined",
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    architecture = await generate_story_architecture(
        llm,
        project,
        seed=data,
        target_chapters=project.target_chapters,
        style=style,
        trend=trend,
        preset=preset,
    )
    project.plan_version = 1
    project.planning_json = json_dumps(
        {
            "plan_version": 1,
            "target_chapters": project.target_chapters,
            "volume_count": len([item for item in architecture if item.get("arc_type") == "volume"]),
            "arc_count": len(architecture),
            "result_source": _architecture_result_source(architecture),
            "architecture": architecture,
        }
    )
    project.outline = "\n\n".join(
        part for part in [project.outline, format_story_architecture(architecture)] if part
    )
    session.add(project)
    session.commit()
    persist_plot_arcs(session, project.id, architecture or data.get("plot_arcs", []), plan_version=1)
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
- 总输出控制在 700 个汉字以内，每个字段只保留最关键的信息。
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
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback=fallback,
        temperature=0.45,
        max_output_tokens=800,
    )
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
    project = _get_project(session, project_id)
    llm = LLMClient(project.model_name)
    style = _style_reference(session, project.style_reference_book_id)
    trend = _trend_reference(session, trend_snapshot_id)
    preset = _preset_reference(preset_id)
    prompt = f"""请为一个原创长篇网文项目生成“创作圣经”和全书大纲，输出 JSON：
{{
  "bible": "包含题材定位、主角、核心欲望、世界观、主要势力、能力/规则、禁忌、文风特征、主题承诺",
  "outline": "全书大纲，按大故事/分卷组织，每个大故事下包含 3-8 章小故事节奏",
  "plot_arcs": [{{"arc_type":"major/minor/branch/instance","title":"故事线","chapter_start":1,"chapter_end":8,"goal":"目标","conflict":"冲突","payoff":"兑现"}}],
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"初始状态"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"关系","evidence":"关系依据"}}],
  "facts": [{{"type":"世界观/规则/人物","content":"事实"}}],
  "clues": [{{"content":"长线伏笔","payoff_hint":"回收方向"}}]
}}

输出约束：总输出控制在 1400 个汉字以内；长篇项目只给分卷/阶段骨架，不展开逐章正文；人物、事实和伏笔各保留最关键的 6-10 项。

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
            "relations": [],
            "facts": [],
            "clues": [],
        },
        temperature=0.5,
        max_output_tokens=1600,
    )
    target_chapters = project.target_chapters or max(20, round((project.target_words or 300000) / 2500))
    architecture = await generate_story_architecture(
        llm,
        project,
        seed=data,
        target_chapters=target_chapters,
        style=style,
        trend=trend,
        preset=preset,
    )
    project.target_chapters = target_chapters
    project.plan_version = max(0, project.plan_version) + 1
    project.bible = str(data.get("bible", ""))
    base_outline = str(data.get("outline", ""))
    architecture_outline = format_story_architecture(architecture)
    project.outline = "\n\n".join(part for part in [base_outline, architecture_outline] if part)
    project.planning_json = json_dumps(
        {
            "plan_version": project.plan_version,
            "target_chapters": target_chapters,
            "volume_count": len([item for item in architecture if item.get("arc_type") == "volume"]),
            "arc_count": len(architecture),
            "result_source": _architecture_result_source(architecture),
            "architecture": architecture,
        }
    )
    project.status = "outlined"
    project.updated_at = now_utc()
    session.add(project)
    persist_plot_arcs(
        session,
        project.id,
        architecture or data.get("plot_arcs", []),
        plan_version=project.plan_version,
    )
    persist_extractions(session, project_id=project.id, data=data)
    session.commit()
    session.refresh(project)
    return project


async def generate_story_architecture(
    llm: LLMClient,
    project: WritingProject,
    *,
    seed: Dict[str, Any],
    target_chapters: int,
    style: str,
    trend: str,
    preset: str,
) -> List[Dict[str, Any]]:
    """Plan a long book in bounded batches so a 600+ chapter outline is not one model response."""
    if target_chapters <= 180:
        volume_span = 30
    elif target_chapters <= 500:
        volume_span = 40
    else:
        volume_span = 50
    specs = [
        {
            "volume_index": index + 1,
            "chapter_start": start,
            "chapter_end": min(target_chapters, start + volume_span - 1),
        }
        for index, start in enumerate(range(1, target_chapters + 1, volume_span))
    ]
    semaphore = asyncio.Semaphore(2)

    async def plan_batch(batch: List[Dict[str, int]]) -> List[Dict[str, Any]]:
        fallback = {"volumes": [_fallback_volume(item, project) for item in batch]}
        prompt = f"""请规划原创长篇小说的一组分卷，输出合法 JSON：
{{
  "volumes": [{{
    "volume_index": 1,
    "title": "分卷名",
    "summary": "本卷讲什么",
    "goal": "主角本卷目标",
    "conflict": "核心对立",
    "promise": "对读者的阶段承诺",
    "escalation": "压力如何升级",
    "emotional_turn": "人物关系/情绪转折",
    "payoff": "卷末硬兑现",
    "next_hook": "下一卷入口",
    "major_stories": [{{"title":"大故事","goal":"目标","conflict":"冲突","payoff":"兑现"}}]
  }}]
}}

必须遵守：
- 只规划给定卷号和章节范围，不改章节边界。
- 每卷设计 2-3 个大故事；目标、阻碍、升级、代价、兑现必须形成因果链。
- 不逐章展开，不复制榜单作品或参考书设定。
- 每卷控制在 260 字以内，总输出控制在 1500 个汉字以内。

项目：{project.title}
题材：{project.genre}
主角：{project.protagonist}
总规模：{target_chapters} 章 / {project.target_words} 字
核心圣经草案：{str(seed.get('bible', ''))[:3500]}
高层大纲草案：{str(seed.get('outline', ''))[:2600]}
用户要求：{project.requirements[:2400]}
文风约束：{style[:1200]}
题材模板：{preset[:1200]}
趋势信号：{trend[:800]}
本批范围：{json_dumps(batch)}"""
        async with semaphore:
            generation_source = "api"
            try:
                data = await llm.chat_json(
                    SYSTEM_WRITER,
                    prompt,
                    fallback=fallback,
                    temperature=0.35,
                    max_output_tokens=1800,
                )
            except Exception:
                data = fallback
                generation_source = "local_fallback"
            if data is fallback:
                generation_source = "local_fallback"
        raw_volumes = data.get("volumes", []) if isinstance(data, dict) else []
        if generation_source == "api" and (
            not isinstance(raw_volumes, list)
            or len([item for item in raw_volumes if isinstance(item, dict)]) < len(batch)
        ):
            generation_source = "partial"
        return _normalize_volume_batch(batch, raw_volumes, project, generation_source)

    batches = [specs[index : index + 3] for index in range(0, len(specs), 3)]
    planned = await asyncio.gather(*(plan_batch(batch) for batch in batches))
    arcs = [item for batch in planned for item in batch]
    return sorted(arcs, key=lambda item: (int(item.get("chapter_start", 0)), 0 if item.get("arc_type") == "volume" else 1))


def _fallback_volume(spec: Dict[str, int], project: WritingProject) -> Dict[str, Any]:
    index = int(spec["volume_index"])
    return {
        **spec,
        "title": f"第{index}卷：阶段目标与压力升级",
        "summary": f"{project.protagonist or '主角'}围绕长期目标完成第{index}次地图、势力或能力阶段推进。",
        "goal": "取得本阶段关键资源、资格或真相",
        "conflict": "外部势力、规则代价与人物关系同时施压",
        "promise": "阶段成长、关系变化和核心线索均有可见进展",
        "escalation": "先受限与试错，再扩大对立，最后承担代价完成选择",
        "emotional_turn": "关键关系从试探进入结盟、决裂或重新定义",
        "payoff": "完成阶段硬兑现，并改变后续力量或信息格局",
        "next_hook": "兑现背后暴露更高层冲突",
        "major_stories": [],
    }


def _normalize_volume_batch(
    specs: List[Dict[str, int]],
    raw_volumes: Any,
    project: WritingProject,
    generation_source: str = "api",
) -> List[Dict[str, Any]]:
    raw_list = [item for item in raw_volumes if isinstance(item, dict)] if isinstance(raw_volumes, list) else []
    by_index = {_to_int(item.get("volume_index"), 0): item for item in raw_list}
    arcs: List[Dict[str, Any]] = []
    for position, spec in enumerate(specs):
        raw = by_index.get(spec["volume_index"]) or (raw_list[position] if position < len(raw_list) else {})
        fallback = _fallback_volume(spec, project)
        volume = {
            **fallback,
            **{key: value for key, value in raw.items() if key not in {"chapter_start", "chapter_end", "volume_index"}},
            **spec,
            "arc_type": "volume",
            "parent_title": "全书蓝图",
            "generation_source": generation_source,
        }
        volume["title"] = str(volume.get("title") or fallback["title"])
        arcs.append(volume)

        chapter_count = spec["chapter_end"] - spec["chapter_start"] + 1
        major_count = 2 if chapter_count <= 35 else 3
        ranges = _partition_chapter_range(spec["chapter_start"], spec["chapter_end"], major_count)
        raw_major = raw.get("major_stories", []) if isinstance(raw, dict) else []
        raw_major = [item for item in raw_major if isinstance(item, dict)] if isinstance(raw_major, list) else []
        for major_index, (start, end) in enumerate(ranges, start=1):
            item = raw_major[major_index - 1] if major_index <= len(raw_major) else {}
            arcs.append(
                {
                    "arc_type": "major",
                    "title": str(item.get("title") or f"{volume['title']} · 大故事{major_index}"),
                    "chapter_start": start,
                    "chapter_end": end,
                    "goal": str(item.get("goal") or volume.get("goal") or "推进阶段目标"),
                    "conflict": str(item.get("conflict") or volume.get("conflict") or "压力升级"),
                    "payoff": str(item.get("payoff") or (volume.get("payoff") if major_index == major_count else "完成局部兑现")),
                    "summary": str(item.get("summary") or "围绕本卷目标完成一个可闭环的大故事。"),
                    "promise": str(item.get("promise") or volume.get("promise") or ""),
                    "escalation": str(item.get("escalation") or volume.get("escalation") or ""),
                    "emotional_turn": str(item.get("emotional_turn") or volume.get("emotional_turn") or ""),
                    "parent_title": volume["title"],
                    "generation_source": generation_source,
                }
            )
    return arcs


def _architecture_result_source(arcs: List[Dict[str, Any]]) -> str:
    sources = {str(item.get("generation_source") or "api") for item in arcs}
    if not sources or sources == {"api"}:
        return "api"
    if sources == {"local_fallback"}:
        return "local_fallback"
    return "partial"


def _partition_chapter_range(start: int, end: int, count: int) -> List[tuple[int, int]]:
    total = max(1, end - start + 1)
    count = max(1, min(count, total))
    base, extra = divmod(total, count)
    ranges: List[tuple[int, int]] = []
    cursor = start
    for index in range(count):
        size = base + (1 if index < extra else 0)
        ranges.append((cursor, cursor + size - 1))
        cursor += size
    return ranges


def format_story_architecture(arcs: List[Dict[str, Any]]) -> str:
    if not arcs:
        return ""
    lines = ["【分层故事架构】"]
    for item in arcs:
        prefix = "分卷" if item.get("arc_type") == "volume" else "  大故事"
        lines.append(
            f"{prefix} 第{item.get('chapter_start')}-{item.get('chapter_end')}章｜{item.get('title')}｜"
            f"目标：{item.get('goal', '')}｜冲突：{item.get('conflict', '')}｜兑现：{item.get('payoff', '')}"
        )
    return "\n".join(lines)


async def ensure_story_window(
    session: Session,
    llm: LLMClient,
    project: WritingProject,
    chapter_no: int,
) -> None:
    arcs = session.exec(
        select(PlotArc).where(PlotArc.project_id == project.id).order_by(PlotArc.chapter_start, PlotArc.order_index)
    ).all()
    if any(
        arc.arc_type in {"minor", "small", "instance"}
        and arc.chapter_start <= chapter_no <= arc.chapter_end
        for arc in arcs
    ):
        return
    parents = [
        arc for arc in arcs
        if arc.arc_type in {"major", "volume", "main"} and arc.chapter_start <= chapter_no <= arc.chapter_end
    ]
    parent = min(parents, key=lambda item: item.chapter_end - item.chapter_start) if parents else None
    parent_start = parent.chapter_start if parent else max(1, chapter_no - ((chapter_no - 1) % 24))
    parent_end = parent.chapter_end if parent else min(project.target_chapters or chapter_no + 23, parent_start + 23)
    window_start = parent_start + ((chapter_no - parent_start) // 24) * 24
    window_end = min(parent_end, window_start + 23)
    specs = _small_story_specs(window_start, window_end)
    fallback = {
        "small_stories": [
            {
                "title": f"{parent.title if parent else project.title} · 小故事{index}",
                "goal": "完成一个明确行动目标",
                "conflict": "阻碍升级并迫使人物选择",
                "turn": "中段信息或关系发生变化",
                "payoff": "给出阶段结果并留下后续钩子",
            }
            for index, _ in enumerate(specs, start=1)
        ]
    }
    prompt = f"""请把当前大故事的一段章节拆成 3-8 章一个的小故事闭环，输出合法 JSON：
{{"small_stories":[{{"title":"小故事名","goal":"目标","conflict":"阻碍","turn":"转折","payoff":"兑现","promise":"读者期待","emotional_turn":"关系/情绪变化"}}]}}

范围：第{window_start}-{window_end}章
父级大故事：{parent.title if parent else project.outline[:1000]}
父级目标：{parent.goal if parent else project.requirements[:800]}
父级冲突：{parent.conflict if parent else project.taboo[:500]}
创作圣经：{project.bible[:3000]}
要求：每个小故事必须有局部兑现，最后一个小故事承接父级高潮；只输出 JSON，总输出不超过900个汉字。"""
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback=fallback,
        temperature=0.35,
        max_output_tokens=1100,
    )
    raw_items = data.get("small_stories", []) if isinstance(data, dict) else []
    raw_items = [item for item in raw_items if isinstance(item, dict)] if isinstance(raw_items, list) else []
    normalized: List[Dict[str, Any]] = []
    for index, (start, end) in enumerate(specs, start=1):
        item = raw_items[index - 1] if index <= len(raw_items) else fallback["small_stories"][index - 1]
        normalized.append(
            {
                **item,
                "arc_type": "small",
                "title": str(item.get("title") or f"小故事{index}"),
                "chapter_start": start,
                "chapter_end": end,
                "goal": str(item.get("goal") or "推进阶段目标"),
                "conflict": str(item.get("conflict") or "阻碍升级"),
                "payoff": str(item.get("payoff") or "局部兑现"),
                "summary": str(item.get("turn") or "目标、阻碍、转折与兑现形成闭环"),
                "parent_title": parent.title if parent else "",
            }
        )
    persist_plot_arcs(
        session,
        project.id,
        normalized,
        replace=False,
        plan_version=max(1, project.plan_version),
    )


def _small_story_specs(start: int, end: int) -> List[tuple[int, int]]:
    total = max(1, end - start + 1)
    count = max(1, round(total / 5))
    return _partition_chapter_range(start, end, count)


async def generate_chapter_plan(
    session: Session,
    project_id: int,
    chapter_no: int,
    user_direction: str = "",
) -> ChapterPlan:
    project = _get_project(session, project_id)
    llm = LLMClient(project.model_name)
    await ensure_story_window(session, llm, project, chapter_no)
    recent = _recent_context(session, project_id, chapter_no)
    memory = _ledger_context(session, project_id, before_chapter=chapter_no)
    board = project_board(session, project_id)
    board_context = _format_board_context(board)
    task_context = _format_character_tasks(
        character_task_board(session, project_id, before_chapter=chapter_no)
    )
    query = f"{project.title} {project.genre} {project.protagonist} {project.requirements} {user_direction}"
    project_hits = search_project_memory(session, project_id, query, limit=8, before_chapter=chapter_no)
    compiled_context = compile_context(
        [
            ContextSection("创作圣经", project.bible, priority=100, max_chars=7000, required=True),
            ContextSection("全书大纲", project.outline, priority=98, max_chars=7000, required=True),
            ContextSection("最近章节", recent, priority=96, max_chars=4200, required=True),
            ContextSection("事实与伏笔", memory, priority=97, max_chars=4600, required=True),
            ContextSection("阶段看板", board_context, priority=78, max_chars=2600),
            ContextSection("人物任务板", task_context, priority=84, max_chars=3000),
            ContextSection("项目检索证据", format_evidence_hits(project_hits, "P"), priority=86, max_chars=4800),
            ContextSection("用户本章方向", user_direction, priority=100, max_chars=1600, required=bool(user_direction)),
        ],
        token_budget=max(6000, int(get_settings().writer_context_token_budget * 0.75)),
    )
    prompt = f"""请生成第 {chapter_no} 章章纲，输出 JSON：
{{
  "title": "章节标题",
  "arc": "本章所处大故事/小故事位置",
  "brief": "大致剧情走向，200-400字",
  "detailed": "细纲，按场景列出目标、阻碍、冲突、反转、结尾钩子",
  "entry_state": {{"time":"入章时间","location":"入章地点","character_states":{{"人物":"状态"}},"open_question":"承接问题"}},
  "exit_state": {{"time":"出章时间","location":"出章地点","character_states":{{"人物":"变化后状态"}},"new_question":"下一章接口"}},
  "scenes": [{{"title":"场景标题","pov":"视角人物","location":"地点","goal":"场景目标","obstacle":"阻碍","conflict":"冲突","turn":"转折","outcome":"场景结果","hook":"钩子","entry_state":{{}},"exit_state":{{}}}}]
}}

总输出控制在 900 个汉字以内，场景保留 3-5 个，信息必须具体可写。入章状态必须承接已发生事实，出章状态只能记录本章明确改变的内容。

按优先级和上下文预算编译后的资料：
{compiled_context["text"]}"""
    data = await llm.chat_json(
        SYSTEM_WRITER,
        prompt,
        fallback=_demo_chapter_plan_fallback(project, chapter_no, user_direction),
        temperature=0.45,
        max_output_tokens=900,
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
    plan.entry_state_json = json_dumps(data.get("entry_state", {}))
    plan.exit_state_json = json_dumps(data.get("exit_state", {}))
    plan.quality_json = json_dumps(chapter_plan_quality(data))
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
    project = _get_project(session, project_id)
    llm = LLMClient(project.model_name)
    memory_index = MemoryIndex(llm)
    plan = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id, ChapterPlan.chapter_no == chapter_no)
    ).first()
    if not plan:
        plan = await generate_chapter_plan(session, project_id, chapter_no, user_direction)
    last = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc(), Draft.id.desc())
    ).first()
    last_report = None
    if rewrite and last and last.id is not None:
        last_report = session.exec(
            select(QualityReport)
            .where(QualityReport.project_id == project_id, QualityReport.draft_id == last.id)
            .order_by(QualityReport.id.desc())
        ).first()
    scene_cards = session.exec(
        select(SceneCard)
        .where(SceneCard.project_id == project_id, SceneCard.chapter_no == chapter_no)
        .order_by(SceneCard.scene_index)
    ).all()
    scene_context = json_dumps(
        [
            {
                "scene": item.scene_index,
                "title": item.title,
                "pov": item.pov,
                "location": item.location,
                "goal": item.goal,
                "obstacle": item.obstacle,
                "conflict": item.conflict,
                "turn": item.turn,
                "outcome": item.outcome,
                "hook": item.hook,
                "entry_state": safe_json_loads(item.entry_state_json, {}),
                "exit_state": safe_json_loads(item.exit_state_json, {}),
            }
            for item in scene_cards
        ]
    )

    recent = _recent_context(session, project_id, chapter_no, limit=3)
    ledger = _ledger_context(session, project_id, before_chapter=chapter_no)
    style = _style_reference(session, project.style_reference_book_id)
    board = project_board(session, project_id)
    board_context = _format_board_context(board)
    task_context = _format_character_tasks(
        character_task_board(session, project_id, before_chapter=chapter_no)
    )
    query = f"{project.title} {project.genre} {project.protagonist} {plan.title} {plan.brief} {plan.detailed} {user_direction}"
    project_hits = search_project_memory(session, project_id, query, limit=10, before_chapter=chapter_no)
    retrieved = []
    if project.style_reference_book_id is not None:
        retrieved = await memory_index.search(
            session,
            query,
            book_id=project.style_reference_book_id,
            limit=5,
        )
    compiled_context = compile_context(
        [
            ContextSection("项目圣经", project.bible, priority=100, max_chars=7000, required=True),
            ContextSection("全书大纲", project.outline, priority=98, max_chars=7000, required=True),
            ContextSection("本章大致走向", plan.brief, priority=100, max_chars=1800, required=True),
            ContextSection("本章细纲", plan.detailed, priority=100, max_chars=3500, required=True),
            ContextSection("本章场景执行表", scene_context, priority=100, max_chars=4200, required=bool(scene_cards)),
            ContextSection("最近章节", recent, priority=96, max_chars=5000, required=True),
            ContextSection("事实与伏笔账本", ledger, priority=97, max_chars=5000, required=True),
            ContextSection("阶段看板", board_context, priority=76, max_chars=2600),
            ContextSection("人物任务板", task_context, priority=82, max_chars=3000),
            ContextSection("项目检索证据", format_evidence_hits(project_hits, "P"), priority=84, max_chars=5000),
            ContextSection("参考文风特征", str(style), priority=48, max_chars=2600),
            ContextSection("参考书检索证据", format_evidence_hits(retrieved, "B"), priority=30, max_chars=3600),
            ContextSection(
                "待修订旧稿",
                last.content if rewrite and last else "",
                priority=100,
                max_chars=12000,
                required=bool(rewrite and last),
            ),
            ContextSection(
                "旧稿质检报告",
                last_report.report_json if last_report else "",
                priority=100,
                max_chars=4200,
                required=bool(rewrite and last_report),
            ),
            ContextSection("用户补充", user_direction, priority=100, max_chars=1600, required=bool(user_direction)),
        ],
        token_budget=get_settings().writer_context_token_budget,
    )
    rewrite_instruction = ""
    if rewrite and last:
        rewrite_instruction = f"""
- 这是对现有 v{last.version} 正文的完整修订，不是另写一条不同剧情。
- 保留旧稿已经发生的关键事件、人物选择、事实变化、伏笔动作和章末接口，只修复质检问题与用户指定问题。
- 输出修订后的完整章节，不能只输出差异、修改说明或局部片段。
- 未被质检指出的问题不要无故改动，禁止为了润色引入新的设定冲突。
"""
    prompt = f"""请写第 {chapter_no} 章正文，输出 JSON：
{{
  "title": "章节标题",
  "content": "正文，中文网文连载风格，先完成流畅叙事，不要夹杂分析说明",
  "summary": "本章摘要",
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"本章关系变化","evidence":"正文证据"}}],
  "facts": [{{"type":"人物/世界观/因果/时间线","content":"新增或改变后的事实","supersedes":["被替代的旧事实原文"]}}],
  "clues": [{{"content":"伏笔内容","payoff_hint":"回收方向","action":"open/advanced/resolved","matches":"账本中被推进或回收的伏笔原文"}}]
}}

硬性要求：
- 原创表达，不复制参考文本句子。
- 严格承接最近章节和事实账本，避免人物状态错乱。
- 先按章纲完成主线，再补足细节、动作、心理和对话。
- 按场景执行表顺序完成目标-冲突-转折-结果；允许自然过渡，不得跳过关键兑现。
- 正文目标 2200-3000 个汉字；优先保证完整场景、关键兑现和结尾钩子。
- 章节末尾要留下下一章推进点。
- 引用标记只用于核对来源，不得出现在正文。
- 事实变化时用 supersedes 指向旧事实原文；推进或回收旧伏笔时用 matches 精确引用账本文本，禁止把同一伏笔重复登记为新伏笔。
{rewrite_instruction}

按优先级和上下文预算编译后的资料：
{compiled_context["text"]}

是否重写：{rewrite}"""
    fallback = _demo_draft_fallback(project, plan, chapter_no, user_direction, recent, ledger)
    settings = get_settings()
    if llm.available and settings.llm_max_output_tokens <= 2400:
        data = await _generate_segmented_draft(
            llm,
            project,
            plan,
            chapter_no,
            user_direction,
            compiled_context["text"],
            fallback,
        )
    else:
        data = await llm.chat_json(
            SYSTEM_WRITER,
            prompt,
            fallback=fallback,
            temperature=0.7,
            max_output_tokens=2600,
        )
    version = (last.version + 1) if last else 1
    draft = Draft(
        project_id=project_id,
        chapter_no=chapter_no,
        title=str(data.get("title", plan.title or f"第{chapter_no}章")),
        content=str(data.get("content", "")),
        summary=str(data.get("summary", "")),
        word_count=count_cjk_words(str(data.get("content", ""))),
        version=version,
        generation_json=json_dumps(
            {
                "pipeline": "chapter-plan-scenes-draft-quality-memory-v2",
                "context_manifest": compiled_context.get("manifest", []),
                "context_tokens": compiled_context.get("estimated_tokens", 0),
                "scene_count": len(scene_cards),
                "plan_quality": safe_json_loads(plan.quality_json, {}),
                "rewrite": bool(rewrite and last),
                "based_on_draft_id": last.id if rewrite and last else None,
                "llm": llm.status(),
            }
        ),
    )
    quality_data = await _quality_check_data(session, project, draft)
    return _persist_complete_draft(
        session,
        draft=draft,
        extraction_data=data,
        quality_data=quality_data,
        replace_chapter=last is not None,
    )


async def _generate_segmented_draft(
    llm: LLMClient,
    project: WritingProject,
    plan: ChapterPlan,
    chapter_no: int,
    user_direction: str,
    compiled_context: str,
    fallback: Dict[str, Any],
) -> Dict[str, Any]:
    first_prompt = f"""请写第 {chapter_no} 章正文的前半章，直接输出正文纯文本，不要 JSON、标题、分析或 Markdown。

硬性要求：
- 目标 1100-1400 个汉字，完成开场、目标建立和冲突升级，在明确的中段转折处停下。
- 严格遵守章纲、最近章节和事实账本；不要提前写本章结局。
- 使用中文网文连载风格、短段落和有效对话，引用标记不得进入正文。

用户补充：{user_direction}

按优先级和上下文预算编译后的资料：
{compiled_context}"""
    first_half = await _write_draft_segment(
        llm,
        first_prompt,
        max_output_tokens=1400,
        min_chars=1000,
    )
    second_prompt = f"""请承接已经写好的前半章，完成第 {chapter_no} 章后半章，直接输出正文纯文本，不要 JSON、标题、分析或 Markdown。

硬性要求：
- 后半章目标 1300-1600 个汉字，从前半章最后动作立即续写，不回顾、不复述。
- 完成章纲的转折、兑现和结尾钩子，不得省略收尾场景。

项目：{project.title}
本章标题方向：{plan.title}
本章走向：{plan.brief}
本章细纲：{plan.detailed}
用户补充：{user_direction}

已完成的前半章：
{first_half}"""
    second_half = await _write_draft_segment(
        llm,
        second_prompt,
        max_output_tokens=1700,
        min_chars=1200,
    )
    combined = "\n\n".join([first_half, second_half])
    metadata_prompt = f"""请从完整章节中抽取写作记忆，输出合法 JSON，不要包含正文：
{{
  "title": "章节标题",
  "summary": "整章摘要，100-180字",
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"本章关系变化","evidence":"正文证据"}}],
  "facts": [{{"type":"人物/世界观/因果/时间线","content":"新增或改变后的事实","supersedes":["被替代的旧事实原文"]}}],
  "clues": [{{"content":"伏笔内容","payoff_hint":"回收方向","action":"open/advanced/resolved","matches":"账本中被推进或回收的伏笔原文"}}]
}}

每类最多保留 6 项，只记录正文明确发生的内容。

项目：{project.title}
章纲标题：{plan.title}
完整正文：
{combined}"""
    grounded_summary = _manual_summary(combined)
    metadata_fallback = {
        "title": plan.title or str(fallback.get("title") or f"第{chapter_no}章"),
        "summary": grounded_summary,
        "characters": [],
        "relations": [],
        "facts": [
            {
                "type": "章节摘要",
                "content": grounded_summary,
                "evidence": "正文自动摘要",
            }
        ],
        "clues": [],
    }
    try:
        data = await llm.chat_json(
            SYSTEM_WRITER,
            metadata_prompt,
            fallback=metadata_fallback,
            temperature=0.2,
            max_output_tokens=600,
            stream=True,
        )
    except Exception as exc:
        if not is_retryable_llm_error(exc):
            raise
        data = dict(metadata_fallback)
        data["analysis_warnings"] = [f"记忆抽取中转失败，已使用正文兜底：{exc}"]
    data = _ground_draft_metadata(data, combined)
    data["content"] = combined
    if not data.get("title"):
        data["title"] = plan.title or f"第{chapter_no}章"
    if not data.get("summary") or data.get("summary") == metadata_fallback.get("summary"):
        data["summary"] = _manual_summary(combined)
    return data


def _ground_draft_metadata(data: Dict[str, Any], content: str) -> Dict[str, Any]:
    """Drop character and relation records that have no literal support in the draft."""
    grounded = dict(data or {})
    characters = []
    for item in grounded.get("characters", []) or []:
        if not isinstance(item, dict):
            continue
        name = "".join(str(item.get("name") or "").split())
        if name and name in content:
            characters.append(item)
    relations = []
    for item in grounded.get("relations", []) or []:
        if not isinstance(item, dict):
            continue
        source = "".join(str(item.get("source") or item.get("source_name") or "").split())
        target = "".join(str(item.get("target") or item.get("target_name") or "").split())
        if source and target and source in content and target in content:
            relations.append(item)
    grounded["characters"] = characters
    grounded["relations"] = relations
    return grounded


def _clean_draft_segment(content: str) -> str:
    cleaned = str(content or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:text|markdown)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


async def _write_draft_segment(
    llm: LLMClient,
    prompt: str,
    *,
    max_output_tokens: int,
    min_chars: int,
    max_attempts: int = 5,
) -> str:
    accumulated = ""
    last = ""
    useful_threshold = min(200, max(40, min_chars // 4))
    for attempt in range(max(1, max_attempts)):
        if accumulated:
            remaining = max(1, min_chars - count_cjk_words(accumulated))
            retry_prompt = f"""{prompt}

下面是已经写出的本段正文。请从最后一个动作立即续写，不回顾、不复述，
至少再补 {remaining} 个汉字，直到本段完整。只输出新增正文：
{accumulated}"""
        else:
            retry_note = ""
            if attempt:
                retry_note = (
                    f"\n\n上次输出过短。请重新完整写出本段，至少 {min_chars} 个汉字；"
                    "直接写正文，不要解释、道歉或只写开头一句。"
                )
            retry_prompt = prompt + retry_note
        try:
            piece = _clean_draft_segment(
                await llm.chat(
                    SYSTEM_WRITER,
                    retry_prompt,
                    temperature=0.7,
                    max_output_tokens=max_output_tokens,
                    stream=True,
                )
            )
        except Exception as exc:
            if attempt + 1 >= max_attempts or not is_retryable_llm_error(exc):
                raise
            await asyncio.sleep(min(8, 2 ** attempt))
            continue
        piece_count = count_cjk_words(piece)
        if not accumulated and piece_count >= min_chars:
            return piece
        if accumulated:
            if _segment_rewrites_existing(accumulated, piece):
                if piece_count > count_cjk_words(accumulated):
                    accumulated = piece
            elif piece_count >= max(40, useful_threshold // 2):
                accumulated = f"{accumulated}\n\n{piece}".strip()
        elif piece_count >= useful_threshold:
            accumulated = piece
        last = accumulated or piece
        if count_cjk_words(last) >= min_chars:
            return last
    raise RuntimeError(
        f"Draft segment returned only {count_cjk_words(last)} Chinese characters; "
        "refusing to save a partial chapter."
    )


def _segment_rewrites_existing(existing: str, candidate: str) -> bool:
    left = re.sub(r"\s+", "", existing)
    right = re.sub(r"\s+", "", candidate)
    if len(left) < 60 or len(right) < 60:
        return False
    prefix = left[:60]
    return right.startswith(prefix) or left.startswith(right[:60])


async def _extract_draft_memory_data(
    session: Session,
    project: WritingProject,
    draft: Draft,
) -> Dict[str, Any]:
    llm = LLMClient(project.model_name)
    prompt = f"""请从用户修订后的章节正文中抽取长篇写作记忆，输出 JSON：
{{
  "summary": "本章摘要",
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"关系","evidence":"证据"}}],
  "facts": [{{"type":"人物/世界观/因果/时间线/道具/能力","content":"事实","evidence":"证据","supersedes":["被替代的旧事实原文"]}}],
  "clues": [{{"content":"伏笔内容","payoff_hint":"回收方向","action":"open/advanced/resolved","matches":"账本中被推进或回收的伏笔原文"}}]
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
        max_output_tokens=900,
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
    return data


async def extract_draft_memory(session: Session, project_id: int, chapter_no: int, draft: Draft) -> Dict[str, Any]:
    project = _get_project(session, project_id)
    if draft.project_id != project_id or draft.chapter_no != chapter_no:
        raise ValueError("Draft does not belong to this project chapter.")
    data = await _extract_draft_memory_data(session, project, draft)
    try:
        session.add(draft)
        persist_extractions(
            session,
            project_id=project_id,
            chapter_no=chapter_no,
            data=data,
            replace_chapter=draft.version > 1,
            commit=False,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(draft)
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


def _build_manual_draft(
    session: Session,
    project_id: int,
    chapter_no: int,
    title: str,
    content: str,
    summary: str = "",
) -> tuple[Draft, bool]:
    _get_project(session, project_id)
    last = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc())
    ).first()
    return Draft(
        project_id=project_id,
        chapter_no=chapter_no,
        title=title or (last.title if last else f"第{chapter_no}章"),
        content=content,
        summary=summary or _manual_summary(content),
        word_count=count_cjk_words(content),
        version=(last.version + 1) if last else 1,
    ), last is not None


def save_manual_draft_only(
    session: Session,
    project_id: int,
    chapter_no: int,
    title: str,
    content: str,
    summary: str = "",
) -> Draft:
    draft, _ = _build_manual_draft(session, project_id, chapter_no, title, content, summary)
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
    project = _get_project(session, project_id)
    draft, replace_chapter = _build_manual_draft(
        session,
        project_id,
        chapter_no,
        title,
        content,
        summary,
    )
    extraction_data = await _extract_draft_memory_data(session, project, draft)
    quality_data = await _quality_check_data(session, project, draft)
    return _persist_complete_draft(
        session,
        draft=draft,
        extraction_data=extraction_data,
        quality_data=quality_data,
        replace_chapter=replace_chapter,
    )


async def _quality_check_data(
    session: Session,
    project: WritingProject,
    draft: Draft,
) -> Dict[str, Any]:
    llm = LLMClient(project.model_name)
    project_id = int(project.id or 0)
    ledger = _ledger_context(session, project_id, before_chapter=draft.chapter_no + 1)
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
    fallback = {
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
        }
    if get_settings().writer_ai_quality_check:
        data = await llm.chat_structured(
            SYSTEM_WRITER,
            prompt,
            schema=QualityCheckSchema,
            fallback=fallback,
            temperature=0.2,
        )
        data.setdefault("quality_mode", "api" if llm.available else "demo")
    else:
        data = QualityCheckSchema.model_validate(fallback).model_dump()
        data["quality_mode"] = "local_rules"
        data["analysis_warnings"] = ["AI 质检已针对当前慢中转关闭；分数来自本地规则与原创相似度检查。"]
    data["originality_check"] = originality
    data["market_reference"] = market
    return data


def _quality_report_from_data(
    project_id: int,
    chapter_no: int,
    draft_id: int,
    data: Dict[str, Any],
) -> QualityReport:
    return QualityReport(
        project_id=project_id,
        chapter_no=chapter_no,
        draft_id=draft_id,
        score=_to_int(data.get("score"), 0),
        report_json=json_dumps(data),
    )


def _apply_chapter_quality_status(
    session: Session,
    project_id: int,
    chapter_no: int,
    score: int,
) -> str:
    status = "written" if score >= 70 else "needs_revision"
    plan = session.exec(
        select(ChapterPlan).where(
            ChapterPlan.project_id == project_id,
            ChapterPlan.chapter_no == chapter_no,
        )
    ).first()
    if plan:
        plan.status = status
        plan.updated_at = now_utc()
        session.add(plan)
    scenes = session.exec(
        select(SceneCard).where(
            SceneCard.project_id == project_id,
            SceneCard.chapter_no == chapter_no,
        )
    ).all()
    for scene in scenes:
        scene.status = status
        scene.updated_at = now_utc()
        session.add(scene)
    return status


def _persist_complete_draft(
    session: Session,
    *,
    draft: Draft,
    extraction_data: Dict[str, Any],
    quality_data: Dict[str, Any],
    replace_chapter: bool,
) -> Draft:
    """Commit the chapter, mutable memory, and quality report as one unit."""
    try:
        session.add(draft)
        session.flush()
        if draft.id is None:
            raise RuntimeError("Draft id was not assigned.")
        persist_extractions(
            session,
            project_id=draft.project_id,
            chapter_no=draft.chapter_no,
            data=extraction_data,
            replace_chapter=replace_chapter,
            commit=False,
        )
        session.add(
            _quality_report_from_data(
                draft.project_id,
                draft.chapter_no,
                draft.id,
                quality_data,
            )
        )
        _apply_chapter_quality_status(
            session,
            draft.project_id,
            draft.chapter_no,
            _to_int(quality_data.get("score"), 0),
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(draft)
    return draft


async def quality_check(
    session: Session,
    project_id: int,
    chapter_no: int,
    draft_id: int,
) -> QualityReport:
    project = _get_project(session, project_id)
    draft = session.get(Draft, draft_id)
    if not draft or draft.project_id != project_id or draft.chapter_no != chapter_no:
        raise ValueError("Draft not found for this project chapter.")
    data = await _quality_check_data(session, project, draft)
    report = _quality_report_from_data(project_id, chapter_no, draft_id, data)
    session.add(report)
    _apply_chapter_quality_status(session, project_id, chapter_no, _to_int(data.get("score"), 0))
    session.commit()
    session.refresh(report)
    return report


def project_quality_debt(
    session: Session,
    project_id: int,
    threshold: int = 70,
) -> Dict[str, Any]:
    _get_project(session, project_id)
    threshold = max(1, min(100, int(threshold)))
    drafts = session.exec(
        select(Draft).where(Draft.project_id == project_id).order_by(Draft.chapter_no, Draft.version, Draft.id)
    ).all()
    reports = session.exec(
        select(QualityReport).where(QualityReport.project_id == project_id).order_by(QualityReport.id)
    ).all()
    plans = session.exec(
        select(ChapterPlan).where(ChapterPlan.project_id == project_id)
    ).all()

    latest_drafts: Dict[int, Draft] = {}
    version_counts: Dict[int, int] = {}
    for draft in drafts:
        version_counts[draft.chapter_no] = version_counts.get(draft.chapter_no, 0) + 1
        current = latest_drafts.get(draft.chapter_no)
        if current is None or (draft.version, draft.id or 0) >= (current.version, current.id or 0):
            latest_drafts[draft.chapter_no] = draft

    reports_by_draft: Dict[int, QualityReport] = {}
    for report in reports:
        if report.draft_id is not None:
            reports_by_draft[report.draft_id] = report
    plan_status = {plan.chapter_no: plan.status for plan in plans}

    items: List[Dict[str, Any]] = []
    scores: List[int] = []
    passing = 0
    for chapter_no in sorted(latest_drafts):
        draft = latest_drafts[chapter_no]
        report = reports_by_draft.get(int(draft.id or 0))
        report_data = safe_json_loads(report.report_json, {}) if report else {}
        score = int(report.score) if report else 0
        if report:
            scores.append(score)
        status = plan_status.get(chapter_no, "")
        has_debt = report is None or score < threshold or status == "needs_revision"
        if not has_debt:
            passing += 1
            continue
        severity = "critical" if report is None or score < max(50, threshold - 15) else "warning"
        items.append(
            {
                "chapter_no": chapter_no,
                "draft_id": draft.id,
                "version": draft.version,
                "version_count": version_counts.get(chapter_no, 1),
                "title": draft.title,
                "word_count": draft.word_count,
                "score": score if report else None,
                "status": status or "untracked",
                "severity": severity,
                "quality_mode": report_data.get("quality_mode", "unknown"),
                "issues": [str(item) for item in report_data.get("issues", []) if str(item).strip()][:8],
                "suggestions": [str(item) for item in report_data.get("suggestions", []) if str(item).strip()][:8],
            }
        )

    items.sort(key=lambda item: (0 if item["severity"] == "critical" else 1, item["score"] or 0, item["chapter_no"]))
    return {
        "project_id": project_id,
        "threshold": threshold,
        "summary": {
            "chapter_count": len(latest_drafts),
            "passing_count": passing,
            "debt_count": len(items),
            "critical_count": sum(item["severity"] == "critical" for item in items),
            "unscored_count": sum(item["score"] is None for item in items),
            "average_score": round(sum(scores) / len(scores), 1) if scores else 0,
        },
        "items": items,
    }


def _latest_quality_report_for_draft(
    session: Session,
    project_id: int,
    draft_id: Optional[int],
) -> Optional[QualityReport]:
    if draft_id is None:
        return None
    return session.exec(
        select(QualityReport)
        .where(QualityReport.project_id == project_id, QualityReport.draft_id == draft_id)
        .order_by(QualityReport.id.desc())
    ).first()


def _draft_result_payload(draft: Draft, report: Optional[QualityReport]) -> Dict[str, Any]:
    return {
        "draft": {
            "id": draft.id,
            "project_id": draft.project_id,
            "chapter_no": draft.chapter_no,
            "title": draft.title,
            "summary": draft.summary,
            "word_count": draft.word_count,
            "version": draft.version,
            "generation": safe_json_loads(draft.generation_json, {}),
        },
        "report": (
            {
                "id": report.id,
                "draft_id": report.draft_id,
                "score": report.score,
                "report": safe_json_loads(report.report_json, {}),
            }
            if report
            else None
        ),
    }


async def restore_draft_version(
    session: Session,
    project_id: int,
    chapter_no: int,
    source_draft_id: int,
) -> Dict[str, Any]:
    project = _get_project(session, project_id)
    source = session.get(Draft, source_draft_id)
    if not source or source.project_id != project_id or source.chapter_no != chapter_no:
        raise ValueError("Draft version not found for this project chapter.")
    latest = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc(), Draft.id.desc())
    ).first()
    restored = Draft(
        project_id=project_id,
        chapter_no=chapter_no,
        title=source.title,
        content=source.content,
        summary=source.summary,
        word_count=source.word_count,
        version=(latest.version + 1) if latest else 1,
        generation_json=json_dumps(
            {
                "pipeline": "draft-version-restore-v1",
                "restored_from_draft_id": source.id,
                "restored_from_version": source.version,
            }
        ),
    )
    extraction_data = await _extract_draft_memory_data(session, project, restored)
    quality_data = await _quality_check_data(session, project, restored)
    restored = _persist_complete_draft(
        session,
        draft=restored,
        extraction_data=extraction_data,
        quality_data=quality_data,
        replace_chapter=latest is not None,
    )
    report = _latest_quality_report_for_draft(session, project_id, restored.id)
    result = _draft_result_payload(restored, report)
    result.update(
        {
            "project_id": project_id,
            "chapter_no": chapter_no,
            "restored_from_draft_id": source.id,
            "restored_from_version": source.version,
        }
    )
    return result


async def revise_chapter(
    session: Session,
    project_id: int,
    chapter_no: int,
    *,
    target_score: int = 78,
    max_rounds: int = 1,
    user_direction: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    _get_project(session, project_id)
    target_score = max(50, min(95, int(target_score)))
    max_rounds = max(1, min(3, int(max_rounds)))
    current = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc(), Draft.id.desc())
    ).first()
    if not current:
        raise ValueError("Draft not found for this project chapter.")
    current_report = _latest_quality_report_for_draft(session, project_id, current.id)
    if current_report is None:
        current_report = await quality_check(session, project_id, chapter_no, int(current.id or 0))

    initial_draft = current
    initial_score = int(current_report.score)
    history: List[Dict[str, Any]] = []
    if initial_score >= target_score and not force:
        result = _draft_result_payload(current, current_report)
        result.update(
            {
                "project_id": project_id,
                "chapter_no": chapter_no,
                "initial_score": initial_score,
                "final_score": initial_score,
                "target_score": target_score,
                "target_reached": True,
                "rounds": history,
                "skipped": "already_passed",
            }
        )
        return result

    best_draft = current
    best_report = current_report
    for round_no in range(1, max_rounds + 1):
        report_data = safe_json_loads(current_report.report_json, {})
        issues = [str(item) for item in report_data.get("issues", []) if str(item).strip()]
        suggestions = [str(item) for item in report_data.get("suggestions", []) if str(item).strip()]
        revision_direction = "\n".join(
            item
            for item in [
                f"质量修订第 {round_no}/{max_rounds} 轮，目标分 {target_score}。",
                "必须保留旧稿已经发生的剧情事实与章末接口，只修改存在问题的表达和执行。",
                "待修问题：" + "；".join(issues[:8]) if issues else "",
                "修改建议：" + "；".join(suggestions[:8]) if suggestions else "",
                user_direction.strip(),
            ]
            if item
        )
        revised = await generate_draft(
            session,
            project_id,
            chapter_no,
            rewrite=True,
            user_direction=revision_direction,
        )
        revised_report = _latest_quality_report_for_draft(session, project_id, revised.id)
        revised_score = int(revised_report.score) if revised_report else 0
        history.append(
            {
                "round": round_no,
                "draft_id": revised.id,
                "version": revised.version,
                "score": revised_score,
                "previous_score": int(current_report.score),
            }
        )
        current = revised
        current_report = revised_report or current_report
        if revised_report and revised_score > int(best_report.score):
            best_draft = revised
            best_report = revised_report
        if revised_score >= target_score:
            break

    rolled_back = False
    if current.id != best_draft.id and int(current_report.score) < int(best_report.score):
        restored = await restore_draft_version(session, project_id, chapter_no, int(best_draft.id or 0))
        current = session.get(Draft, int(restored["draft"]["id"])) or best_draft
        current_report = _latest_quality_report_for_draft(session, project_id, current.id) or best_report
        rolled_back = True

    result = _draft_result_payload(current, current_report)
    result.update(
        {
            "project_id": project_id,
            "chapter_no": chapter_no,
            "initial_draft_id": initial_draft.id,
            "initial_score": initial_score,
            "final_score": int(current_report.score),
            "target_score": target_score,
            "target_reached": int(current_report.score) >= target_score,
            "rounds": history,
            "rolled_back_after_regression": rolled_back,
        }
    )
    return result


async def continuity_audit(session: Session, project_id: int) -> Dict[str, Any]:
    project = _get_project(session, project_id)
    llm = LLMClient(project.model_name)
    drafts = _latest_drafts(session, project_id)
    characters = session.exec(select(Character).where(Character.project_id == project_id)).all()
    all_relations = session.exec(
        select(Relation)
        .where(Relation.project_id == project_id)
        .order_by(Relation.chapter_end.desc(), Relation.id.desc())
    ).all()
    all_facts = session.exec(
        select(Fact)
        .where(Fact.project_id == project_id)
        .order_by(Fact.chapter_no.desc(), Fact.id.desc())
    ).all()
    all_clues = session.exec(
        select(Clue)
        .where(Clue.project_id == project_id)
        .order_by(Clue.introduced_chapter, Clue.id)
    ).all()
    relations = all_relations[:160]
    active_facts = [item for item in all_facts if item.status == "active"]
    inactive_facts = [item for item in all_facts if item.status != "active"]
    facts = _balanced_fact_window(active_facts, 200) + inactive_facts[:40]
    open_clues = [item for item in all_clues if item.status == "open"]
    resolved_clues = sorted(
        (item for item in all_clues if item.status != "open"),
        key=lambda item: (item.resolved_chapter or 0, item.id or 0),
        reverse=True,
    )
    clues = _balanced_clue_window(open_clues, 120) + resolved_clues[:40]
    structure = project_structure(session, project_id)
    audit_structure = {
        "arcs": structure["arcs"],
        "recent_scenes": structure["scenes"][-120:],
        "total_scene_count": len(structure["scenes"]),
    }
    board = project_board(session, project_id)
    character_tasks = character_task_board(session, project_id)
    market = project_market_reference(session, project_id)
    local = _local_continuity_risks(characters, all_facts, all_clues, drafts)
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
{json_dumps(audit_structure)}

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
        max_output_tokens=900,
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
    memory = clear_project_chapter_extractions(session, project_id, chapter_no)
    for item in plans + drafts + reports + scenes:
        session.delete(item)
    session.commit()
    return {
        "plans": len(plans),
        "drafts": len(drafts),
        "reports": len(reports),
        "scenes": len(scenes),
        **memory,
    }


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
        plan = session.exec(
            select(ChapterPlan).where(
                ChapterPlan.project_id == project_id,
                ChapterPlan.chapter_no == chapter_no,
            )
        ).first()
        if not plan:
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
    target_chapters: int = 0,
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
            target_chapters=target_chapters,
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


def _plot_arc_payload(arc: PlotArc) -> Dict[str, Any]:
    payload = _serializable_model(arc)
    payload["raw"] = safe_json_loads(arc.raw_json, {})
    payload.pop("raw_json", None)
    return payload


def _scene_card_payload(scene: SceneCard) -> Dict[str, Any]:
    payload = _serializable_model(scene)
    payload["entry_state"] = safe_json_loads(scene.entry_state_json, {})
    payload["exit_state"] = safe_json_loads(scene.exit_state_json, {})
    payload.pop("entry_state_json", None)
    payload.pop("exit_state_json", None)
    return payload


def _chapter_plan_payload(plan: ChapterPlan) -> Dict[str, Any]:
    payload = _serializable_model(plan)
    payload["entry_state"] = safe_json_loads(plan.entry_state_json, {})
    payload["exit_state"] = safe_json_loads(plan.exit_state_json, {})
    payload["quality"] = safe_json_loads(plan.quality_json, {})
    payload.pop("entry_state_json", None)
    payload.pop("exit_state_json", None)
    payload.pop("quality_json", None)
    return payload


def project_structure(
    session: Session,
    project_id: int,
    chapter_start: Optional[int] = None,
    chapter_end: Optional[int] = None,
) -> Dict[str, Any]:
    arcs = session.exec(
        select(PlotArc).where(PlotArc.project_id == project_id).order_by(PlotArc.order_index, PlotArc.chapter_start)
    ).all()
    scene_query = select(SceneCard).where(SceneCard.project_id == project_id)
    if chapter_start is not None:
        scene_query = scene_query.where(SceneCard.chapter_no >= chapter_start)
    if chapter_end is not None:
        scene_query = scene_query.where(SceneCard.chapter_no <= chapter_end)
    scenes = session.exec(scene_query.order_by(SceneCard.chapter_no, SceneCard.scene_index)).all()
    return {
        "arcs": [_plot_arc_payload(arc) for arc in arcs],
        "scenes": [_scene_card_payload(scene) for scene in scenes],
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
    character_tasks = character_task_board(session, project_id, before_chapter=chapter_no)
    active_arcs = [
        arc
        for arc in structure["arcs"]
        if int(arc.get("chapter_start", 0) or 0) <= chapter_no <= int(arc.get("chapter_end", 0) or 0)
    ]
    scenes = [
        scene for scene in structure["scenes"] if int(scene.get("chapter_no", 0) or 0) == chapter_no
    ]
    characters = [
        item
        for item in session.exec(select(Character).where(Character.project_id == project_id).limit(80)).all()
        if _chapter_marker_before(item.first_seen, chapter_no)
    ]
    relations = [
        item
        for item in session.exec(select(Relation).where(Relation.project_id == project_id).limit(120)).all()
        if item.chapter_start is None or item.chapter_start < chapter_no
    ]
    style = _style_reference(session, project.style_reference_book_id)
    query = f"{project.title} {project.genre} {project.protagonist} {plan.brief if plan else ''} {user_direction}"
    project_hits = search_project_memory(session, project_id, query, limit=10, before_chapter=chapter_no)
    reference_hits = []
    if project.style_reference_book_id is not None:
        reference_hits = await MemoryIndex(LLMClient()).search(
            session,
            query,
            book_id=project.style_reference_book_id,
            limit=5,
        )
    compiled = compile_context(
        [
            ContextSection("项目圣经", project.bible, priority=100, max_chars=7000, required=True),
            ContextSection("全书大纲", project.outline, priority=98, max_chars=7000, required=True),
            ContextSection("最近章节", _recent_context(session, project_id, chapter_no, limit=3), priority=96, max_chars=5000),
            ContextSection(
                "事实与伏笔",
                _ledger_context(session, project_id, before_chapter=chapter_no),
                priority=97,
                max_chars=5000,
            ),
            ContextSection("项目检索证据", format_evidence_hits(project_hits, "P"), priority=84, max_chars=5000),
            ContextSection("参考书检索证据", format_evidence_hits(reference_hits, "B"), priority=30, max_chars=3600),
        ],
        token_budget=get_settings().writer_context_token_budget,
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
        "chapter_plan": _chapter_plan_payload(plan) if plan else None,
        "active_arcs": active_arcs,
        "scene_cards": scenes,
        "recent_context": _recent_context(session, project_id, chapter_no, limit=3),
        "ledger": _ledger_context(session, project_id, before_chapter=chapter_no),
        "characters": [character.model_dump() for character in characters],
        "relations": [relation.model_dump() for relation in relations],
        "style_reference": style,
        "reference_hits": reference_hits,
        "project_hits": project_hits,
        "board": board,
        "character_tasks": character_tasks,
        "compiled_context": compiled,
    }


def persist_plot_arcs(
    session: Session,
    project_id: int,
    arcs: Any,
    *,
    replace: bool = True,
    plan_version: int = 1,
) -> None:
    if not isinstance(arcs, list):
        return
    existing = session.exec(select(PlotArc).where(PlotArc.project_id == project_id)).all()
    if replace:
        for row in existing:
            session.delete(row)
        existing = []
    next_order = max([row.order_index for row in existing] or [0])
    for index, item in enumerate(arcs, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or f"故事线 {index}")
        arc_type = str(item.get("arc_type") or "major")
        chapter_start = _to_int(item.get("chapter_start"), index)
        chapter_end = max(chapter_start, _to_int(item.get("chapter_end"), chapter_start))
        row = next(
            (
                candidate
                for candidate in existing
                if candidate.arc_type == arc_type
                and candidate.chapter_start == chapter_start
                and candidate.chapter_end == chapter_end
            ),
            None,
        )
        if row is None:
            row = PlotArc(
                project_id=project_id,
                arc_type=arc_type,
                title=title,
                chapter_start=chapter_start,
                chapter_end=chapter_end,
            )
        row.title = title
        row.goal = str(item.get("goal") or "")
        row.conflict = str(item.get("conflict") or "")
        row.payoff = str(item.get("payoff") or "")
        row.summary = str(item.get("summary") or "")
        row.promise = str(item.get("promise") or "")
        row.escalation = str(item.get("escalation") or "")
        row.emotional_turn = str(item.get("emotional_turn") or "")
        row.parent_title = str(item.get("parent_title") or "")
        row.raw_json = json_dumps(item)
        row.plan_version = max(1, plan_version)
        row.order_index = index if replace else (row.order_index or next_order + index)
        row.updated_at = now_utc()
        session.add(row)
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
                outcome=str(item.get("outcome") or ""),
                hook=str(item.get("hook") or ""),
                entry_state_json=json_dumps(item.get("entry_state", {})),
                exit_state_json=json_dumps(item.get("exit_state", {})),
            )
        )
    session.commit()


def chapter_plan_quality(data: Dict[str, Any]) -> Dict[str, Any]:
    issues: List[str] = []
    for key, label in (("brief", "大致走向"), ("detailed", "细纲"), ("arc", "故事位置")):
        if len(str(data.get(key) or "").strip()) < 12:
            issues.append(f"{label}过短或缺失")
    scenes = [item for item in data.get("scenes", []) if isinstance(item, dict)] if isinstance(data.get("scenes"), list) else []
    if len(scenes) < 2:
        issues.append("场景卡不足2个")
    incomplete = 0
    for scene in scenes:
        if not scene.get("goal") or not (scene.get("conflict") or scene.get("obstacle")) or not (scene.get("turn") or scene.get("outcome")):
            incomplete += 1
    if incomplete:
        issues.append(f"{incomplete}个场景缺少目标-冲突-转折/结果")
    if not isinstance(data.get("entry_state"), dict) or not isinstance(data.get("exit_state"), dict):
        issues.append("缺少入章/出章状态")
    score = max(0, 100 - len(issues) * 18)
    return {"score": score, "ok": score >= 70, "issues": issues}


def _to_int(value: Any, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _manual_summary(content: str) -> str:
    normalized = re.sub(r"\s+", " ", content).strip()
    if not normalized:
        return "人工保存章节，暂无摘要。"
    if len(normalized) <= 280:
        return normalized
    return f"{normalized[:135].rstrip()} …… {normalized[-135:].lstrip()}"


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
        if fact.status != "active":
            continue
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


def _ledger_context(
    session: Session,
    project_id: int,
    before_chapter: Optional[int] = None,
) -> str:
    facts = session.exec(
        select(Fact)
        .where(Fact.project_id == project_id, Fact.status == "active")
        .order_by(Fact.chapter_no.desc(), Fact.id.desc())
    ).all()
    clues = session.exec(
        select(Clue)
        .where(Clue.project_id == project_id, Clue.status == "open")
        .order_by(Clue.introduced_chapter, Clue.id)
    ).all()
    if before_chapter is not None:
        facts = [
            item
            for item in facts
            if (item.chapter_no is None or item.chapter_no < before_chapter)
            and (item.valid_from_chapter is None or item.valid_from_chapter < before_chapter)
            and (item.valid_to_chapter is None or item.valid_to_chapter >= before_chapter)
        ]
        clues = [
            item
            for item in clues
            if item.introduced_chapter is None or item.introduced_chapter < before_chapter
        ]
    facts = _balanced_fact_window(facts, limit=30)
    clues = _balanced_clue_window(clues, limit=20)
    fact_lines = [
        f"- [第{fact.chapter_no or '?'}章/{fact.fact_type}] {fact.content}"
        for fact in facts
    ]
    clue_lines = [
        f"- [第{clue.introduced_chapter or '?'}章] {clue.content} -> {clue.payoff_hint or '未设回收方向'}"
        for clue in clues
    ]
    return "事实账本：\n" + ("\n".join(fact_lines) or "无") + "\n伏笔账本：\n" + ("\n".join(clue_lines) or "无")


def _balanced_fact_window(facts: List[Fact], limit: int) -> List[Fact]:
    """Keep project-level rules while reserving most of the budget for recent facts."""
    if limit <= 0:
        return []
    global_facts = [item for item in facts if item.chapter_no is None]
    chapter_facts = [item for item in facts if item.chapter_no is not None]
    selected = global_facts[: min(8, limit)]
    selected.extend(chapter_facts[: max(0, limit - len(selected))])
    return selected[:limit]


def _balanced_clue_window(clues: List[Clue], limit: int) -> List[Clue]:
    """Mix overdue and recent clues so neither end of a long novel disappears."""
    if limit <= 0 or not clues:
        return []
    ordered = sorted(
        clues,
        key=lambda item: (item.introduced_chapter is not None, item.introduced_chapter or 0, item.id or 0),
    )
    old_budget = min(len(ordered), max(1, limit // 2))
    candidates = ordered[:old_budget] + list(reversed(ordered[-(limit - old_budget) :]))
    selected: List[Clue] = []
    seen = set()
    for item in candidates:
        key = item.id if item.id is not None else (item.introduced_chapter, item.content)
        if key in seen:
            continue
        seen.add(key)
        selected.append(item)
        if len(selected) >= limit:
            break
    return selected


def _chapter_marker_before(value: Any, chapter_no: int) -> bool:
    if value is None or not str(value).strip():
        return True
    try:
        return int(str(value).strip()) < chapter_no
    except ValueError:
        return True


def _demo_stage(chapter_no: int) -> Dict[str, str]:
    """把长篇拆成可循环的阶段性节拍，让演示模式 100 章也能看出推进。"""
    stages = [
        {"name": "立旗", "goal": "建立目标与压力", "obstacle": "信息差和第一次围堵", "turn": "得到关键线索", "hook": "更大势力入场"},
        {"name": "试探", "goal": "试探敌我边界", "obstacle": "盟友隐瞒与敌人示好", "turn": "识破一次假象", "hook": "内部出现裂痕"},
        {"name": "升级", "goal": "争夺关键资源", "obstacle": "强敌压制与资源枯竭", "turn": "完成一次小胜", "hook": "代价开始显现"},
        {"name": "反噬", "goal": "消化胜利代价", "obstacle": "反噬与旧友背叛", "turn": "重新确认真正盟友", "hook": "旧账被揭开"},
        {"name": "对决", "goal": "正面硬刚敌方核心", "obstacle": "人数与信息双重劣势", "turn": "逼出敌方底牌", "hook": "更大阴谋浮现"},
        {"name": "重构", "goal": "重组阵营与目标", "obstacle": "信任危机与路线分歧", "turn": "确立新秩序雏形", "hook": "终局倒计时开启"},
    ]
    return stages[(max(1, chapter_no) - 1) % len(stages)]


def _demo_cast(project: WritingProject) -> Dict[str, str]:
    hero = (project.protagonist or "").strip() or "林澈"
    return {
        "hero": hero,
        "ally": "许晚",
        "fixer": "沈鸦",
        "cop": "陈锋",
        "boss": "周凛",
        "villain": "玉散人",
        "blade": "血散人",
        "shadow": "阴散人",
        "token": "星图铜钱",
    }


def _demo_chapter_plan_fallback(
    project: WritingProject,
    chapter_no: int,
    user_direction: str = "",
) -> Dict[str, Any]:
    cast = _demo_cast(project)
    stage = _demo_stage(chapter_no)
    unit = (chapter_no - 1) // 10 + 1
    title = f"第{chapter_no}章 {stage['name']}·第{unit}卷"
    hero = cast["hero"]
    return {
        "title": title,
        "arc": f"第{unit}卷 / {stage['name']}阶段",
        "brief": (
            f"{hero}在第{chapter_no}章进入「{stage['name']}」阶段，目标是{stage['goal']}。"
            f"本章主要阻碍是{stage['obstacle']}，中段发生{stage['turn']}，结尾以{stage['hook']}收束。"
            f"{('用户方向：' + user_direction[:120]) if user_direction else ''}"
        ),
        "detailed": (
            f"场景一：{hero}与{cast['ally']}确认本章目标——{stage['goal']}。"
            f"场景二：{cast['cop']}或{cast['boss']}制造阻碍——{stage['obstacle']}，{cast['fixer']}提供灰市情报。"
            f"场景三：{cast['blade']}/{cast['shadow']}/{cast['villain']}一线施压，{hero}依靠{cast['token']}完成{stage['turn']}，"
            f"并以{stage['hook']}钩住下一章。"
        ),
        "scenes": [
            {
                "title": f"{stage['name']}开场",
                "pov": hero,
                "location": "旧街/巡夜司边界",
                "goal": stage["goal"],
                "obstacle": stage["obstacle"],
                "conflict": f"{hero}与对手围绕{cast['token']}发生冲突",
                "turn": stage["turn"],
                "hook": stage["hook"],
            }
        ],
    }


def _demo_draft_fallback(
    project: WritingProject,
    plan: ChapterPlan,
    chapter_no: int,
    user_direction: str = "",
    recent: str = "",
    ledger: str = "",
) -> Dict[str, Any]:
    cast = _demo_cast(project)
    stage = _demo_stage(chapter_no)
    unit = (chapter_no - 1) // 10 + 1
    hero = cast["hero"]
    title = plan.title or f"第{chapter_no}章 {stage['name']}·第{unit}卷"
    prev_hint = "前文的压力还没散尽" if "暂无" in (recent or "") else "承接上一章留下的问题"
    direction_line = f"他心里反复掂量着：{user_direction[:80]}。" if user_direction.strip() else ""
    content = (
        f"第{chapter_no}章的雨还没停，{hero}把{cast['token']}握得更紧。{prev_hint}，"
        f"他知道自己已经走到「{stage['name']}」阶段：{stage['goal']}。\n\n"
        f"{cast['ally']}在巷口等他，声音压得很低：“巡夜司那边，{cast['cop']}和{cast['boss']}不是一条心。"
        f"你要是还想保旧街，就别再单独行动。”{hero}点头，却没有把全部计划说完。"
        f"{direction_line}\n\n"
        f"灰市里，{cast['fixer']}甩来一份残缺名单：“{cast['villain']}的人已经进城，{cast['blade']}负责撕口子，"
        f"{cast['shadow']}负责抹痕迹。你们要的不是赢一场，是别在这一章把命交代了。”"
        f"话音未落，外面便响起刀鞘摩擦声——{stage['obstacle']}来了。\n\n"
        f"{hero}被迫应战。他不再硬刚全部敌手，而是借{cast['token']}的星光撕开一条生路，"
        f"完成了本章的关键转折：{stage['turn']}。可就在所有人以为压力暂缓时，"
        f"远处传来更冷的消息——{stage['hook']}。\n\n"
        f"章末，{hero}回头看了一眼旧街的灯火。他明白第{chapter_no}章只是长线里的一环："
        f"盟友、刀口与阴谋都还在加码，下一章不会更轻松。"
    )
    return {
        "title": title,
        "content": content,
        "summary": (
            f"第{chapter_no}章（{stage['name']}）：{hero}以{stage['goal']}为目标，"
            f"遭遇{stage['obstacle']}，完成{stage['turn']}，并以{stage['hook']}收尾。"
        ),
        "characters": [
            {"name": hero, "role": "主角", "motivation": stage["goal"], "state": f"完成第{chapter_no}章转折，压力未解除"},
            {"name": cast["ally"], "role": "盟友", "motivation": "保护旧街与主角", "state": "继续跟随但不完全知情"},
            {"name": cast["fixer"], "role": "灰市掮客", "motivation": "交易情报与自保", "state": "提供关键名单"},
            {"name": cast["villain"], "role": "血魇门核心", "motivation": "夺取铜钱与城池控制权", "state": "持续施压"},
        ],
        "relations": [
            {"source": hero, "target": cast["ally"], "type": "协作", "evidence": f"第{chapter_no}章共同行动"},
            {"source": cast["villain"], "target": cast["blade"], "type": "同门/师承", "evidence": "血魇门指挥链"},
            {"source": cast["villain"], "target": cast["shadow"], "type": "同门/师承", "evidence": "血魇门指挥链"},
            {"source": hero, "target": cast["villain"], "type": "冲突", "evidence": f"第{chapter_no}章对峙"},
        ],
        "facts": [
            {
                "type": "剧情推进",
                "content": f"第{chapter_no}章进入{stage['name']}阶段，目标为{stage['goal']}",
                "evidence": title,
            },
            {
                "type": "道具",
                "content": f"{hero}继续持有并使用{cast['token']}",
                "evidence": f"第{chapter_no}章正文",
            },
        ],
        "clues": [
            {
                "content": f"{stage['hook']}",
                "payoff_hint": f"将在后续第{chapter_no + 1}-{chapter_no + 3}章推进或回收",
            }
        ],
    }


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
