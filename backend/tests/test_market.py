from sqlmodel import Session, SQLModel, create_engine

from backend.app.market import project_market_reference
from backend.app.models import WritingProject
from backend.app.trends import save_snapshot, seeded_trend_items


def test_project_market_reference_scores_and_advises():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        snapshot = save_snapshot(session, "seed", seeded_trend_items())
        project = WritingProject(
            title="重生旧街",
            genre="都市异能",
            audience="男频爽文",
            protagonist="林澈",
            requirements="重生、异能、旧街、阶段奖励",
            bible="主角重生后觉醒异能。",
            outline="开篇三章完成身份钩子和第一次小兑现。",
        )
        session.add(project)
        session.commit()
        session.refresh(project)

        reference = project_market_reference(session, project.id, snapshot.id)

    assert reference["snapshot"]["id"] == snapshot.id
    assert reference["trend_fit_score"] > 20
    assert "重生" in reference["matched_signals"]
    assert reference["writing_advice"]
    assert "keywords" in reference["market_signals"]


def test_project_market_reference_without_snapshot():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="无趋势")
        session.add(project)
        session.commit()
        session.refresh(project)

        reference = project_market_reference(session, project.id)

    assert reference["snapshot"] is None
    assert reference["trend_fit_score"] == 0
    assert reference["writing_advice"]
