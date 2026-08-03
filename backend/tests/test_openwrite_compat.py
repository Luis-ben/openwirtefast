import pytest
from fastapi import HTTPException

from backend.app.config import Settings, WriterContextConfigError, update_llm_settings
from backend.app.main import get_chapter_context, import_openwrite_settings
from backend.app.openwrite_compat import extract_openwrite_settings
from backend.app.schemas import OpenWriteSettingsImport


def test_extract_openwrite_settings_maps_writing_contract_without_key_by_default():
    updates, report = extract_openwrite_settings(
        {
            "flutter.llm_base_url": "https://relay.example/v1",
            "flutter.api_key": "private-key",
            "flutter.model": "model-a",
            "flutter.temperature": "0.45",
            "flutter.context_limit": "8192",
            "flutter.reserved_output_tokens": 1024,
            "flutter.auto_clear_context": "false",
            "flutter.use_anthropic_format": True,
            "flutter.active_skill_ids": "[\"novel-writer\"]",
            "flutter.unknown": "ignored",
        }
    )

    assert updates == {
        "openai_base_url": "https://relay.example/v1",
        "chat_model": "model-a",
        "llm_temperature": 0.45,
        "model_context_limit": 8192,
        "reserved_output_tokens": 1024,
        "auto_clear_context": False,
        "use_anthropic_format": True,
    }
    assert "flutter.api_key" in report["sensitive_skipped"]
    assert "flutter.active_skill_ids" in report["deferred_keys"]
    assert "flutter.unknown" in report["ignored_keys"]


def test_extract_openwrite_settings_accepts_nested_preferences_and_opt_in_key_import():
    updates, report = extract_openwrite_settings(
        {"preferences": {"flutter.api_key": "private-key", "flutter.web_search_enabled": 1}},
        include_api_key=True,
    )

    assert updates == {"openai_api_key": "private-key"}
    assert report["imported_keys"] == ["flutter.api_key"]
    assert report["deferred_keys"] == ["flutter.web_search_enabled"]


def test_extract_openwrite_settings_reports_invalid_values_without_raising():
    updates, report = extract_openwrite_settings({"flutter.context_limit": "not-an-int"})

    assert updates == {}
    assert report["invalid_keys"] == ["flutter.context_limit"]


def test_extract_openwrite_settings_rejects_non_finite_and_non_scalar_values():
    updates, report = extract_openwrite_settings(
        {
            "flutter.context_limit": "Infinity",
            "flutter.temperature": "NaN",
            "flutter.api_key": {"unexpected": "object"},
            "flutter.system_prompt": "x" * 8001,
        },
        include_api_key=True,
    )

    assert updates == {}
    assert report["invalid_keys"] == [
        "flutter.context_limit",
        "flutter.temperature",
        "flutter.api_key",
        "flutter.system_prompt",
    ]


def test_openwrite_import_endpoint_returns_invalid_key_report_for_only_invalid_preferences():
    with pytest.raises(HTTPException) as exc_info:
        import_openwrite_settings(OpenWriteSettingsImport(preferences={"flutter.context_limit": "Infinity"}))

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["invalid_keys"] == ["flutter.context_limit"]


@pytest.mark.asyncio
async def test_chapter_context_endpoint_maps_incompatible_context_settings_to_422(monkeypatch):
    async def fail_for_context_settings(*_args, **_kwargs):
        raise WriterContextConfigError("Configured context leaves too little room.")

    monkeypatch.setattr("backend.app.main.chapter_context_package", fail_for_context_settings)
    with pytest.raises(HTTPException) as exc_info:
        await get_chapter_context(1, 1, session=None)

    assert exc_info.value.status_code == 422


def test_system_prompt_round_trips_through_env_syntax(tmp_path):
    env_path = tmp_path / ".env"
    prompt = "# Story rules\nUse \"quoted\" instructions."

    update_llm_settings(system_prompt=prompt, env_path=env_path)

    loaded = Settings(_env_file=env_path)
    assert loaded.system_prompt == prompt


def test_system_prompt_rejects_a_window_that_cannot_leave_writing_room(tmp_path):
    with pytest.raises(ValueError, match="too little room"):
        update_llm_settings(
            model_context_limit=4096,
            reserved_output_tokens=256,
            system_prompt="rule " * 1300,
            env_path=tmp_path / ".env",
        )
