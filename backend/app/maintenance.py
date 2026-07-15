import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlmodel import select

from .backups import create_database_backup
from .config import get_settings
from .database import session_scope
from .models import TrendSnapshot
from .trends import TREND_SOURCES, fetch_multi_rank_metadata, save_snapshot


_TASKS: List[asyncio.Task] = []
_STOP_EVENT: asyncio.Event | None = None
_TREND_STATUS: Dict[str, Any] = {
    "state": "idle",
    "last_checked_at": None,
    "last_started_at": None,
    "last_completed_at": None,
    "last_success_count": 0,
    "last_skip_reason": "",
    "last_error": "",
}


async def start_maintenance_workers() -> None:
    global _STOP_EVENT
    if _TASKS:
        return
    _STOP_EVENT = asyncio.Event()
    settings = get_settings()
    if int(settings.trend_poll_interval_minutes) > 0:
        _TASKS.append(asyncio.create_task(_trend_refresh_loop(), name="trend-refresh"))
    if int(settings.backup_interval_hours) > 0:
        _TASKS.append(asyncio.create_task(_backup_loop(), name="database-backup"))


async def stop_maintenance_workers() -> None:
    if not _TASKS:
        return
    if _STOP_EVENT:
        _STOP_EVENT.set()
    for task in _TASKS:
        task.cancel()
    await asyncio.gather(*_TASKS, return_exceptions=True)
    _TASKS.clear()


def maintenance_status() -> Dict[str, Any]:
    settings = get_settings()
    errors = []
    for task in _TASKS:
        if not task.done() or task.cancelled():
            continue
        try:
            error = task.exception()
        except (asyncio.CancelledError, RuntimeError):
            error = None
        if error:
            errors.append({"worker": task.get_name(), "error": str(error)[:500]})
    return {
        "trend": dict(_TREND_STATUS),
        "trend_interval_minutes": int(settings.trend_poll_interval_minutes),
        "trend_sources": _configured_sources(),
        "backup_interval_hours": int(settings.backup_interval_hours),
        "workers_running": sum(not task.done() for task in _TASKS),
        "worker_errors": errors,
    }


async def run_trend_refresh(*, force: bool = False) -> Dict[str, Any]:
    settings = get_settings()
    if not force and not _trend_refresh_due():
        _TREND_STATUS.update(
            {
                "state": "idle",
                "last_checked_at": datetime.now(timezone.utc).isoformat(),
                "last_skip_reason": "fresh",
            }
        )
        return {"ok": True, "skipped": True, "message": "趋势数据仍在时效窗口内。"}

    _TREND_STATUS.update(
        {
            "state": "running",
            "last_started_at": datetime.now(timezone.utc).isoformat(),
            "last_checked_at": datetime.now(timezone.utc).isoformat(),
            "last_skip_reason": "",
            "last_error": "",
        }
    )
    try:
        result = await fetch_multi_rank_metadata(
            sources=_configured_sources(),
            per_source_limit=30,
            include_seed_fallback=False,
            dynamic=True,
        )
        success_count = 0
        with session_scope() as session:
            for status in result.get("status", []):
                source = str(status.get("source") or "")
                source_items = [item for item in result.get("items", []) if getattr(item, "source", "") == source]
                if status.get("ok") and source_items:
                    save_snapshot(
                        session,
                        source,
                        source_items,
                        data_kind="live",
                        provenance=status.get("provenance", {"source": source, "scheduler": True}),
                    )
                    success_count += 1
                elif source and not _has_successful_source_snapshot(session, source):
                    save_snapshot(
                        session,
                        source,
                        [],
                        note=f"定时抓取失败：{status.get('message', 'unknown error')}",
                        data_kind="failed",
                        status="failed",
                        provenance={"source": source, "scheduler": True, "error": status.get("message", "")},
                    )
        _TREND_STATUS.update(
            {
                "state": "idle",
                "last_completed_at": datetime.now(timezone.utc).isoformat(),
                "last_success_count": success_count,
            }
        )
        return {
            "ok": success_count > 0,
            "skipped": False,
            "success_count": success_count,
            "status": result.get("status", []),
        }
    except Exception as exc:
        _TREND_STATUS.update(
            {
                "state": "failed",
                "last_completed_at": datetime.now(timezone.utc).isoformat(),
                "last_error": str(exc)[:1000],
            }
        )
        return {"ok": False, "skipped": False, "error": str(exc)}


async def _trend_refresh_loop() -> None:
    await _wait_or_stop(20)
    while not (_STOP_EVENT and _STOP_EVENT.is_set()):
        await run_trend_refresh(force=False)
        await _wait_or_stop(max(60, int(get_settings().trend_poll_interval_minutes) * 60))


async def _backup_loop() -> None:
    interval_seconds = max(3600, int(get_settings().backup_interval_hours) * 3600)
    while not (_STOP_EVENT and _STOP_EVENT.is_set()):
        await _wait_or_stop(interval_seconds)
        if _STOP_EVENT and _STOP_EVENT.is_set():
            return
        await asyncio.to_thread(
            create_database_backup,
            "scheduled",
            minimum_interval_minutes=max(30, int(get_settings().backup_interval_hours) * 45),
        )


async def _wait_or_stop(seconds: int) -> None:
    if not _STOP_EVENT:
        await asyncio.sleep(seconds)
        return
    try:
        await asyncio.wait_for(_STOP_EVENT.wait(), timeout=max(0.1, seconds))
    except asyncio.TimeoutError:
        pass


def _configured_sources() -> List[str]:
    raw = str(get_settings().trend_poll_sources or "")
    selected = [item.strip() for item in raw.split(",") if item.strip() in TREND_SOURCES]
    return list(dict.fromkeys(selected)) or ["qidian_newsign", "fanqie", "zongheng"]


def _trend_refresh_due() -> bool:
    freshness = timedelta(minutes=max(15, int(get_settings().trend_freshness_minutes)))
    with session_scope() as session:
        latest = session.exec(
            select(TrendSnapshot)
            .where(TrendSnapshot.status == "ok", TrendSnapshot.data_kind == "live")
            .order_by(TrendSnapshot.captured_at.desc())
        ).first()
        captured = latest.captured_at if latest else None
    if not captured:
        return True
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - captured >= freshness


def _has_successful_source_snapshot(session, source: str) -> bool:
    return bool(
        session.exec(
            select(TrendSnapshot).where(
                TrendSnapshot.source == source,
                TrendSnapshot.status == "ok",
                TrendSnapshot.data_kind == "live",
            )
        ).first()
    )
