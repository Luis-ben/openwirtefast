from typing import Any, Dict, List, Tuple

from sqlalchemy import func
from sqlmodel import Session, select

from .analysis_runs import fail_analysis_run
from .analyzer import analyze_book, prepare_book_analysis_run
from .config import get_settings
from .database import session_scope
from .integrity import mark_analysis_provenance
from .jobs import ensure_job_active, get_job_checkpoint, register_job_handler, update_job
from .llm import LLMClient
from .models import AnalysisRun, Draft, WritingProject, now_utc
from .writer import (
    auto_write_pipeline,
    continue_writing,
    continuity_audit,
    export_project_markdown,
    restore_draft_version,
    revise_chapter,
)


def register_default_job_handlers() -> None:
    register_job_handler("book_analysis", _run_book_analysis)
    register_job_handler("continue_writing", _run_continue_writing)
    register_job_handler("novel_marathon", _run_novel_marathon)
    register_job_handler("auto_write", _run_auto_write)
    register_job_handler("revise_chapter", _run_revise_chapter)
    register_job_handler("restore_draft", _run_restore_draft)


async def _run_book_analysis(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    book_id = int(payload["book_id"])

    def progress(value: int, message: str) -> None:
        ensure_job_active(job_id)
        update_job(
            job_id,
            progress=value,
            message=message,
            checkpoint={"stage_message": message, "progress": value},
            heartbeat=True,
        )

    checkpoint = get_job_checkpoint(job_id)
    run_id = str(checkpoint.get("analysis_run_id") or "") or None
    run_id = prepare_book_analysis_run(
        book_id,
        mode=payload.get("mode"),
        depth=payload.get("depth"),
        run_id=run_id,
    )
    update_job(
        job_id,
        checkpoint={"analysis_run_id": run_id},
        heartbeat=True,
    )
    try:
        result = await analyze_book(
            book_id,
            progress,
            mode=payload.get("mode"),
            depth=payload.get("depth"),
            run_id=run_id,
        )
    except BaseException as exc:
        with session_scope() as session:
            run = session.get(AnalysisRun, run_id)
            if run:
                fail_analysis_run(session, run, exc)
        raise
    with session_scope() as session:
        mark_analysis_provenance(session, book_id, result, LLMClient().status())
    return result


async def _run_continue_writing(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    project_id = int(payload["project_id"])
    start_chapter = int(payload["start_chapter"])
    count = int(payload.get("count") or 1)
    user_direction = str(payload.get("user_direction") or "")
    drafts = []
    with session_scope() as session:
        for offset in range(count):
            ensure_job_active(job_id)
            chapter_no = start_chapter + offset
            update_job(
                job_id,
                progress=min(95, int(offset / max(1, count) * 90) + 5),
                message=f"正在生成第 {chapter_no} 章",
                checkpoint={"chapter_no": chapter_no, "completed": offset},
                heartbeat=True,
            )
            generated = await continue_writing(session, project_id, chapter_no, 1, user_direction)
            drafts.extend(_draft_payload(draft) for draft in generated)
    return {"project_id": project_id, "drafts": drafts}


async def _run_revise_chapter(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    project_id = int(payload["project_id"])
    chapter_no = int(payload["chapter_no"])
    update_job(
        job_id,
        progress=8,
        message=f"正在读取第 {chapter_no} 章旧稿与质检报告",
        checkpoint={"project_id": project_id, "chapter_no": chapter_no, "stage": "prepare"},
        heartbeat=True,
    )
    ensure_job_active(job_id)
    with session_scope() as session:
        result = await revise_chapter(
            session,
            project_id,
            chapter_no,
            target_score=int(payload.get("target_score") or 78),
            max_rounds=int(payload.get("max_rounds") or 1),
            user_direction=str(payload.get("user_direction") or ""),
            force=bool(payload.get("force", False)),
        )
    update_job(
        job_id,
        progress=98,
        message=f"第 {chapter_no} 章修订完成，得分 {result.get('final_score', 0)}",
        checkpoint={
            "stage": "completed",
            "final_score": result.get("final_score"),
            "target_reached": result.get("target_reached"),
            "version": (result.get("draft") or {}).get("version"),
        },
        heartbeat=True,
    )
    return result


async def _run_restore_draft(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    project_id = int(payload["project_id"])
    chapter_no = int(payload["chapter_no"])
    draft_id = int(payload["draft_id"])
    update_job(
        job_id,
        progress=10,
        message=f"正在恢复第 {chapter_no} 章历史版本",
        checkpoint={"project_id": project_id, "chapter_no": chapter_no, "draft_id": draft_id},
        heartbeat=True,
    )
    ensure_job_active(job_id)
    with session_scope() as session:
        result = await restore_draft_version(session, project_id, chapter_no, draft_id)
    update_job(
        job_id,
        progress=98,
        message=f"第 {chapter_no} 章已恢复为新版本 v{(result.get('draft') or {}).get('version', '')}",
        checkpoint={"stage": "completed", "version": (result.get("draft") or {}).get("version")},
        heartbeat=True,
    )
    return result


async def _run_novel_marathon(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    project_id = int(payload["project_id"])
    start_chapter = max(1, int(payload.get("start_chapter") or 1))
    target_words = max(10_000, int(payload.get("target_words") or 2_000_000))
    requested_target_chapters = max(0, int(payload.get("target_chapters") or 0))
    minimum_chapter = max(start_chapter, int(payload.get("minimum_chapter") or 650))
    max_chapter = max(minimum_chapter, int(payload.get("max_chapter") or minimum_chapter))
    audit_every = max(0, int(payload.get("audit_every_chapters") or 0))
    base_direction = str(payload.get("user_direction") or "").strip()
    checkpoint = get_job_checkpoint(job_id)
    audit_actions = [str(item) for item in checkpoint.get("audit_actions", []) if str(item).strip()]
    project_guidance = ""
    target_chapters = requested_target_chapters or minimum_chapter

    with session_scope() as session:
        project = session.get(WritingProject, project_id)
        if not project:
            raise ValueError("Project not found.")
        project.target_words = target_words
        target_chapters = requested_target_chapters or max(project.target_chapters, minimum_chapter)
        project.target_chapters = target_chapters
        project.status = "writing"
        project.updated_at = now_utc()
        session.add(project)
        project_guidance = _marathon_project_guidance(project)
        total_words, chapter_numbers, _ = _marathon_snapshot(
            session,
            project_id,
            start_chapter,
            max_chapter,
        )
    if "initial_words" not in checkpoint:
        update_job(
            job_id,
            checkpoint={
                "initial_words": total_words,
                "initial_chapter_count": len(chapter_numbers),
                "target_words": target_words,
                "target_chapters": target_chapters,
                "minimum_chapter": minimum_chapter,
                "max_chapter": max_chapter,
            },
            heartbeat=True,
        )
    else:
        update_job(
            job_id,
            checkpoint={
                "target_words": target_words,
                "target_chapters": target_chapters,
                "minimum_chapter": minimum_chapter,
                "max_chapter": max_chapter,
            },
            heartbeat=True,
        )

    while True:
        ensure_job_active(job_id)
        with session_scope() as session:
            total_words, chapter_numbers, next_chapter = _marathon_snapshot(
                session,
                project_id,
                start_chapter,
                max_chapter,
            )

        minimum_complete = all(
            chapter_no in chapter_numbers
            for chapter_no in range(start_chapter, minimum_chapter + 1)
        )
        if total_words >= target_words and minimum_complete:
            break
        if next_chapter > max_chapter:
            return _marathon_result(
                project_id,
                target_words,
                minimum_chapter,
                max_chapter,
                total_words,
                chapter_numbers,
                reached=False,
                stop_reason="max_chapter_reached_before_target",
            )

        progress = _marathon_progress(
            total_words,
            target_words,
            chapter_numbers,
            start_chapter,
            minimum_chapter,
        )
        update_job(
            job_id,
            progress=progress,
            message=(
                f"正在生成第 {next_chapter} 章；"
                f"当前 {total_words:,}/{target_words:,} 字"
            ),
            checkpoint={
                "chapter_no": next_chapter,
                "total_words": total_words,
                "completed_chapters": len(chapter_numbers),
            },
            heartbeat=True,
        )
        direction = _marathon_direction(
            base_direction,
            next_chapter,
            total_words,
            target_words,
            minimum_chapter,
            audit_actions,
            project_guidance,
        )
        with session_scope() as session:
            await continue_writing(session, project_id, next_chapter, 1, direction)

        with session_scope() as session:
            total_words, chapter_numbers, _ = _marathon_snapshot(
                session,
                project_id,
                start_chapter,
                max_chapter,
            )
        progress = _marathon_progress(
            total_words,
            target_words,
            chapter_numbers,
            start_chapter,
            minimum_chapter,
        )
        update_job(
            job_id,
            progress=progress,
            message=(
                f"第 {next_chapter} 章已完成；"
                f"累计 {total_words:,}/{target_words:,} 字"
            ),
            checkpoint={
                "completed_chapter": next_chapter,
                "total_words": total_words,
                "completed_chapters": len(chapter_numbers),
            },
            error="",
            heartbeat=True,
        )

        if audit_every and next_chapter % audit_every == 0:
            ensure_job_active(job_id)
            update_job(
                job_id,
                message=f"第 {next_chapter} 章完成，正在做阶段连续性审计",
                heartbeat=True,
            )
            try:
                with session_scope() as session:
                    audit = await continuity_audit(session, project_id)
                audit_actions = _usable_audit_actions(audit.get("next_actions", []))
                update_job(
                    job_id,
                    checkpoint={
                        "audit_chapter": next_chapter,
                        "audit_score": audit.get("score"),
                        "audit_status": audit.get("status"),
                        "audit_actions": audit_actions,
                        "audit_warning": "",
                    },
                    heartbeat=True,
                )
            except Exception as exc:
                update_job(
                    job_id,
                    checkpoint={
                        "audit_chapter": next_chapter,
                        "audit_warning": str(exc)[:500],
                    },
                    heartbeat=True,
                )

    with session_scope() as session:
        project = session.get(WritingProject, project_id)
        if project:
            project.status = "completed"
            project.updated_at = now_utc()
            session.add(project)
        total_words, chapter_numbers, _ = _marathon_snapshot(
            session,
            project_id,
            start_chapter,
            max_chapter,
        )
        export_path = export_project_markdown(
            session,
            project_id,
            get_settings().data_dir / "exports",
        )
    result = _marathon_result(
        project_id,
        target_words,
        minimum_chapter,
        max_chapter,
        total_words,
        chapter_numbers,
        reached=True,
        stop_reason="target_reached",
    )
    result["export_path"] = str(export_path.resolve())
    return result


def _marathon_snapshot(
    session: Session,
    project_id: int,
    start_chapter: int,
    max_chapter: int,
) -> Tuple[int, set[int], int]:
    latest_ids = (
        select(func.max(Draft.id))
        .where(Draft.project_id == project_id)
        .group_by(Draft.chapter_no)
    )
    rows = session.exec(
        select(Draft.chapter_no, Draft.word_count).where(Draft.id.in_(latest_ids))
    ).all()
    chapter_numbers = {int(chapter_no) for chapter_no, _ in rows}
    total_words = sum(max(0, int(word_count or 0)) for _, word_count in rows)
    next_chapter = max_chapter + 1
    for chapter_no in range(start_chapter, max_chapter + 1):
        if chapter_no not in chapter_numbers:
            next_chapter = chapter_no
            break
    return total_words, chapter_numbers, next_chapter


def _marathon_progress(
    total_words: int,
    target_words: int,
    chapter_numbers: set[int],
    start_chapter: int,
    minimum_chapter: int,
) -> int:
    word_ratio = total_words / max(1, target_words)
    required_count = max(1, minimum_chapter - start_chapter + 1)
    completed_required = sum(
        chapter_no in chapter_numbers
        for chapter_no in range(start_chapter, minimum_chapter + 1)
    )
    chapter_ratio = completed_required / required_count
    return max(1, min(99, int(min(word_ratio, chapter_ratio) * 100)))


def _marathon_direction(
    base_direction: str,
    chapter_no: int,
    total_words: int,
    target_words: int,
    minimum_chapter: int,
    audit_actions: List[str],
    project_guidance: str = "",
) -> str:
    parts = [
        base_direction,
        (
            f"当前只写第 {chapter_no} 章。全书当前约 {total_words} 字，"
            f"目标至少 {target_words} 字并完整写到第 {minimum_chapter} 章。"
        ),
        (
            "严格承接上一章与当前分卷，不跳章、不提前终局；每章必须推进目标、"
            "制造选择与代价并留下下一章钩子。代价、奖励、冲突密度和语言风格必须"
            "来自项目圣经、全书大纲、已有正文或用户指令。"
        ),
        (
            "不得擅自注入其他项目的人名、设定、平台模板或题材套路；人物必须保持"
            "独立动机，反派和配角的行动要符合已建立的信息与利益。"
        ),
        project_guidance,
    ]
    if audit_actions:
        parts.append("最近阶段审计建议：" + "；".join(audit_actions[:6]))
    return "\n".join(part for part in parts if part).strip()


def _marathon_project_guidance(project: WritingProject) -> str:
    fields = [
        f"题材：{project.genre}" if project.genre else "",
        f"目标读者：{project.audience}" if project.audience else "",
        f"主角：{project.protagonist}" if project.protagonist else "",
        f"项目要求：{project.requirements[:900]}" if project.requirements else "",
        f"项目禁忌：{project.taboo[:500]}" if project.taboo else "",
    ]
    profile = "\n".join(item for item in fields if item)
    return f"本项目专属约束：\n{profile}" if profile else ""


def _usable_audit_actions(items: Any) -> List[str]:
    if not isinstance(items, list):
        return []
    blocked = ("失忆", "记忆缺口", "删除记忆")
    result = []
    for item in items:
        text = " ".join(str(item or "").split())[:260]
        if text and not any(term in text for term in blocked):
            result.append(text)
    return result[:8]


def _marathon_result(
    project_id: int,
    target_words: int,
    minimum_chapter: int,
    max_chapter: int,
    total_words: int,
    chapter_numbers: set[int],
    *,
    reached: bool,
    stop_reason: str,
) -> Dict[str, Any]:
    return {
        "project_id": project_id,
        "target_words": target_words,
        "minimum_chapter": minimum_chapter,
        "max_chapter": max_chapter,
        "total_words": total_words,
        "chapter_count": len(chapter_numbers),
        "last_chapter": max(chapter_numbers) if chapter_numbers else 0,
        "target_reached": reached,
        "stop_reason": stop_reason,
    }


async def _run_auto_write(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    def progress(value: int, message: str) -> None:
        ensure_job_active(job_id)
        update_job(
            job_id,
            progress=value,
            message=message,
            checkpoint={"stage_message": message, "progress": value},
            heartbeat=True,
        )

    with session_scope() as session:
        return await auto_write_pipeline(
            session,
            project_id=payload.get("project_id"),
            material=str(payload.get("material") or ""),
            title_hint=str(payload.get("title_hint") or ""),
            trend_snapshot_id=payload.get("trend_snapshot_id"),
            style_reference_book_id=payload.get("style_reference_book_id"),
            preset_id=str(payload.get("preset_id") or ""),
            target_words=int(payload.get("target_words") or 300000),
            target_chapters=int(payload.get("target_chapters") or 0),
            start_chapter=int(payload.get("start_chapter") or 1),
            count=int(payload.get("count") or 1),
            user_direction=str(payload.get("user_direction") or ""),
            progress_cb=progress,
        )


def _draft_payload(draft: Any) -> Dict[str, Any]:
    return {
        "id": draft.id,
        "project_id": draft.project_id,
        "chapter_no": draft.chapter_no,
        "title": draft.title,
        "content": draft.content,
        "summary": draft.summary,
        "word_count": draft.word_count,
        "version": draft.version,
    }
