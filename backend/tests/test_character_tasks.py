import pytest
from sqlmodel import Session, SQLModel, create_engine

from backend.app.character_tasks import character_task_board
from backend.app.models import Character, ChapterPlan, Fact, PlotArc, Relation, WritingProject
from backend.app.writer import chapter_context_package


def test_character_task_board_assigns_narrative_roles():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="人物任务", protagonist="林澈", requirements="查清旧街秘密")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(PlotArc(project_id=project.id, title="旧街大故事", chapter_start=1, chapter_end=10))
        session.add(Character(project_id=project.id, name="林澈", role="主角", motivation="保护家人", state="持有铜钱"))
        session.add(Character(project_id=project.id, name="许晚", role="盟友", motivation="留下暗号", state="失踪"))
        session.add(Character(project_id=project.id, name="巡夜司", role="对手", state="封锁旧街"))
        session.add(Relation(project_id=project.id, source_name="林澈", target_name="许晚", relation_type="青梅盟友"))
        session.add(Relation(project_id=project.id, source_name="巡夜司", target_name="林澈", relation_type="追查对手"))
        session.add(Fact(project_id=project.id, chapter_no=1, fact_type="线索", content="许晚留下暗号指向地宫"))
        session.commit()

        board = character_task_board(session, project.id)

    tasks = {task["name"]: task for task in board["tasks"]}
    assert "推动主线目标" in tasks["林澈"]["narrative_task"]
    assert "提供支援" in tasks["许晚"]["narrative_task"] or "秘密" in tasks["许晚"]["narrative_task"]
    assert "制造外部压力" in tasks["巡夜司"]["narrative_task"]
    assert board["next_actions"]


def test_character_task_board_uses_name_from_protagonist_description_and_cutoff():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="人物截止章", protagonist="陆烬，22岁，青霄宗弃徒")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(Character(project_id=project.id, name="陆烬", role="主角", first_seen="1"))
        session.add(Character(project_id=project.id, name="演示人物", role="盟友", first_seen="8"))
        session.commit()

        board = character_task_board(session, project.id, before_chapter=8)

    assert board["protagonist"] == "陆烬"
    assert [item["name"] for item in board["tasks"]] == ["陆烬"]


@pytest.mark.asyncio
async def test_chapter_context_includes_character_tasks():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="上下文人物任务", protagonist="林澈", bible="圣经", outline="大纲")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(ChapterPlan(project_id=project.id, chapter_no=1, title="第一章", brief="旧街开局"))
        session.add(Character(project_id=project.id, name="林澈", role="主角", motivation="找出真相", state="准备行动"))
        session.commit()

        package = await chapter_context_package(session, project.id, 1)

    assert "character_tasks" in package
    assert package["character_tasks"]["tasks"][0]["name"] == "林澈"
