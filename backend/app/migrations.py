import hashlib
import json
import re
from pathlib import Path
from typing import Dict

from sqlalchemy import Engine, inspect, text


SCHEMA_VERSION = 5


_COLUMN_MIGRATIONS: Dict[str, Dict[str, str]] = {
    "sourcebook": {
        "content_sha256": "TEXT NOT NULL DEFAULT ''",
        "duplicate_of_id": "INTEGER",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
        "analysis_version": "TEXT NOT NULL DEFAULT ''",
        "analysis_mode": "TEXT NOT NULL DEFAULT ''",
        "llm_mode": "TEXT NOT NULL DEFAULT ''",
        "active_analysis_run_id": "TEXT",
        "analyzed_at": "DATETIME",
    },
    "styleprofile": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "chapteranalysis": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "storyunitanalysis": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "volumeanalysis": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "bookanalysisreport": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "characterledger": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "clueledger": {"run_id": "TEXT NOT NULL DEFAULT ''"},
    "chunk": {
        "analysis_run_id": "TEXT NOT NULL DEFAULT ''",
        "content_sha256": "TEXT NOT NULL DEFAULT ''",
        "embedding_backend": "TEXT NOT NULL DEFAULT ''",
    },
    "character": {
        "analysis_run_id": "TEXT NOT NULL DEFAULT ''",
        "canonical_name": "TEXT NOT NULL DEFAULT ''",
        "aliases_json": "TEXT NOT NULL DEFAULT '[]'",
        "confidence": "REAL NOT NULL DEFAULT 0",
        "evidence_json": "TEXT NOT NULL DEFAULT '[]'",
    },
    "relation": {
        "analysis_run_id": "TEXT NOT NULL DEFAULT ''",
        "confidence": "REAL NOT NULL DEFAULT 0",
        "chapter_start": "INTEGER",
        "chapter_end": "INTEGER",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "fact": {
        "analysis_run_id": "TEXT NOT NULL DEFAULT ''",
        "confidence": "REAL NOT NULL DEFAULT 0",
        "valid_from_chapter": "INTEGER",
        "valid_to_chapter": "INTEGER",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "clue": {
        "analysis_run_id": "TEXT NOT NULL DEFAULT ''",
        "confidence": "REAL NOT NULL DEFAULT 0",
        "evidence_json": "TEXT NOT NULL DEFAULT '[]'",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "trendsnapshot": {
        "platform": "TEXT NOT NULL DEFAULT ''",
        "channel": "TEXT NOT NULL DEFAULT ''",
        "data_kind": "TEXT NOT NULL DEFAULT 'live'",
        "status": "TEXT NOT NULL DEFAULT 'ok'",
        "item_count": "INTEGER NOT NULL DEFAULT 0",
        "parser_version": "TEXT NOT NULL DEFAULT ''",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "writingproject": {
        "target_chapters": "INTEGER NOT NULL DEFAULT 0",
        "model_name": "TEXT NOT NULL DEFAULT ''",
        "planning_json": "TEXT NOT NULL DEFAULT '{}'",
        "plan_version": "INTEGER NOT NULL DEFAULT 0",
    },
    "plotarc": {
        "summary": "TEXT NOT NULL DEFAULT ''",
        "promise": "TEXT NOT NULL DEFAULT ''",
        "escalation": "TEXT NOT NULL DEFAULT ''",
        "emotional_turn": "TEXT NOT NULL DEFAULT ''",
        "parent_title": "TEXT NOT NULL DEFAULT ''",
        "raw_json": "TEXT NOT NULL DEFAULT '{}'",
        "plan_version": "INTEGER NOT NULL DEFAULT 1",
    },
    "scenecard": {
        "outcome": "TEXT NOT NULL DEFAULT ''",
        "entry_state_json": "TEXT NOT NULL DEFAULT '{}'",
        "exit_state_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "chapterplan": {
        "entry_state_json": "TEXT NOT NULL DEFAULT '{}'",
        "exit_state_json": "TEXT NOT NULL DEFAULT '{}'",
        "quality_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "draft": {"generation_json": "TEXT NOT NULL DEFAULT '{}'"},
    "job": {
        "payload_json": "TEXT NOT NULL DEFAULT '{}'",
        "checkpoint_json": "TEXT NOT NULL DEFAULT '{}'",
        "attempts": "INTEGER NOT NULL DEFAULT 0",
        "max_attempts": "INTEGER NOT NULL DEFAULT 2",
        "cancel_requested": "BOOLEAN NOT NULL DEFAULT 0",
        "resumable": "BOOLEAN NOT NULL DEFAULT 1",
        "worker_id": "TEXT NOT NULL DEFAULT ''",
        "heartbeat_at": "DATETIME",
        "next_run_at": "DATETIME",
    },
}


def run_compat_migrations(engine: Engine) -> None:
    """Apply small, idempotent SQLite migrations without touching user data."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migration "
                "(version INTEGER PRIMARY KEY, applied_at DATETIME DEFAULT CURRENT_TIMESTAMP)"
            )
        )

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    for table_name, columns in _COLUMN_MIGRATIONS.items():
        if table_name not in tables:
            continue
        existing = {column["name"] for column in inspector.get_columns(table_name)}
        with engine.begin() as connection:
            for column_name, ddl in columns.items():
                if column_name not in existing:
                    connection.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN "{column_name}" {ddl}'))

    with engine.begin() as connection:
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_sourcebook_content_sha256 ON sourcebook(content_sha256)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_sourcebook_duplicate_of_id ON sourcebook(duplicate_of_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_sourcebook_active_analysis_run_id ON sourcebook(active_analysis_run_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_analysisrun_book_id ON analysisrun(book_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_analysisrun_config_hash ON analysisrun(config_hash)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_analysisrun_status ON analysisrun(status)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_analysisrun_is_active ON analysisrun(is_active)"))
        for table_name in (
            "styleprofile",
            "chapteranalysis",
            "storyunitanalysis",
            "volumeanalysis",
            "bookanalysisreport",
            "characterledger",
            "clueledger",
        ):
            connection.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table_name}_run_id ON {table_name}(run_id)"))
        for table_name in ("character", "relation", "fact", "clue"):
            connection.execute(
                text(f"CREATE INDEX IF NOT EXISTS ix_{table_name}_analysis_run_id ON {table_name}(analysis_run_id)")
            )
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_chunk_analysis_run_id ON chunk(analysis_run_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_trendsnapshot_platform ON trendsnapshot(platform)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_trendsnapshot_data_kind ON trendsnapshot(data_kind)"))
        connection.execute(
            text("INSERT OR IGNORE INTO schema_migration(version) VALUES (:version)"),
            {"version": SCHEMA_VERSION},
        )
        connection.execute(
            text(
                "UPDATE sourcebook SET analysis_version = 'legacy', llm_mode = 'legacy_unknown' "
                "WHERE status = 'analyzed' AND analysis_version = '' AND llm_mode = ''"
            )
        )

    backfill_analysis_runs(engine)
    backfill_book_hashes(engine)
    backfill_trend_metadata(engine)
    backfill_writing_plans(engine)
    backfill_writing_statuses(engine)
    ensure_chunk_fts(engine)


def backfill_book_hashes(engine: Engine) -> None:
    with engine.begin() as connection:
        rows = connection.execute(
            text("SELECT id, file_path, filename, content_sha256 FROM sourcebook ORDER BY id")
        ).mappings().all()

        for row in rows:
            if row["content_sha256"]:
                continue
            path = Path(str(row["file_path"] or ""))
            digest = _sha256_file(path) if path.is_file() else ""
            if digest:
                provenance = json.dumps(
                    {"origin": "existing_upload", "filename": row["filename"], "hash_backfilled": True},
                    ensure_ascii=False,
                )
                connection.execute(
                    text(
                        "UPDATE sourcebook SET content_sha256 = :digest, "
                        "provenance_json = CASE WHEN provenance_json IN ('', '{}') THEN :provenance ELSE provenance_json END "
                        "WHERE id = :book_id"
                    ),
                    {"digest": digest, "provenance": provenance, "book_id": row["id"]},
                )

        hashed = connection.execute(
            text(
                "SELECT id, content_sha256, status, analysis_mode, llm_mode, word_count, analyzed_at "
                "FROM sourcebook "
                "WHERE content_sha256 <> '' ORDER BY content_sha256, id"
            )
        ).mappings().all()
        grouped: Dict[str, list] = {}
        for row in hashed:
            grouped.setdefault(str(row["content_sha256"]), []).append(row)
        for members in grouped.values():
            canonical = max(members, key=lambda row: _canonical_book_score(connection, row))
            canonical_id = int(canonical["id"])
            for row in members:
                duplicate_of_id = None if int(row["id"]) == canonical_id else canonical_id
                connection.execute(
                    text("UPDATE sourcebook SET duplicate_of_id = :duplicate_of_id WHERE id = :book_id"),
                    {"duplicate_of_id": duplicate_of_id, "book_id": row["id"]},
                )


def backfill_analysis_runs(engine: Engine) -> None:
    """Wrap legacy successful analyses in immutable run records."""
    inspector = inspect(engine)
    if "analysisrun" not in inspector.get_table_names():
        return
    with engine.begin() as connection:
        books = connection.execute(
            text(
                "SELECT id, summary, style_profile_json, analysis_mode, llm_mode, "
                "analysis_version, analyzed_at, created_at, active_analysis_run_id "
                "FROM sourcebook WHERE status = 'analyzed'"
            )
        ).mappings().all()
        for book in books:
            run_id = str(book["active_analysis_run_id"] or f"legacy-book-{book['id']}")
            llm_mode = str(book["llm_mode"] or "legacy_unknown")
            if llm_mode.startswith("api"):
                result_source = "partial" if "partial" in llm_mode else "api"
            elif llm_mode == "demo":
                result_source = "demo"
            else:
                result_source = "local_fallback"
            result_json = json.dumps(
                {
                    "book_id": book["id"],
                    "summary": book["summary"] or "",
                    "style_profile": _json_value(book["style_profile_json"], {}),
                    "legacy": True,
                },
                ensure_ascii=False,
            )
            connection.execute(
                text(
                    "INSERT OR IGNORE INTO analysisrun "
                    "(id, book_id, config_hash, mode, depth, model, provider_mode, status, stage, progress, "
                    "result_source, is_active, checkpoint_json, quality_json, result_json, error, "
                    "started_at, completed_at, created_at, updated_at) "
                    "VALUES (:id, :book_id, :config_hash, :mode, 'standard', '', :provider_mode, "
                    "'completed', 'completed', 100, :result_source, 1, '{}', '{}', :result_json, '', "
                    "COALESCE(:analyzed_at, :created_at), :analyzed_at, :created_at, "
                    "COALESCE(:analyzed_at, :created_at))"
                ),
                {
                    "id": run_id,
                    "book_id": book["id"],
                    "config_hash": f"legacy:{book['analysis_version'] or 'unknown'}",
                    "mode": book["analysis_mode"] or "legacy",
                    "provider_mode": llm_mode,
                    "result_source": result_source,
                    "result_json": result_json,
                    "analyzed_at": book["analyzed_at"],
                    "created_at": book["created_at"],
                },
            )
            connection.execute(
                text("UPDATE sourcebook SET active_analysis_run_id = :run_id WHERE id = :book_id"),
                {"run_id": run_id, "book_id": book["id"]},
            )
            for table_name in (
                "styleprofile",
                "chapteranalysis",
                "storyunitanalysis",
                "volumeanalysis",
                "bookanalysisreport",
                "characterledger",
                "clueledger",
            ):
                connection.execute(
                    text(f"UPDATE {table_name} SET run_id = :run_id WHERE book_id = :book_id AND run_id = ''"),
                    {"run_id": run_id, "book_id": book["id"]},
                )
            for table_name in ("character", "relation", "fact", "clue"):
                connection.execute(
                    text(
                        f"UPDATE {table_name} SET analysis_run_id = :run_id "
                        "WHERE book_id = :book_id AND analysis_run_id = ''"
                    ),
                    {"run_id": run_id, "book_id": book["id"]},
                )
            connection.execute(
                text(
                    "UPDATE chunk SET analysis_run_id = :run_id "
                    "WHERE book_id = :book_id AND analysis_run_id = ''"
                ),
                {"run_id": run_id, "book_id": book["id"]},
            )


def _canonical_book_score(connection, row) -> tuple:
    book_id = int(row["id"])
    run = connection.execute(
        text(
            "SELECT result_source, status, progress FROM analysisrun "
            "WHERE book_id = :book_id ORDER BY is_active DESC, completed_at DESC LIMIT 1"
        ),
        {"book_id": book_id},
    ).mappings().first()
    chapter_count = int(
        connection.execute(
            text("SELECT COUNT(*) FROM chapteranalysis WHERE book_id = :book_id"),
            {"book_id": book_id},
        ).scalar_one()
    )
    report_count = int(
        connection.execute(
            text("SELECT COUNT(*) FROM bookanalysisreport WHERE book_id = :book_id"),
            {"book_id": book_id},
        ).scalar_one()
    )
    source_score = {"api": 5, "partial": 3, "local_fallback": 2, "demo": 1}.get(
        str((run or {}).get("result_source") or ""),
        0,
    )
    return (
        int(bool(run and run.get("status") == "completed")),
        source_score,
        int(str(row["analysis_mode"] or "") == "deep_layered"),
        report_count,
        chapter_count,
        int(row["status"] == "analyzed"),
        int(row["word_count"] or 0),
        str(row["analyzed_at"] or ""),
        -book_id,
    )


def _json_value(value, default):
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def backfill_trend_metadata(engine: Engine) -> None:
    with engine.begin() as connection:
        rows = connection.execute(
            text(
                "SELECT id, source, raw_json, analysis_json, platform, channel, data_kind, item_count "
                "FROM trendsnapshot"
            )
        ).mappings().all()
        for row in rows:
            try:
                items = json.loads(row["raw_json"] or "[]")
            except (TypeError, json.JSONDecodeError):
                items = []
            first = items[0] if items and isinstance(items[0], dict) else {}
            source = str(row["source"] or "")
            kind = str(row["data_kind"] or "")
            if source == "seed_market_patterns" or source.endswith("_fallback"):
                kind = "sample"
            elif source in {"manual", "csv"}:
                kind = "imported"
            else:
                kind = kind or "live"
            connection.execute(
                text(
                    "UPDATE trendsnapshot SET platform = :platform, channel = :channel, "
                    "data_kind = :kind, item_count = :item_count WHERE id = :snapshot_id"
                ),
                {
                    "platform": row["platform"] or first.get("platform", ""),
                    "channel": row["channel"] or first.get("channel", ""),
                    "kind": kind,
                    "item_count": row["item_count"] or len(items),
                    "snapshot_id": row["id"],
                },
            )


def backfill_writing_plans(engine: Engine) -> None:
    """Recover chapter targets for projects created before target_chapters existed."""
    with engine.begin() as connection:
        jobs = connection.execute(
            text(
                "SELECT payload_json FROM job WHERE job_type = 'novel_marathon' "
                "ORDER BY created_at DESC"
            )
        ).scalars().all()
        job_targets: Dict[int, int] = {}
        for payload_json in jobs:
            payload = _json_value(payload_json, {})
            if not isinstance(payload, dict):
                continue
            project_id = int(payload.get("project_id") or 0)
            if not project_id or project_id in job_targets:
                continue
            target = int(payload.get("target_chapters") or payload.get("minimum_chapter") or 0)
            if target > 0:
                job_targets[project_id] = target

        projects = connection.execute(
            text(
                "SELECT id, target_words, target_chapters, planning_json "
                "FROM writingproject WHERE target_chapters = 0"
            )
        ).mappings().all()
        for project in projects:
            project_id = int(project["id"])
            target = job_targets.get(project_id) or max(1, round(int(project["target_words"] or 300000) / 2500))
            planning = _json_value(project["planning_json"], {})
            if not isinstance(planning, dict):
                planning = {}
            planning.setdefault("target_chapters", target)
            planning.setdefault("result_source", "legacy_backfill")
            connection.execute(
                text(
                    "UPDATE writingproject SET target_chapters = :target, planning_json = :planning "
                    "WHERE id = :project_id AND target_chapters = 0"
                ),
                {
                    "target": target,
                    "planning": json.dumps(planning, ensure_ascii=False),
                    "project_id": project_id,
                },
            )


def backfill_writing_statuses(engine: Engine) -> None:
    """Align legacy plan and scene states with existing drafts and quality reports."""
    status_sql = (
        "CASE WHEN COALESCE((SELECT qr.score FROM qualityreport qr "
        "WHERE qr.project_id = {table}.project_id AND qr.chapter_no = {table}.chapter_no "
        "ORDER BY qr.id DESC LIMIT 1), 100) >= 70 THEN 'written' ELSE 'needs_revision' END"
    )
    with engine.begin() as connection:
        for table_name in ("chapterplan", "scenecard"):
            connection.execute(
                text(
                    f"UPDATE {table_name} SET status = {status_sql.format(table=table_name)} "
                    f"WHERE status = 'planned' AND EXISTS (SELECT 1 FROM draft d "
                    f"WHERE d.project_id = {table_name}.project_id AND d.chapter_no = {table_name}.chapter_no)"
                )
            )


def ensure_chunk_fts(engine: Engine) -> None:
    """Create and incrementally backfill a compact Chinese bigram FTS index."""
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5("
                    "chunk_id UNINDEXED, book_id UNINDEXED, chapter_id UNINDEXED, content, grams, "
                    "tokenize='unicode61 remove_diacritics 2')"
                )
            )
            chunk_count = int(connection.execute(text("SELECT COUNT(*) FROM chunk")).scalar_one())
            fts_count = int(connection.execute(text("SELECT COUNT(*) FROM chunk_fts")).scalar_one())
            if chunk_count == fts_count:
                return
            connection.execute(text("DELETE FROM chunk_fts"))
            rows = connection.execute(
                text("SELECT id, book_id, chapter_id, content FROM chunk ORDER BY id")
            ).mappings().all()
            for row in rows:
                connection.execute(
                    text(
                        "INSERT INTO chunk_fts(chunk_id, book_id, chapter_id, content, grams) "
                        "VALUES (:chunk_id, :book_id, :chapter_id, :content, :grams)"
                    ),
                    {
                        "chunk_id": row["id"],
                        "book_id": row["book_id"],
                        "chapter_id": row["chapter_id"] or 0,
                        "content": row["content"],
                        "grams": chinese_search_terms(str(row["content"] or "")),
                    },
                )
    except Exception:
        # Some custom SQLite builds omit FTS5. Retrieval has a lexical fallback.
        return


def chinese_search_terms(value: str, limit: int = 1400) -> str:
    normalized = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value).lower()
    terms = list(re.findall(r"[a-z0-9]{2,}", normalized))
    seen = set(terms)
    for run in re.findall(r"[\u4e00-\u9fff]+", normalized):
        for size in (2, 3):
            for index in range(max(0, len(run) - size + 1)):
                term = run[index : index + size]
                if term not in seen:
                    seen.add(term)
                    terms.append(term)
                    if len(terms) >= limit:
                        return " ".join(terms)
    return " ".join(terms)


def _sha256_file(path: Path) -> str:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return ""
