export type Book = {
  id: number;
  title: string;
  filename: string;
  status: string;
  word_count: number;
  chapter_count: number;
  summary: string;
  style_profile: Record<string, unknown>;
  content_sha256?: string;
  duplicate_of_id?: number | null;
  deduplicated?: boolean;
  provenance?: Record<string, unknown>;
  analysis_version?: string;
  analysis_mode?: string;
  llm_mode?: string;
  active_analysis_run_id?: string | null;
  analysis_result_source?: string;
};

export type BookSearchHit = {
  content: string;
  metadata: string | Record<string, unknown>;
  citation?: { book_id?: number; chapter_id?: number | null; chunk_id?: number | null };
  retrieval?: string;
  score?: number;
  retrieval_scores?: Record<string, number>;
};

export type StyleProfile = {
  id: number;
  book_id: number;
  run_id?: string;
  profile_type: string;
  tone: string;
  pacing: string;
  sentence: string;
  dialogue_ratio: string;
  description_ratio: string;
  hooks: string[];
  conflicts: string[];
  reader_rewards: string[];
  lessons: string[];
  raw: Record<string, unknown>;
};

export type AnalysisRun = {
  id: string;
  book_id: number;
  config_hash: string;
  mode: string;
  depth: string;
  model: string;
  provider_mode: string;
  status: "running" | "partial" | "failed" | "completed" | string;
  stage: string;
  progress: number;
  result_source: "api" | "demo" | "local_fallback" | "partial" | "failed" | string;
  is_active: boolean;
  reused_from_run_id?: string | null;
  checkpoint: Record<string, unknown>;
  quality: Record<string, unknown>;
  error: string;
  started_at?: string | null;
  completed_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  result?: Record<string, unknown> | null;
};

export type BookSearchResult = {
  book_id: number;
  query: string;
  results: BookSearchHit[];
};

export type ProjectSearchHit = {
  kind: string;
  content: string;
  metadata: string;
  score: number;
  chapter_no?: number | null;
  source_id?: number | null;
};

export type ProjectSearchResult = {
  project_id: number;
  query: string;
  before_chapter?: number | null;
  results: ProjectSearchHit[];
};

export type LogicGraph = {
  nodes: Array<{
    id: string;
    label: string;
    kind: string;
    meta: Record<string, unknown>;
  }>;
  edges: Array<{
    source: string;
    target: string;
    label: string;
    kind: string;
    meta: Record<string, unknown>;
  }>;
  summary: Record<string, number>;
  analysis?: GraphAnalysis;
};

export type GraphAnalysis = {
  available: boolean;
  key_characters: Array<{ name: string; centrality: number; degree: number }>;
  bridges: Array<{ name: string; bridge_score: number }>;
  communities: Array<{ id: number; size: number; members: string[]; core: string }>;
  metrics: {
    character_count: number;
    relation_count: number;
    community_count: number;
    community_method: string;
  };
};

export type GraphFaction = {
  id: number;
  core: string;
  size: number;
  members: string[];
  label: string;
  role: string;
  summary: string;
};

export type GraphFactions = {
  available: boolean;
  method: string;
  factions: GraphFaction[];
};

export type MarketReference = {
  project_id: number;
  snapshot: {
    id: number;
    source: string;
    captured_at: string;
    sample_size: number;
  } | null;
  trend_fit_score: number;
  matched_signals: string[];
  missing_signals: string[];
  writing_advice: string[];
  market_signals: Record<string, unknown>;
};

export type ProjectBoard = {
  project_id: number;
  project: Record<string, unknown>;
  metrics: {
    draft_count: number;
    planned_count: number;
    scene_count: number;
    total_words: number;
    target_words: number;
    avg_words_per_chapter: number;
    latest_chapter: number;
    next_chapter: number;
    estimated_target_chapters: number;
    word_completion: number;
    chapter_completion: number;
    open_clue_count: number;
  };
  active_arc: Record<string, unknown> | null;
  active_small_story: Record<string, unknown> | null;
  arcs: Array<Record<string, unknown>>;
  small_stories: Array<Record<string, unknown>>;
  next_actions: string[];
  risks: string[];
};

export type CharacterTaskBoard = {
  project_id: number;
  protagonist: string;
  tasks: Array<{
    name: string;
    role: string;
    narrative_task: string;
    arc_focus: string;
    motivation: string;
    current_state: string;
    first_seen?: string;
    relations: Array<Record<string, unknown>>;
    recent_evidence?: string[];
    next_use: string;
    risk: string;
  }>;
  summary: Record<string, number>;
  next_actions: string[];
};

export type Job = {
  id: string;
  job_type: string;
  status: string;
  progress: number;
  message: string;
  result: Record<string, unknown>;
  checkpoint: Record<string, unknown>;
  error: string;
  attempts?: number;
  max_attempts?: number;
  resumable?: boolean;
  cancel_requested?: boolean;
  heartbeat_at?: string | null;
};

export type NovelMarathonPayload = {
  start_chapter: number;
  target_words: number;
  target_chapters?: number;
  minimum_chapter: number;
  max_chapter: number;
  audit_every_chapters: number;
  user_direction?: string;
};

export type TrendSnapshot = {
  id: number;
  source: string;
  platform?: string;
  channel?: string;
  data_kind?: "live" | "imported" | "sample" | "failed" | string;
  status?: string;
  item_count?: number;
  parser_version?: string;
  provenance?: Record<string, unknown>;
  captured_at: string;
  analysis: Record<string, unknown>;
  items?: TrendItem[];
};

export type TrendItem = {
  rank: number;
  title: string;
  author?: string;
  category?: string;
  tags?: string[];
  intro?: string;
  heat?: string;
  url?: string;
  platform?: string;
  source?: string;
  channel?: string;
  category_source?: string;
  quality_flags?: string[];
};

export type TrendOverview = {
  captured_at: string;
  snapshot_count: number;
  item_count: number;
  data_kinds: Record<string, number>;
  platforms: Array<{ name: string; count: number; percent: number }>;
  categories: Array<{ name: string; count: number; percent: number }>;
  snapshots: TrendSnapshot[];
  source_health?: {
    freshness_minutes: number;
    summary: {
      configured: number;
      healthy: number;
      stale: number;
      failing: number;
      never: number;
    };
    sources: Array<{
      source: string;
      platform: string;
      channel: string;
      health: "healthy" | "stale" | "failing" | "never" | string;
      last_checked_at?: string | null;
      last_success_at?: string | null;
      age_minutes?: number | null;
      item_count: number;
      quality_score: number;
      category_rate: number;
      last_error: string;
    }>;
  };
};

export type IntegrationStatus = {
  embedding_backend: string;
  note: string;
  integrations: Array<{
    id: string;
    name: string;
    available: boolean;
    active: boolean;
    role: string;
    url: string;
  }>;
};

export type MaterialPolishResult = {
  title_candidates?: string[];
  expanded_material: string;
  core_hook?: string;
  world_setup?: string;
  character_seeds?: string[];
  plot_engine?: string;
  selling_points?: string[];
  risks?: string[];
  requirements_block?: string;
  next_questions?: string[];
};

export type Project = {
  id: number;
  title: string;
  genre: string;
  audience: string;
  protagonist: string;
  requirements: string;
  taboo: string;
  target_words: number;
  target_chapters: number;
  model_name?: string;
  style_reference_book_id?: number | null;
  bible: string;
  outline: string;
  plan_version?: number;
  planning?: Record<string, unknown>;
  status: string;
};

export type NovelPreset = {
  id: string;
  name: string;
  genre: string;
  audience: string;
  tone?: string;
  selling_points: string[];
  opening_hooks?: string[];
  reader_rewards?: string[];
  story_structure?: Record<string, string>;
  requirements?: string;
  taboo?: string;
  style_prompt?: string;
};

export type ChapterPlan = {
  id: number;
  project_id: number;
  chapter_no: number;
  title: string;
  arc: string;
  brief: string;
  detailed: string;
  entry_state?: Record<string, unknown>;
  exit_state?: Record<string, unknown>;
  quality?: { score?: number; ok?: boolean; issues?: string[] };
  status: string;
};

export type Draft = {
  id: number;
  project_id: number;
  chapter_no: number;
  title: string;
  content: string;
  summary: string;
  word_count: number;
  version: number;
  generation?: Record<string, unknown>;
};

export type QualityReport = {
  id: number;
  project_id: number;
  chapter_no: number;
  draft_id?: number;
  score: number;
  report: Record<string, unknown>;
};

export type QualityDebt = {
  project_id: number;
  threshold: number;
  summary: {
    chapter_count: number;
    passing_count: number;
    debt_count: number;
    critical_count: number;
    unscored_count: number;
    average_score: number;
  };
  items: Array<{
    chapter_no: number;
    draft_id: number;
    version: number;
    version_count: number;
    title: string;
    word_count: number;
    score: number | null;
    status: string;
    severity: "critical" | "warning" | string;
    quality_mode: string;
    issues: string[];
    suggestions: string[];
  }>;
};

export type ProjectMemory = {
  facts: Array<Record<string, unknown>>;
  clues: Array<Record<string, unknown>>;
  ledger: string;
};

export type PlotArc = {
  id: number;
  project_id: number;
  arc_type: string;
  title: string;
  chapter_start: number;
  chapter_end: number;
  goal: string;
  conflict: string;
  payoff: string;
  summary?: string;
  promise?: string;
  escalation?: string;
  emotional_turn?: string;
  parent_title?: string;
  plan_version?: number;
  status: string;
  order_index: number;
};

export type SceneCard = {
  id: number;
  project_id: number;
  chapter_no: number;
  scene_index: number;
  title: string;
  pov: string;
  location: string;
  goal: string;
  obstacle: string;
  conflict: string;
  turn: string;
  outcome?: string;
  hook: string;
  entry_state?: Record<string, unknown>;
  exit_state?: Record<string, unknown>;
  status: string;
};

export type ProjectDetail = {
  project: Project;
  plans: ChapterPlan[];
  drafts: Draft[];
  reports: QualityReport[];
  arcs: PlotArc[];
  scenes: SceneCard[];
  characters: Array<Record<string, unknown>>;
  relations: Array<Record<string, unknown>>;
  chapter_window?: {
    start: number;
    end: number;
    latest: number;
    limit: number;
    has_older: boolean;
  };
};

export type ProjectChapterDetail = {
  chapter_no: number;
  plan: ChapterPlan | null;
  drafts: Draft[];
  reports: QualityReport[];
  scenes: SceneCard[];
};

export type ChapterContext = {
  project: Record<string, unknown>;
  chapter_no: number;
  user_direction: string;
  bible: string;
  outline: string;
  chapter_plan: Record<string, unknown> | null;
  active_arcs: Array<Record<string, unknown>>;
  scene_cards: Array<Record<string, unknown>>;
  recent_context: string;
  ledger: string;
  characters: Array<Record<string, unknown>>;
  relations: Array<Record<string, unknown>>;
  style_reference: string;
  reference_hits: Array<Record<string, unknown>>;
  project_hits: ProjectSearchHit[];
  board: ProjectBoard;
  character_tasks: CharacterTaskBoard;
  compiled_context?: {
    text: string;
    manifest: Array<Record<string, unknown>>;
    characters: number;
    estimated_tokens: number;
    token_budget: number;
    truncated: boolean;
  };
};

export type LlmStatus = {
  configured: boolean;
  mode: string;
  base_url: string;
  wire_api?: string;
  auth_mode?: string;
  json_mode?: string;
  chat_model: string;
  embedding_model: string;
  allow_fake_llm: boolean;
  embedding_backend?: string;
  embedding_collection?: string;
  semantic_embeddings?: boolean;
  llm_request_timeout_seconds?: number;
  llm_max_output_tokens?: number;
  llm_max_concurrency?: number;
  llm_reasoning_effort?: string;
  llm_temperature?: number;
  model_context_limit?: number;
  reserved_output_tokens?: number;
  auto_clear_context?: boolean;
  use_anthropic_format?: boolean;
  system_prompt?: string;
  ok?: boolean;
  message?: string;
  provider_metrics?: ProviderMetrics;
};

export type ProviderMetrics = {
  request_count: number;
  failure_count: number;
  average_latency_ms: number;
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  cached_tokens?: number;
  token_reporting?: "provider_reported" | "unavailable" | string;
  endpoints: Record<string, number>;
  statuses: Record<string, number>;
  last_request: {
    at?: string;
    host?: string;
    endpoint?: string;
    status?: number;
    latency_ms?: number;
  };
};

export type SystemMetrics = {
  api: {
    captured_at: string;
    request_count: number;
    server_error_count: number;
    average_latency_ms: number;
    top_routes: Array<{ route: string; count: number }>;
  };
  provider: ProviderMetrics;
  maintenance: {
    trend?: Record<string, unknown>;
    trend_interval_minutes?: number;
    trend_sources?: string[];
    backup_interval_hours?: number;
    workers_running?: number;
  };
};

export type DatabaseBackup = {
  ok: boolean;
  created: boolean;
  path: string;
  filename: string;
  size_bytes: number;
  created_at: string;
  reason: string;
  message: string;
};

export type LlmSettings = {
  openai_base_url: string;
  wire_api: string;
  auth_mode: string;
  chat_model: string;
  llm_request_timeout_seconds: number;
  llm_max_output_tokens: number;
  llm_max_concurrency: number;
  llm_reasoning_effort: string;
  llm_json_mode: string;
  llm_temperature: number;
  model_context_limit: number;
  reserved_output_tokens: number;
  auto_clear_context: boolean;
  use_anthropic_format: boolean;
  system_prompt: string;
  embedding_model: string;
  embedding_backend: string;
  embedding_model_path: string;
  allow_fake_llm: boolean;
  book_analysis_ai_final_report: boolean;
  writer_ai_quality_check: boolean;
  has_api_key: boolean;
  api_key_preview: string;
};

export type LlmSettingsUpdate = {
  openai_base_url: string;
  wire_api: string;
  auth_mode: string;
  openai_api_key?: string;
  chat_model: string;
  llm_request_timeout_seconds: number;
  llm_max_output_tokens: number;
  llm_max_concurrency: number;
  llm_reasoning_effort: string;
  llm_json_mode: string;
  llm_temperature: number;
  model_context_limit: number;
  reserved_output_tokens: number;
  auto_clear_context: boolean;
  use_anthropic_format: boolean;
  system_prompt: string;
  embedding_model: string;
  embedding_backend: string;
  embedding_model_path: string;
  allow_fake_llm: boolean;
  book_analysis_ai_final_report: boolean;
  writer_ai_quality_check: boolean;
  clear_api_key?: boolean;
};

export type OpenWriteSettingsImportResult = {
  saved: boolean;
  settings: LlmSettings;
  status: LlmStatus;
  imported_keys: string[];
  ignored_keys: string[];
  deferred_keys: string[];
  sensitive_skipped: string[];
  invalid_keys: string[];
};
