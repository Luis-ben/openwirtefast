from sqlmodel import Session, SQLModel, create_engine

from backend.app.graph import book_graph, project_graph
from backend.app.models import Character, Clue, Fact, PlotArc, Relation, SceneCard, SourceBook, WritingProject


def test_book_graph_builds_character_fact_clue_edges():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        book = SourceBook(title="图谱书", filename="graph.txt", file_path="graph.txt")
        session.add(book)
        session.commit()
        session.refresh(book)
        session.add(Character(book_id=book.id, name="林澈", role="主角"))
        session.add(Character(book_id=book.id, name="许晚", role="盟友"))
        session.add(Relation(book_id=book.id, source_name="林澈", target_name="许晚", relation_type="信任"))
        session.add(Fact(book_id=book.id, chapter_no=1, fact_type="道具", content="林澈持有铜钱"))
        session.add(Clue(book_id=book.id, introduced_chapter=1, content="许晚留下暗号", payoff_hint="后续回收"))
        session.commit()

        graph = book_graph(session, book.id)

    assert graph["summary"]["characters"] == 2
    assert graph["summary"]["relations"] == 1
    assert graph["summary"]["facts"] == 1
    assert graph["summary"]["clues"] == 1
    assert any(edge["label"] == "信任" for edge in graph["edges"])
    assert any(edge["kind"] == "fact" for edge in graph["edges"])
    assert any(edge["kind"] == "clue" for edge in graph["edges"])


def test_project_graph_links_arcs_scenes_and_pov():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="项目图谱")
        session.add(project)
        session.commit()
        session.refresh(project)
        session.add(Character(project_id=project.id, name="林澈", role="主角"))
        session.add(
            PlotArc(
                project_id=project.id,
                title="第一大故事",
                chapter_start=1,
                chapter_end=5,
                goal="找到铜钱真相",
            )
        )
        session.add(
            SceneCard(
                project_id=project.id,
                chapter_no=3,
                scene_index=1,
                title="旧街入口",
                pov="林澈",
                hook="门后有光",
            )
        )
        session.commit()

        graph = project_graph(session, project.id)

    assert graph["summary"]["characters"] == 1
    assert graph["summary"]["arcs"] == 1
    assert graph["summary"]["scenes"] == 1
    assert any(edge["kind"] == "scene" and edge["label"] == "视角" for edge in graph["edges"])
    assert any(edge["kind"] == "arc_scene" and edge["label"] == "包含" for edge in graph["edges"])
