"""Narrow, explicit migration support for observable OpenWrite preferences.

This module intentionally imports only author-controlled writing configuration.
It does not process membership, device, payment, or account state.
"""

import math
from typing import Any, Callable, Dict, List, Tuple

from .config import MAX_SYSTEM_PROMPT_CHARS


def _as_string(value: Any) -> str:
    if isinstance(value, (dict, list)):
        raise ValueError("expected a scalar string")
    return str(value or "").strip()


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("expected a finite boolean")
        return bool(value)
    normalized = str(value or "").strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off", ""}:
        return False
    raise ValueError("expected a boolean")


def _as_int(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("expected an integer")
    number = float(value)
    if not math.isfinite(number) or not number.is_integer():
        raise ValueError("expected a finite integer")
    return int(number)


def _as_float(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("expected a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("expected a finite number")
    return number


def _as_system_prompt(value: Any) -> str:
    prompt = _as_string(value)
    if len(prompt) > MAX_SYSTEM_PROMPT_CHARS:
        raise ValueError("system prompt is too long")
    return prompt


_PREFERENCE_FIELDS: Dict[str, Tuple[str, Callable[[Any], Any]]] = {
    "flutter.llm_base_url": ("openai_base_url", _as_string),
    "flutter.model": ("chat_model", _as_string),
    "flutter.temperature": ("llm_temperature", _as_float),
    "flutter.context_limit": ("model_context_limit", _as_int),
    "flutter.reserved_output_tokens": ("reserved_output_tokens", _as_int),
    "flutter.auto_clear_context": ("auto_clear_context", _as_bool),
    "flutter.use_anthropic_format": ("use_anthropic_format", _as_bool),
    "flutter.system_prompt": ("system_prompt", _as_system_prompt),
}

_DEFERRED_KEYS = {
    "flutter.active_skill_ids",
    "flutter.skill_list",
    "flutter.default_skills_initialized",
    "flutter.current_novel_project",
    "flutter.novel_projects",
    "flutter.read_notification_ids",
    "flutter.migration_version",
    "flutter.is_connected",
    "flutter.web_search_enabled",
    "flutter.rank_data_enabled",
}


def extract_openwrite_settings(
    preferences: Dict[str, Any], *, include_api_key: bool = False
) -> Tuple[Dict[str, Any], Dict[str, List[str]]]:
    """Turn a copied preference object into safe WriteFast setting updates.

    The return report contains field names only, never values, so callers can show
    a migration summary without echoing a credential back to the browser.
    """
    source = preferences.get("preferences") if isinstance(preferences.get("preferences"), dict) else preferences
    updates: Dict[str, Any] = {}
    report: Dict[str, List[str]] = {
        "imported_keys": [],
        "ignored_keys": [],
        "deferred_keys": [],
        "sensitive_skipped": [],
        "invalid_keys": [],
    }

    for key, value in source.items():
        if key == "flutter.api_key":
            try:
                api_key = _as_string(value)
            except (TypeError, ValueError, OverflowError):
                report["invalid_keys"].append(key)
                continue
            if include_api_key and api_key:
                updates["openai_api_key"] = api_key
                report["imported_keys"].append(key)
            else:
                report["sensitive_skipped"].append(key)
            continue
        field = _PREFERENCE_FIELDS.get(key)
        if field is None:
            target = "deferred_keys" if key in _DEFERRED_KEYS else "ignored_keys"
            report[target].append(key)
            continue
        destination, converter = field
        try:
            updates[destination] = converter(value)
            report["imported_keys"].append(key)
        except (TypeError, ValueError, OverflowError):
            report["invalid_keys"].append(key)

    return updates, report
