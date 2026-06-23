export type Book = {
  id: number;
  title: string;
  filename: string;
  status: string;
  word_count: number;
  chapter_count: number;
  summary: string;
  style_profile: Record<string, unknown>;
};

export type BookSearchHit = {
  content: string;
  metadata: string;
};

export type StyleProfile = {
  id: number;
  book_id: number;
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
  error: string;
};

export type TrendSnapshot = {
  id: number;
  source: string;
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
  style_reference_book_id?: number | null;
  bible: string;
  outline: string;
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
};

export type QualityReport = {
  id: number;
  project_id: number;
  chapter_no: number;
  draft_id?: number;
  score: number;
  report: Record<string, unknown>;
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
  hook: string;
  status: string;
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
};

export type LlmStatus = {
  configured: boolean;
  mode: string;
  base_url: string;
  chat_model: string;
  embedding_model: string;
  allow_fake_llm: boolean;
  ok?: boolean;
  message?: string;
};

export type LlmSettings = {
  openai_base_url: string;
  chat_model: string;
  embedding_model: string;
  allow_fake_llm: boolean;
  has_api_key: boolean;
  api_key_preview: string;
};

export type LlmSettingsUpdate = {
  openai_base_url: string;
  openai_api_key?: string;
  chat_model: string;
  embedding_model: string;
  allow_fake_llm: boolean;
  clear_api_key?: boolean;
};
