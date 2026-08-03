$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (!(Test-Path ".\.venv\Scripts\python.exe")) {
  Write-Host "Virtual env not found. Run .\scripts\install.ps1 first."
  exit 1
}

$script = @'
import sqlite3
from pathlib import Path

db = Path("data/writefast.sqlite3")
tables = [
    "qualityreport",
    "draft",
    "chapterplan",
    "scenecard",
    "plotarc",
    "clue",
    "fact",
    "relation",
    "character",
    "chunk",
    "chapter",
    "sourcebook",
    "trendsnapshot",
    "writingproject",
    "job",
]

if db.exists():
    conn = sqlite3.connect(db)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=OFF")
        for table in tables:
            try:
                cur.execute(f"DELETE FROM {table}")
            except sqlite3.OperationalError:
                pass
        conn.commit()
    finally:
        conn.close()

for folder in ["data/chroma", "data/drafts", "data/exports", "data/trends"]:
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    for child in path.iterdir():
        if child.name != ".gitkeep":
            try:
                if child.is_dir():
                    import shutil
                    shutil.rmtree(child)
                else:
                    child.unlink()
            except PermissionError:
                print(f"Skipped locked file: {child}")

print("WriteFast data reset complete.")
'@

$script | & ".\.venv\Scripts\python.exe" -
