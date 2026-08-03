import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.engine import make_url

from .config import get_settings


_BACKUP_LOCK = threading.Lock()


def sqlite_database_path() -> Optional[Path]:
    settings = get_settings()
    try:
        url = make_url(settings.database_url)
    except Exception:
        return None
    if not url.drivername.startswith("sqlite") or not url.database or url.database == ":memory:":
        return None
    path = Path(url.database)
    return path.resolve() if path.is_absolute() else (Path.cwd() / path).resolve()


def create_database_backup(
    reason: str = "manual",
    *,
    force: bool = False,
    minimum_interval_minutes: int = 0,
) -> Dict[str, Any]:
    source = sqlite_database_path()
    if source is None:
        return {"ok": False, "created": False, "message": "当前数据库不是可备份的 SQLite 文件。"}
    if not source.exists():
        return {"ok": False, "created": False, "message": "数据库文件尚不存在。", "source": str(source)}

    settings = get_settings()
    backup_dir = settings.data_dir.resolve() / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    with _BACKUP_LOCK:
        latest = _latest_backup(backup_dir)
        if latest and not force and minimum_interval_minutes > 0:
            age_seconds = datetime.now(timezone.utc).timestamp() - latest.stat().st_mtime
            if age_seconds < minimum_interval_minutes * 60:
                return _backup_payload(latest, created=False, reason=reason, message="已有足够新的备份。")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        label = re.sub(r"[^0-9A-Za-z_-]+", "-", reason).strip("-")[:32] or "backup"
        target = backup_dir / f"writefast-{stamp}-{label}.sqlite3"
        source_connection = sqlite3.connect(str(source), timeout=60)
        destination_connection = sqlite3.connect(str(target), timeout=60)
        try:
            source_connection.backup(destination_connection, pages=2048, sleep=0.02)
            check = destination_connection.execute("PRAGMA quick_check").fetchone()
            if not check or str(check[0]).lower() != "ok":
                raise RuntimeError(f"备份完整性检查失败：{check[0] if check else 'unknown'}")
        except Exception:
            destination_connection.close()
            source_connection.close()
            target.unlink(missing_ok=True)
            raise
        finally:
            try:
                destination_connection.close()
            except Exception:
                pass
            try:
                source_connection.close()
            except Exception:
                pass

        _prune_backups(backup_dir, max(2, int(settings.backup_retention_count)))
        return _backup_payload(target, created=True, reason=reason, message="数据库备份完成。")


def list_database_backups(limit: int = 30) -> List[Dict[str, Any]]:
    backup_dir = get_settings().data_dir.resolve() / "backups"
    if not backup_dir.exists():
        return []
    paths = sorted(backup_dir.glob("writefast-*.sqlite3"), key=lambda path: path.stat().st_mtime, reverse=True)
    return [_backup_payload(path, created=False, reason="", message="") for path in paths[: max(1, limit)]]


def _latest_backup(backup_dir: Path) -> Optional[Path]:
    paths = list(backup_dir.glob("writefast-*.sqlite3"))
    return max(paths, key=lambda path: path.stat().st_mtime) if paths else None


def _prune_backups(backup_dir: Path, retention: int) -> None:
    paths = sorted(backup_dir.glob("writefast-*.sqlite3"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in paths[retention:]:
        path.unlink(missing_ok=True)


def _backup_payload(path: Path, *, created: bool, reason: str, message: str) -> Dict[str, Any]:
    stat = path.stat()
    return {
        "ok": True,
        "created": created,
        "path": str(path.resolve()),
        "filename": path.name,
        "size_bytes": stat.st_size,
        "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "reason": reason,
        "message": message,
    }
