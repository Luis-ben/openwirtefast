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


class StyleProfileRead(BaseModel):
    id: int
    book_id: int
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


class JobRead(BaseModel):
    id: str
    job_type: str
    status: str
    progress: int
    message: str
    result: Dict[str, Any]
    error: str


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


class TrendImportRequest(BaseModel):
    source: str = "manual"
    items: List[TrendItem]


class TrendFetchRequest(BaseModel):
    source: str = "qidian_newsign"
    url: Optional[str] = None


class TrendMultiFetchRequest(BaseModel):
    sources: List[str] = Field(default_factory=list)
    per_source_limit: int = Field(default=25, ge=5, le=50)
    include_seed_fallback: bool = True


class LlmSettingsUpdate(BaseModel):
    openai_base_url: str = ""
    openai_api_key: str = ""
    chat_model: str = ""
    embedding_model: str = ""
    allow_fake_llm: bool = True
    clear_api_key: bool = False


class ProjectCreate(BaseModel):
    title: str
    genre: str = ""
    audience: str = ""
    protagonist: str = ""
    requirements: str = ""
    taboo: str = ""
    target_words: int = 0
    style_reference_book_id: Optional[int] = None


class ProjectMaterialPlanRequest(BaseModel):
    material: str = Field(min_length=20)
    title_hint: str = ""
    trend_snapshot_id: Optional[int] = None
    style_reference_book_id: Optional[int] = None
    preset_id: str = ""
    target_words: int = 300000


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


class ContinueWritingRequest(BaseModel):
    start_chapter: int
    count: int = Field(default=3, ge=1, le=20)
    user_direction: str = ""


class AutoWriteRequest(BaseModel):
    project_id: Optional[int] = None
    material: str = ""
    title_hint: str = ""
    trend_snapshot_id: Optional[int] = None
    style_reference_book_id: Optional[int] = None
    preset_id: str = ""
    target_words: int = 300000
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
    hook: str
    status: str
