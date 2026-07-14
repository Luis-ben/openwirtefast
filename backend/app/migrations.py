import hashlib
import json
import re
from pathlib import Path
from typing import Dict

from sqlalchemy import Engine, inspect, text


SCHEMA_VERSION = 3


_COLUMN_MIGRATIONS: Dict[str, Dict[str, str]] = {
    "sourcebook": {
        "content_sha256": "TEXT NOT NULL DEFAULT ''",
        "duplicate_of_id": "INTEGER",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
        "analysis_version": "TEXT NOT NULL DEFAULT ''",
        "analysis_mode": "TEXT NOT NULL DEFAULT ''",
        "llm_mode": "TEXT NOT NULL DEFAULT ''",
        "analyzed_at": "DATETIME",
    },
    "chunk": {
        "content_sha256": "TEXT NOT NULL DEFAULT ''",
        "embedding_backend": "TEXT NOT NULL DEFAULT ''",
    },
    "character": {
        "canonical_name": "TEXT NOT NULL DEFAULT ''",
        "aliases_json": "TEXT NOT NULL DEFAULT '[]'",
        "confidence": "REAL NOT NULL DEFAULT 0",
        "evidence_json": "TEXT NOT NULL DEFAULT '[]'",
    },
    "relation": {
        "confidence": "REAL NOT NULL DEFAULT 0",
        "chapter_start": "INTEGER",
        "chapter_end": "INTEGER",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "fact": {
        "confidence": "REAL NOT NULL DEFAULT 0",
        "valid_from_chapter": "INTEGER",
        "valid_to_chapter": "INTEGER",
        "provenance_json": "TEXT NOT NULL DEFAULT '{}'",
    },
    "clue": {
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

    backfill_book_hashes(engine)
    backfill_trend_metadata(engine)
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
                "SELECT id, content_sha256 FROM sourcebook "
                "WHERE content_sha256 <> '' ORDER BY content_sha256, id"
            )
        ).mappings().all()
        canonical_by_hash: Dict[str, int] = {}
        for row in hashed:
            digest = str(row["content_sha256"])
            canonical_id = canonical_by_hash.setdefault(digest, int(row["id"]))
            duplicate_of_id = None if canonical_id == row["id"] else canonical_id
            connection.execute(
                text("UPDATE sourcebook SET duplicate_of_id = :duplicate_of_id WHERE id = :book_id"),
                {"duplicate_of_id": duplicate_of_id, "book_id": row["id"]},
            )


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
