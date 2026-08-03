"""Fast repository readiness check that does not require local services."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REQUIRED_PATHS = (
    ".env.example",
    ".gitignore",
    "README.md",
    "CLEAN_ROOM_NOTICE.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "compose.yml",
    "Dockerfile.backend",
    "Dockerfile.frontend",
    "docker/nginx.conf",
    "backend/requirements.txt",
    "backend/app/main.py",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/index.html",
    "frontend/src/main.tsx",
)


def main() -> int:
    errors: list[str] = []
    print("WriteFast repository readiness check")

    for relative_path in REQUIRED_PATHS:
        if (ROOT / relative_path).is_file():
            print(f"OK   {relative_path}")
        else:
            errors.append(f"Missing required file: {relative_path}")

    package_path = ROOT / "frontend/package.json"
    if package_path.is_file():
        try:
            package = json.loads(package_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid frontend/package.json: {exc}")
        else:
            if package.get("name") != "writefast-novel-studio":
                errors.append("frontend/package.json must use the WriteFast package name")
            if not package.get("scripts", {}).get("build"):
                errors.append("frontend/package.json is missing a build script")

    for folder in ("uploads", "chroma", "drafts", "trends", "exports"):
        placeholder = ROOT / "data" / folder / ".gitkeep"
        if not placeholder.is_file():
            errors.append(f"Missing data placeholder: data/{folder}/.gitkeep")

    if errors:
        print("\nFAILED")
        for error in errors:
            print(f"- {error}")
        return 1

    print("\nReady for dependency checks: run .\\scripts\\check.ps1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
