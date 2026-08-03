# Contributing

## Development

1. Copy `.env.example` to `.env` and set model-provider values locally.
2. Run `./scripts/install.ps1` once.
3. Run `./scripts/dev.ps1` for the local API and web app.
4. Run `./scripts/check.ps1` before opening a pull request.

## Boundaries

- Do not commit `.env`, local databases, uploaded books, generated drafts, model outputs, or logs.
- Do not add proprietary application code, reverse-engineered assets, or license-circumvention features.
- Preserve source attribution and license notices for third-party dependencies.

## Pull Requests

Keep changes focused, include tests for backend behavior where practical, and verify the frontend production build. Describe any model-provider, storage, migration, or data-retention impact in the pull request.
