from sqlmodel import Session, SQLModel, create_engine

from backend.app.models import ChapterPlan, Clue, Draft, Fact, PlotArc, SceneCard, WritingProject
from backend.app.progress import project_board


def test_project_board_tracks_arcs_small_stories_and_next_actions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="阶段测试", target_words=20000, status="outlined")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(
            PlotArc(
                project_id=project.id,
                arc_type="major",
                title="旧街大故事",
                chapter_start=1,
                chapter_end=10,
                goal="找到旧街秘密",
                conflict="巡夜司追查",
                payoff="第一次真相揭露",
            )
        )
        session.add(
            PlotArc(
                project_id=project.id,
                arc_type="minor",
                title="铜钱小故事",
                chapter_start=1,
                chapter_end=4,
                goal="确认铜钱来历",
            )
        )
        session.add(ChapterPlan(project_id=project.id, chapter_no=1, title="雨夜"))
        session.add(ChapterPlan(project_id=project.id, chapter_no=2, title="暗号"))
        session.add(Draft(project_id=project.id, chapter_no=1, title="雨夜", content="正文", summary="摘要", word_count=1800))
        session.add(Draft(project_id=project.id, chapter_no=3, title="地宫", content="正文", summary="摘要", word_count=2200))
        session.add(SceneCard(project_id=project.id, chapter_no=2, scene_index=1, title="旧街入口", hook="门后有光"))
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="道具", content="铜钱会发光"))
        session.add(Clue(project_id=project.id, introduced_chapter=1, content="许晚留下暗号", payoff_hint="地宫入口"))
        session.commit()

        board = project_board(session, project.id)

    assert board["metrics"]["draft_count"] == 2
    assert board["metrics"]["next_chapter"] == 2
    assert board["metrics"]["total_words"] == 4000
    assert board["active_arc"]["title"] == "旧街大故事"
    assert board["active_small_story"]["title"] == "铜钱小故事"
    assert board["active_small_story"]["status"] == "active"
    assert any("正文章节存在缺口" in risk for risk in board["risks"])
    assert any("第 2 章" in action for action in board["next_actions"])


def test_project_board_creates_synthetic_small_stories_when_only_major_arc_exists():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="合成小故事", target_words=50000)
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(PlotArc(project_id=project.id, arc_type="major", title="第一卷", chapter_start=1, chapter_end=12))
        session.commit()

        board = project_board(session, project.id)

    assert board["small_stories"]
    assert board["small_stories"][0]["chapter_start"] == 1
    assert board["small_stories"][0]["chapter_end"] == 5
    assert board["active_small_story"]["title"].startswith("第一卷")
