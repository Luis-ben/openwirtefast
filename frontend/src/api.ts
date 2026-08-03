import type { AnalysisRun, Book, BookSearchResult, CharacterTaskBoard, ChapterContext, ChapterPlan, DatabaseBackup, Draft, GraphFactions, IntegrationStatus, Job, LlmSettings, LlmSettingsUpdate, LlmStatus, LogicGraph, MarketReference, MaterialPolishResult, NovelMarathonPayload, NovelPreset, OpenWriteSettingsImportResult, PlotArc, Project, ProjectBoard, ProjectChapterDetail, ProjectDetail, ProjectMemory, ProjectSearchResult, QualityDebt, QualityReport, SceneCard, StyleProfile, SystemMetrics, TrendItem, TrendOverview, TrendSnapshot } from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || response.statusText);
  }
  return response.json() as Promise<T>;
}

async function requestOptional<T>(url: string, init?: RequestInit): Promise<T | null> {
  const response = await fetch(url, init);
  if (response.status === 404) return null;
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || response.statusText);
  }
  return response.json() as Promise<T>;
}

export const api = {
  llmStatus: () => request<LlmStatus>("/api/llm/status"),
  integrations: () => request<IntegrationStatus>("/api/system/integrations"),
  systemMetrics: () => request<SystemMetrics>("/api/system/metrics"),
  backups: () => request<{ backups: DatabaseBackup[] }>("/api/system/backups"),
  createBackup: () => request<DatabaseBackup>("/api/system/backups", { method: "POST" }),
  llmTest: () => request<LlmStatus>("/api/llm/test", { method: "POST" }),
  llmSettings: () => request<LlmSettings>("/api/llm/settings"),
  saveLlmSettings: (payload: LlmSettingsUpdate) =>
    request<{ saved: boolean; settings: LlmSettings; status: LlmStatus }>("/api/llm/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  importOpenWriteSettings: (preferences: Record<string, unknown>, includeApiKey = false) =>
    request<OpenWriteSettingsImportResult>("/api/compat/openwrite/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preferences, include_api_key: includeApiKey })
    }),
  presets: () => request<NovelPreset[]>("/api/presets"),
  preset: (id: string) => request<NovelPreset>(`/api/presets/${id}`),
  books: () => request<Book[]>("/api/books"),
  book: (id: number) =>
    request<{
      book: Book;
      chapters: Array<Record<string, unknown>>;
      characters: Array<Record<string, unknown>>;
      relations: Array<Record<string, unknown>>;
      facts: Array<Record<string, unknown>>;
      clues: Array<Record<string, unknown>>;
      style_profiles: StyleProfile[];
      analysis_runs: AnalysisRun[];
    }>(`/api/books/${id}`),
  bookAnalysisRuns: (id: number) => request<AnalysisRun[]>(`/api/books/${id}/analysis-runs`),
  bookAnalysisRun: (id: number, runId: string) => request<AnalysisRun>(`/api/books/${id}/analysis-runs/${runId}`),
  activateBookAnalysisRun: (id: number, runId: string) =>
    request<AnalysisRun>(`/api/books/${id}/analysis-runs/${runId}/activate`, { method: "POST" }),
  uploadBook: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Book>("/api/books/upload", { method: "POST", body: form });
  },
  analyzeBook: (id: number, mode = "auto", depth = "standard") =>
    request<Job>(`/api/books/${id}/analyze?mode=${mode}&depth=${depth}`, { method: "POST" }),
  searchBook: (id: number, query: string, limit = 8) =>
    request<BookSearchResult>(`/api/books/${id}/search?q=${encodeURIComponent(query)}&limit=${limit}`),
  bookGraph: (id: number) => request<LogicGraph>(`/api/books/${id}/graph`),
  bookGraphFactions: (id: number) => request<GraphFactions>(`/api/books/${id}/graph/factions`),
  bookExportUrl: (id: number) => `/api/books/${id}/export`,
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  cancelJob: (id: string) => request<Job>(`/api/jobs/${id}/cancel`, { method: "POST" }),
  retryJob: (id: string) => request<Job>(`/api/jobs/${id}/retry`, { method: "POST" }),
  fetchTrends: (source = "qidian_newsign", url = "") =>
    request<TrendSnapshot>("/api/trends/fetch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source, url: url || null })
    }),
  fetchAllTrends: (sources: string[] = []) =>
    request<{
      success: boolean;
      snapshots: Array<{ id: number; source: string; count: number; platform: string; data_kind: string }>;
      status: Array<Record<string, unknown>>;
      total_items: number;
      message: string;
    }>("/api/trends/fetch-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sources, per_source_limit: 25, include_seed_fallback: false, dynamic: true })
    }),
  seedTrends: () => request<TrendSnapshot>("/api/trends/seed", { method: "POST" }),
  trends: () => request<TrendSnapshot[]>("/api/trends"),
  trendsOverview: () => request<TrendOverview>("/api/trends/overview"),
  trend: (id: number) => request<TrendSnapshot>(`/api/trends/${id}`),
  importTrendItems: (items: TrendItem[]) =>
    request<TrendSnapshot>("/api/trends/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: "manual", items })
    }),
  importTrendCsv: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<TrendSnapshot>("/api/trends/import-csv", { method: "POST", body: form });
  },
  createProject: (payload: Partial<Project>) =>
    request<Project>("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  polishMaterial: (payload: {
    material: string;
    title_hint?: string;
    genre?: string;
    world_type?: string;
    world_map?: string;
    writing_style?: string;
    preset_id?: string;
    trend_snapshot_id?: number | null;
    style_reference_book_id?: number | null;
    target_words?: number;
    target_chapters?: number;
    chapter_count?: number;
  }) =>
    request<MaterialPolishResult>("/api/projects/material-polish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  createProjectFromMaterial: (payload: {
    material: string;
    title_hint?: string;
    trend_snapshot_id?: number | null;
    style_reference_book_id?: number | null;
    preset_id?: string;
    target_words?: number;
    target_chapters?: number;
  }) =>
    request<Project>("/api/projects/from-material", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  projects: () => request<Project[]>("/api/projects"),
  project: (id: number, chapterLimit = 80, beforeChapter?: number | null) =>
    request<ProjectDetail>(
      `/api/projects/${id}?chapter_limit=${chapterLimit}${beforeChapter ? `&before_chapter=${beforeChapter}` : ""}`
    ),
  projectChapter: (id: number, chapterNo: number) =>
    requestOptional<ProjectChapterDetail>(`/api/projects/${id}/chapters/${chapterNo}`),
  bible: (id: number, trendSnapshotId?: number, extra = "") =>
    request<Project>(`/api/projects/${id}/bible`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trend_snapshot_id: trendSnapshotId ?? null, extra_requirements: extra })
    }),
  bibleWithPreset: (id: number, trendSnapshotId?: number, extra = "", presetId = "") =>
    request<Project>(`/api/projects/${id}/bible`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trend_snapshot_id: trendSnapshotId ?? null, extra_requirements: extra, preset_id: presetId })
    }),
  chapterPlan: (id: number, chapterNo: number, userDirection = "") =>
    request<ChapterPlan>(`/api/projects/${id}/chapter-plan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chapter_no: chapterNo, user_direction: userDirection })
    }),
  updateChapterPlan: (id: number, chapterNo: number, payload: Partial<ChapterPlan>) =>
    request<ChapterPlan>(`/api/projects/${id}/chapter-plan/${chapterNo}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  draft: (id: number, chapterNo: number, rewrite = false, userDirection = "") =>
    request<Draft>(`/api/projects/${id}/draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chapter_no: chapterNo, rewrite, user_direction: userDirection })
    }),
  updateDraft: (id: number, chapterNo: number, payload: Pick<Draft, "title" | "content" | "summary">) =>
    request<Draft>(`/api/projects/${id}/draft/${chapterNo}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  continueWriting: (id: number, startChapter: number, count: number, userDirection = "") =>
    request<Draft[]>(`/api/projects/${id}/continue`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_chapter: startChapter, count, user_direction: userDirection })
    }),
  continueWritingJob: (id: number, startChapter: number, count: number, userDirection = "") =>
    request<Job>(`/api/projects/${id}/continue-job`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_chapter: startChapter, count, user_direction: userDirection })
    }),
  projectMarathon: (id: number) => requestOptional<Job>(`/api/projects/${id}/marathon-job`),
  startProjectMarathon: (id: number, payload: NovelMarathonPayload) =>
    request<Job>(`/api/projects/${id}/marathon-job`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  autoWriteJob: (payload: {
    project_id?: number | null;
    material?: string;
    title_hint?: string;
    trend_snapshot_id?: number | null;
    style_reference_book_id?: number | null;
    preset_id?: string;
    target_words?: number;
    target_chapters?: number;
    start_chapter?: number;
    count?: number;
    user_direction?: string;
  }) =>
    request<Job>("/api/projects/auto-write-job", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  memory: (id: number) => request<ProjectMemory>(`/api/projects/${id}/memory`),
  searchProject: (id: number, query: string, limit = 10, beforeChapter?: number | null) =>
    request<ProjectSearchResult>(
      `/api/projects/${id}/search?q=${encodeURIComponent(query)}&limit=${limit}${beforeChapter ? `&before_chapter=${beforeChapter}` : ""}`
    ),
  structure: (id: number) => request<{ arcs: PlotArc[]; scenes: SceneCard[] }>(`/api/projects/${id}/structure`),
  projectGraph: (id: number) => request<LogicGraph>(`/api/projects/${id}/graph`),
  projectGraphFactions: (id: number) => request<GraphFactions>(`/api/projects/${id}/graph/factions`),
  market: (id: number, trendSnapshotId?: number | null) =>
    request<MarketReference>(`/api/projects/${id}/market${trendSnapshotId ? `?trend_snapshot_id=${trendSnapshotId}` : ""}`),
  board: (id: number) => request<ProjectBoard>(`/api/projects/${id}/board`),
  characterTasks: (id: number) => request<CharacterTaskBoard>(`/api/projects/${id}/character-tasks`),
  context: (id: number, chapterNo: number, userDirection = "") =>
    request<ChapterContext>(`/api/projects/${id}/context/${chapterNo}?user_direction=${encodeURIComponent(userDirection)}`),
  exportUrl: (id: number) => `/api/projects/${id}/export`,
  quality: (id: number, chapterNo: number) =>
    request<QualityReport>(`/api/projects/${id}/quality/${chapterNo}`, { method: "POST" }),
  qualityDebt: (id: number, threshold = 70) =>
    request<QualityDebt>(`/api/projects/${id}/quality-debt?threshold=${threshold}`),
  reviseChapter: (
    id: number,
    chapterNo: number,
    payload: { target_score?: number; max_rounds?: number; user_direction?: string; force?: boolean }
  ) =>
    request<Job>(`/api/projects/${id}/chapters/${chapterNo}/revision-job`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }),
  restoreDraft: (id: number, chapterNo: number, draftId: number) =>
    request<Job>(`/api/projects/${id}/chapters/${chapterNo}/restore-job`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ draft_id: draftId })
    }),
  audit: (id: number) => request<Record<string, unknown>>(`/api/projects/${id}/audit`),
  deleteChapter: (id: number, chapterNo: number) =>
    request<Record<string, number>>(`/api/projects/${id}/chapters/${chapterNo}`, { method: "DELETE" }),
  deleteProject: (id: number) =>
    request<Record<string, number>>(`/api/projects/${id}`, { method: "DELETE" })
};
