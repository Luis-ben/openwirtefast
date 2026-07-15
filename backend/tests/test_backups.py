import sqlite3
from types import SimpleNamespace

from backend.app.backups import create_database_backup, list_database_backups


def test_sqlite_online_backup_is_valid_and_retained(monkeypatch, tmp_path):
    database = tmp_path / "booker.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO sample(value) VALUES ('第一版')")
        connection.commit()

    settings = SimpleNamespace(
        database_url=f"sqlite:///{database.as_posix()}",
        data_dir=tmp_path,
        backup_retention_count=2,
    )
    monkeypatch.setattr("backend.app.backups.get_settings", lambda: settings)

    first = create_database_backup("test-one", force=True)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO sample(value) VALUES ('第二版')")
        connection.commit()
    create_database_backup("test-two", force=True)
    third = create_database_backup("test-three", force=True)
    backups = list_database_backups()

    assert first["ok"] and first["created"]
    assert third["ok"] and third["created"]
    assert len(backups) == 2
    with sqlite3.connect(third["path"]) as connection:
        values = [row[0] for row in connection.execute("SELECT value FROM sample ORDER BY id")]
        assert values == ["第一版", "第二版"]
