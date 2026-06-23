from sqlmodel import Session, SQLModel, create_engine

import pytest

from backend.app.presets import get_preset, list_presets, preset_instruction
from backend.app.writer import generate_bible_and_outline, plan_project_from_material
from backend.app.models import WritingProject


def test_presets_expose_required_creation_fields():
    presets = list_presets()
    assert presets
    assert all(item["id"] and item["name"] and item["genre"] for item in presets)

    preset = get_preset(presets[0]["id"])
    instruction = preset_instruction(preset)

    assert preset is not None
    assert "大故事" in instruction
    assert "小故事" in instruction
    assert "禁忌" in instruction


@pytest.mark.asyncio
async def test_material_planning_accepts_preset_id(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = await plan_project_from_material(
            session,
            "林澈在旧街得到铜钱，许晚留下暗号，巡夜司追查，他必须查清地宫秘密并保护家人。",
            title_hint="旧街铜钱",
            preset_id="suspense_mystery",
        )

    assert project.id is not None
    assert project.bible
    assert project.status == "outlined"


@pytest.mark.asyncio
async def test_bible_generation_accepts_preset_id(monkeypatch):
    monkeypatch.setenv("ALLOW_FAKE_LLM", "true")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        project = WritingProject(title="模板圣经", genre="仙侠", requirements="升级")
        session.add(project)
        session.commit()
        session.refresh(project)

        updated = await generate_bible_and_outline(session, project.id, preset_id="xianxia_progression")

    assert updated.bible
    assert updated.outline
    assert updated.status == "outlined"
