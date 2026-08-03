# OpenWrite Functional Reconstruction Contract

WriteFast is a clean-room, maintainable source implementation of the observable writing workflow and preference contract. It is not a recovered Flutter/Dart source tree and does not include account, payment, membership, device, or licensing behavior.

## Supported preference migration

The OpenWrite migration panel accepts a user-provided JSON object with `flutter.*` preference keys. It imports only writing and model settings.

| OpenWrite key | WriteFast setting |
| --- | --- |
| `flutter.llm_base_url` | API base URL |
| `flutter.model` | chat model |
| `flutter.temperature` | model temperature |
| `flutter.context_limit` | model context limit |
| `flutter.reserved_output_tokens` | reserved output tokens |
| `flutter.auto_clear_context` | automatic context compression |
| `flutter.use_anthropic_format` | Anthropic Messages protocol |
| `flutter.system_prompt` | global system prompt |

`flutter.api_key` is not imported unless the user explicitly enables the API-key checkbox. When the box is off, the browser removes a top-level or nested key before the migration request is sent. The backend never includes a raw imported key in its migration report.

## Context behavior

WriteFast reserves the configured output-token budget before compiling chapter context. When automatic context compression is enabled, lower-priority context is compacted and recorded in a manifest. When disabled, an oversized context fails explicitly rather than silently dropping material.

## Deferred assets

Skill registry entries, projects, memo/session archives, WebDAV state, UI layout preferences, notifications, and external web/ranking-search providers remain separate migration work because their on-disk schemas and provider contracts cannot be determined reliably from an AOT binary alone. The existing WriteFast project, chapter, source-book, memory, trend-import, and export models are already source-managed and independently editable.
