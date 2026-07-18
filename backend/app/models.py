from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class SourceBook(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    filename: str
    file_path: str
    status: str = "uploaded"
    word_count: int = 0
    chapter_count: int = 0
    summary: str = ""
    style_profile_json: str = "{}"
    content_sha256: str = Field(default="", index=True)
    duplicate_of_id: Optional[int] = Field(default=None, index=True)
    provenance_json: str = "{}"
    analysis_version: str = ""
    analysis_mode: str = ""
    llm_mode: str = ""
    active_analysis_run_id: Optional[str] = Field(default=None, index=True)
    analyzed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class AnalysisRun(SQLModel, table=True):
    id: str = Field(primary_key=True)
    book_id: int = Field(index=True)
    config_hash: str = Field(default="", index=True)
    mode: str = "layered"
    depth: str = "standard"
    model: str = ""
    provider_mode: str = ""
    status: str = Field(default="running", index=True)
    stage: str = "created"
    progress: int = 0
    result_source: str = Field(default="partial", index=True)
    is_active: bool = Field(default=False, index=True)
    reused_from_run_id: Optional[str] = Field(default=None, index=True)
    checkpoint_json: str = "{}"
    quality_json: str = "{}"
    result_json: str = "{}"
    error: str = ""
    started_at: datetime = Field(default_factory=now_utc)
    completed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class StyleProfile(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    profile_type: str = "book"
    tone: str = ""
    pacing: str = ""
    sentence: str = ""
    dialogue_ratio: str = ""
    description_ratio: str = ""
    hooks_json: str = "[]"
    conflicts_json: str = "[]"
    reader_rewards_json: str = "[]"
    lessons_json: str = "[]"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class ChapterAnalysis(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    chapter_id: Optional[int] = Field(default=None, index=True)
    chapter_index: int = Field(index=True)
    title: str = ""
    story_summary: str = ""
    protagonist_emotion: str = ""
    worldbuilding: str = ""
    golden_finger: str = ""
    author_style: str = ""
    skill_json: str = "{}"
    quality_json: str = "{}"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class StoryUnitAnalysis(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    unit_index: int = Field(index=True)
    chapter_start: int = Field(index=True)
    chapter_end: int = Field(index=True)
    title: str = ""
    summary: str = ""
    emotional_story: str = ""
    worldbuilding: str = ""
    golden_finger: str = ""
    skill_json: str = "{}"
    quality_json: str = "{}"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class VolumeAnalysis(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    volume_index: int = Field(index=True)
    chapter_start: int = Field(index=True)
    chapter_end: int = Field(index=True)
    title: str = ""
    summary: str = ""
    protagonist_arc: str = ""
    world_arc: str = ""
    golden_finger_arc: str = ""
    skill_json: str = "{}"
    quality_json: str = "{}"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class BookAnalysisReport(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    mode: str = "deep_layered"
    summary: str = ""
    story_overview_json: str = "{}"
    protagonist_emotional_story_json: str = "{}"
    worldbuilding_json: str = "{}"
    golden_finger_json: str = "{}"
    author_style_json: str = "{}"
    reusable_skill_json: str = "{}"
    quality_json: str = "{}"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class CharacterLedger(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    name: str = Field(index=True)
    role: str = ""
    desire: str = ""
    emotional_arc: str = ""
    relationships_json: str = "[]"
    evidence_json: str = "[]"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class ClueLedger(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    run_id: str = Field(default="", index=True)
    clue: str = Field(index=True)
    introduced_chapter: Optional[int] = Field(default=None, index=True)
    payoff_chapter: Optional[int] = Field(default=None, index=True)
    status: str = "open"
    setup: str = ""
    payoff: str = ""
    evidence_json: str = "[]"
    raw_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class Chapter(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    chapter_index: int
    title: str
    content: str
    summary: str = ""
    word_count: int = 0
    created_at: datetime = Field(default_factory=now_utc)


class Chunk(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: int = Field(index=True)
    analysis_run_id: str = Field(default="", index=True)
    chapter_id: Optional[int] = Field(default=None, index=True)
    chunk_index: int
    content: str
    summary: str = ""
    embedding_id: str = Field(default="", index=True)
    content_sha256: str = Field(default="", index=True)
    embedding_backend: str = ""


class Character(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: Optional[int] = Field(default=None, index=True)
    project_id: Optional[int] = Field(default=None, index=True)
    analysis_run_id: str = Field(default="", index=True)
    name: str = Field(index=True)
    role: str = ""
    motivation: str = ""
    state: str = ""
    first_seen: str = ""
    notes: str = ""
    canonical_name: str = ""
    aliases_json: str = "[]"
    confidence: float = 0.0
    evidence_json: str = "[]"


class Relation(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: Optional[int] = Field(default=None, index=True)
    project_id: Optional[int] = Field(default=None, index=True)
    analysis_run_id: str = Field(default="", index=True)
    source_name: str
    target_name: str
    relation_type: str
    evidence: str = ""
    confidence: float = 0.0
    chapter_start: Optional[int] = Field(default=None, index=True)
    chapter_end: Optional[int] = Field(default=None, index=True)
    provenance_json: str = "{}"


class Fact(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: Optional[int] = Field(default=None, index=True)
    project_id: Optional[int] = Field(default=None, index=True)
    analysis_run_id: str = Field(default="", index=True)
    chapter_no: Optional[int] = Field(default=None, index=True)
    fact_type: str = "general"
    content: str
    status: str = "active"
    evidence: str = ""
    confidence: float = 0.0
    valid_from_chapter: Optional[int] = Field(default=None, index=True)
    valid_to_chapter: Optional[int] = Field(default=None, index=True)
    provenance_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)


class Clue(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    book_id: Optional[int] = Field(default=None, index=True)
    project_id: Optional[int] = Field(default=None, index=True)
    analysis_run_id: str = Field(default="", index=True)
    introduced_chapter: Optional[int] = None
    resolved_chapter: Optional[int] = None
    content: str
    status: str = "open"
    payoff_hint: str = ""
    confidence: float = 0.0
    evidence_json: str = "[]"
    provenance_json: str = "{}"


class TrendSnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    source: str
    platform: str = Field(default="", index=True)
    channel: str = Field(default="", index=True)
    data_kind: str = Field(default="live", index=True)
    status: str = Field(default="ok", index=True)
    item_count: int = 0
    parser_version: str = ""
    provenance_json: str = "{}"
    captured_at: datetime = Field(default_factory=now_utc)
    raw_json: str = "[]"
    analysis_json: str = "{}"


class WritingProject(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    genre: str = ""
    audience: str = ""
    protagonist: str = ""
    requirements: str = ""
    taboo: str = ""
    target_words: int = 0
    target_chapters: int = 0
    model_name: str = ""
    style_reference_book_id: Optional[int] = Field(default=None, index=True)
    bible: str = ""
    outline: str = ""
    planning_json: str = "{}"
    plan_version: int = 0
    status: str = "created"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class PlotArc(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(index=True)
    arc_type: str = "major"
    title: str
    chapter_start: int = 1
    chapter_end: int = 1
    goal: str = ""
    conflict: str = ""
    payoff: str = ""
    summary: str = ""
    promise: str = ""
    escalation: str = ""
    emotional_turn: str = ""
    parent_title: str = ""
    raw_json: str = "{}"
    plan_version: int = 1
    status: str = "planned"
    order_index: int = 0
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class SceneCard(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(index=True)
    chapter_no: int = Field(index=True)
    scene_index: int = 1
    title: str = ""
    pov: str = ""
    location: str = ""
    goal: str = ""
    obstacle: str = ""
    conflict: str = ""
    turn: str = ""
    outcome: str = ""
    hook: str = ""
    entry_state_json: str = "{}"
    exit_state_json: str = "{}"
    status: str = "planned"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class ChapterPlan(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(index=True)
    chapter_no: int = Field(index=True)
    title: str = ""
    arc: str = ""
    brief: str = ""
    detailed: str = ""
    entry_state_json: str = "{}"
    exit_state_json: str = "{}"
    quality_json: str = "{}"
    status: str = "planned"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class Draft(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(index=True)
    chapter_no: int = Field(index=True)
    title: str = ""
    content: str = ""
    summary: str = ""
    word_count: int = 0
    version: int = 1
    generation_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class QualityReport(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(index=True)
    chapter_no: int = Field(index=True)
    draft_id: Optional[int] = Field(default=None, index=True)
    score: int = 0
    report_json: str = "{}"
    created_at: datetime = Field(default_factory=now_utc)


class Job(SQLModel, table=True):
    id: str = Field(primary_key=True)
    job_type: str
    status: str = "queued"
    progress: int = 0
    message: str = ""
    result_json: str = "{}"
    payload_json: str = "{}"
    checkpoint_json: str = "{}"
    error: str = ""
    attempts: int = 0
    max_attempts: int = 2
    cancel_requested: bool = False
    resumable: bool = True
    worker_id: str = ""
    heartbeat_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)
