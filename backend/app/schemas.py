from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class DimensionScore(BaseModel):
    model_config = ConfigDict(extra="allow")
    score: int = 0
    comment: str = ""


class QualityDimensions(BaseModel):
    model_config = ConfigDict(extra="allow")
    coherence: DimensionScore = Field(default_factory=DimensionScore)
    character_consistency: DimensionScore = Field(default_factory=DimensionScore)
    pacing: DimensionScore = Field(default_factory=DimensionScore)
    prose: DimensionScore = Field(default_factory=DimensionScore)
    theme_fit: DimensionScore = Field(default_factory=DimensionScore)
    originality: DimensionScore = Field(default_factory=DimensionScore)


class QualityCheckSchema(BaseModel):
    """Validated shape for chapter quality reports. Extra keys are preserved so the
    enrichment fields added after the LLM call (originality_check, market_reference)
    survive a round-trip through this schema."""

    model_config = ConfigDict(extra="allow")
    score: int = 0
    dimensions: QualityDimensions = Field(default_factory=QualityDimensions)
    theme_fit: str = ""
    continuity: str = ""
    motivation: str = ""
    pacing: str = ""
    trend_fit: str = ""
    originality: str = ""
    risks: List[str] = Field(default_factory=list)
    issues: List[str] = Field(default_factory=list)
    suggestions: List[str] = Field(default_factory=list)



class BookRead(BaseModel):
    id: int
    title: str
    filename: str
    status: str
    word_count: int
    chapter_count: int
    summary: str
    style_profile: Dict[str, Any]
    content_sha256: str = ""
    duplicate_of_id: Optional[int] = None
    deduplicated: bool = False
    provenance: Dict[str, Any] = Field(default_factory=dict)
    analysis_version: str = ""
    analysis_mode: str = ""
    llm_mode: str = ""
    active_analysis_run_id: Optional[str] = None
    analysis_result_source: str = ""


class StyleProfileRead(BaseModel):
    id: int
    book_id: int
    run_id: str = ""
    profile_type: str
    tone: str
    pacing: str
    sentence: str
    dialogue_ratio: str
    description_ratio: str
    hooks: List[str]
    conflicts: List[str]
    reader_rewards: List[str]
    lessons: List[str]
    raw: Dict[str, Any]


class AnalysisRunRead(BaseModel):
    id: str
    book_id: int
    config_hash: str = ""
    mode: str
    depth: str
    model: str = ""
    provider_mode: str = ""
    status: str
    stage: str
    progress: int
    result_source: str
    is_active: bool
    reused_from_run_id: Optional[str] = None
    checkpoint: Dict[str, Any] = Field(default_factory=dict)
    quality: Dict[str, Any] = Field(default_factory=dict)
    error: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    result: Optional[Dict[str, Any]] = None


class JobRead(BaseModel):
    id: str
    job_type: str
    status: str
    progress: int
    message: str
    result: Dict[str, Any]
    checkpoint: Dict[str, Any] = Field(default_factory=dict)
    error: str
    attempts: int = 0
    max_attempts: int = 0
    resumable: bool = True
    cancel_requested: bool = False
    heartbeat_at: Optional[str] = None


class TrendItem(BaseModel):
    rank: int
    title: str
    author: str = ""
    category: str = ""
    tags: List[str] = Field(default_factory=list)
    intro: str = ""
    heat: str = ""
    url: str = ""
    platform: str = ""
    source: str = ""
    channel: str = ""
    category_source: str = ""
    quality_flags: List[str] = Field(default_factory=list)


class TrendImportRequest(BaseModel):
    source: str = "manual"
    items: List[TrendItem]


class TrendFetchRequest(BaseModel):
    source: str = "qidian_newsign"
    url: Optional[str] = None
    dynamic: bool = True


class TrendMultiFetchRequest(BaseModel):
    sources: List[str] = Field(default_factory=list)
    per_source_limit: int = Field(default=25, ge=5, le=50)
    include_seed_fallback: bool = False
    dynamic: bool = True


class LlmSettingsUpdate(BaseModel):
    openai_base_url: str = ""
    openai_api_key: str = ""
    wire_api: str = "auto"
    auth_mode: str = "bearer"
    chat_model: str = ""
    llm_request_timeout_seconds: int = Field(default=240, ge=30, le=1800)
    llm_max_output_tokens: int = Field(default=4096, ge=256, le=32768)
    llm_max_concurrency: int = Field(default=1, ge=1, le=16)
    llm_reasoning_effort: str = ""
    llm_json_mode: str = "auto"
    llm_temperature: float = Field(default=0.7, ge=0, le=2)
    model_context_limit: int = Field(default=200000, ge=4096, le=2_000_000)
    reserved_output_tokens: int = Field(default=16000, ge=256, le=128_000)
    auto_clear_context: bool = True
    use_anthropic_format: bool = False
    system_prompt: str = Field(default="", max_length=8000)
    embedding_model: str = ""
    embedding_backend: str = "auto"
    embedding_model_path: str = "BAAI/bge-m3"
    allow_fake_llm: bool = True
    book_analysis_ai_final_report: bool = True
    writer_ai_quality_check: bool = True
    clear_api_key: bool = False


class OpenWriteSettingsImport(BaseModel):
    preferences: Dict[str, Any] = Field(default_factory=dict)
    include_api_key: bool = False


class ProjectCreate(BaseModel):
    title: str
    genre: str = ""
    audience: str = ""
    protagonist: str = ""
    requirements: str = ""
    taboo: str = ""
    target_words: int = 0
    target_chapters: int = Field(default=0, ge=0, le=5000)
    model_name: str = ""
    style_reference_book_id: Optional[int] = None


class ProjectMaterialPlanRequest(BaseModel):
    material: str = Field(min_length=20)
    title_hint: str = ""
    trend_snapshot_id: Optional[int] = None
    style_reference_book_id: Optional[int] = None
    preset_id: str = ""
    target_words: int = 300000
    target_chapters: int = Field(default=0, ge=0, le=5000)


class MaterialPolishRequest(BaseModel):
    material: str = Field(min_length=5)
    title_hint: str = ""
    genre: str = ""
    world_type: str = ""
    world_map: str = ""
    writing_style: str = ""
    preset_id: str = ""
    trend_snapshot_id: Optional[int] = None
    style_reference_book_id: Optional[int] = None
    target_words: int = 300000
    chapter_count: int = Field(default=120, ge=1, le=2000)


class ProjectRead(ProjectCreate):
    id: int
    bible: str
    outline: str
    plan_version: int = 0
    planning: Dict[str, Any] = Field(default_factory=dict)
    status: str


class GenerateBibleRequest(BaseModel):
    trend_snapshot_id: Optional[int] = None
    extra_requirements: str = ""
    preset_id: str = ""


class GenerateStructureRequest(BaseModel):
    trend_snapshot_id: Optional[int] = None
    extra_requirements: str = ""


class GenerateChapterPlanRequest(BaseModel):
    chapter_no: int
    user_direction: str = ""


class GenerateDraftRequest(BaseModel):
    chapter_no: int
    rewrite: bool = False
    user_direction: str = ""


class ChapterPlanUpdate(BaseModel):
    title: str = ""
    arc: str = ""
    brief: str = ""
    detailed: str = ""


class DraftUpdate(BaseModel):
    title: str = ""
    content: str
    summary: str = ""


class ChapterRevisionRequest(BaseModel):
    target_score: int = Field(default=78, ge=50, le=95)
    max_rounds: int = Field(default=1, ge=1, le=3)
    user_direction: str = ""
    force: bool = False


class DraftRestoreRequest(BaseModel):
    draft_id: int = Field(gt=0)


class ContinueWritingRequest(BaseModel):
    start_chapter: int
    count: int = Field(default=3, ge=1, le=20)
    user_direction: str = ""


class NovelMarathonRequest(BaseModel):
    start_chapter: int = Field(default=1, ge=1, le=2000)
    target_words: int = Field(default=2_000_000, ge=10_000, le=10_000_000)
    target_chapters: int = Field(default=0, ge=0, le=5000)
    minimum_chapter: int = Field(default=650, ge=1, le=2000)
    max_chapter: int = Field(default=680, ge=1, le=2000)
    audit_every_chapters: int = Field(default=20, ge=0, le=100)
    user_direction: str = ""


class AutoWriteRequest(BaseModel):
    project_id: Optional[int] = None
    material: str = ""
    title_hint: str = ""
    trend_snapshot_id: Optional[int] = None
    style_reference_book_id: Optional[int] = None
    preset_id: str = ""
    target_words: int = 300000
    target_chapters: int = Field(default=0, ge=0, le=5000)
    start_chapter: int = 1
    count: int = Field(default=3, ge=1, le=20)
    user_direction: str = ""


class ChapterPlanRead(BaseModel):
    id: int
    project_id: int
    chapter_no: int
    title: str
    arc: str
    brief: str
    detailed: str
    entry_state: Dict[str, Any] = Field(default_factory=dict)
    exit_state: Dict[str, Any] = Field(default_factory=dict)
    quality: Dict[str, Any] = Field(default_factory=dict)
    status: str


class DraftRead(BaseModel):
    id: int
    project_id: int
    chapter_no: int
    title: str
    content: str
    summary: str
    word_count: int
    version: int
    generation: Dict[str, Any] = Field(default_factory=dict)


class QualityReportRead(BaseModel):
    id: int
    project_id: int
    chapter_no: int
    draft_id: Optional[int]
    score: int
    report: Dict[str, Any]


class PlotArcRead(BaseModel):
    id: int
    project_id: int
    arc_type: str
    title: str
    chapter_start: int
    chapter_end: int
    goal: str
    conflict: str
    payoff: str
    summary: str = ""
    promise: str = ""
    escalation: str = ""
    emotional_turn: str = ""
    parent_title: str = ""
    plan_version: int = 1
    status: str
    order_index: int


class SceneCardRead(BaseModel):
    id: int
    project_id: int
    chapter_no: int
    scene_index: int
    title: str
    pov: str
    location: str
    goal: str
    obstacle: str
    conflict: str
    turn: str
    outcome: str = ""
    hook: str
    entry_state: Dict[str, Any] = Field(default_factory=dict)
    exit_state: Dict[str, Any] = Field(default_factory=dict)
    status: str
