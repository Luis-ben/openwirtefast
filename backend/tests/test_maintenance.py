from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlmodel import Session, SQLModel, create_engine

from backend.app import maintenance
from backend.app.models import TrendSnapshot


def test_trend_freshness_check_survives_session_close(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def local_scope():
        with Session(engine) as session:
            yield session
            session.commit()

    monkeypatch.setattr(maintenance, "session_scope", local_scope)
    monkeypatch.setattr(
        maintenance,
        "get_settings",
        lambda: SimpleNamespace(trend_freshness_minutes=300),
    )
    with Session(engine) as session:
        session.add(
            TrendSnapshot(
                source="test",
                data_kind="live",
                status="ok",
                item_count=1,
                captured_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
        )
        session.commit()

    assert maintenance._trend_refresh_due()

    with Session(engine) as session:
        session.add(
            TrendSnapshot(
                source="test-fresh",
                data_kind="live",
                status="ok",
                item_count=1,
                captured_at=datetime.now(timezone.utc),
            )
        )
        session.commit()

    assert not maintenance._trend_refresh_due()
