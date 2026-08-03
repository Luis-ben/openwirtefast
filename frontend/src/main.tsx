import React, { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, useSearchParams } from "react-router-dom";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  Brain,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileUp,
  Download,
  FileText,
  Gauge,
  Home,
  LibraryBig,
  Network,
  Loader2,
  Palette,
  PenLine,
  RefreshCw,
  RotateCcw,
  Search,
  ServerCog,
  ShieldCheck,
  Sparkles,
  Target,
  Wand2,
  Workflow,
  Trash2
} from "lucide-react";
import { api } from "./api";
import type { AnalysisRun, Book, BookSearchHit, CharacterTaskBoard, ChapterContext, ChapterPlan, DatabaseBackup, Draft, GraphFactions, IntegrationStatus, Job, LlmSettings, LlmStatus, LogicGraph, MarketReference, MaterialPolishResult, NovelMarathonPayload, NovelPreset, PlotArc, Project, ProjectBoard, ProjectChapterDetail, ProjectDetail, ProjectMemory, ProjectSearchHit, QualityDebt, QualityReport, SceneCard, StyleProfile, SystemMetrics, TrendOverview, TrendSnapshot } from "./types";
import { PlatformDistributionChart, CategoryRadarChart, KeywordCloudChart, CategoryPlatformHeatmap, TrendLineChart, DistributionBarChart } from "./charts";
import { MarathonControl, formatInteger, jobStatusLabel } from "./components/JobStatus";
import { AppShell } from "./components/AppShell";
import { WorkspaceTabs } from "./components/WorkspaceTabs";
import { ObjectiveEvidence, InsufficientEvidence, buildTrendEvidence } from "./features/trends/ObjectiveEvidence";
import { parseTab, parseTheme, type Tab, type VisualTheme } from "./app/navigation";
import "./styles.css";
import "./styles/workspace.css";

const HomeDashboard = lazy(() => import("./features/home/HomeDashboard").then((module) => ({ default: module.HomeDashboard })));
const QualityPanel = lazy(() => import("./components/QualityPanel").then((module) => ({ default: module.QualityPanel })));

const themeOptions: Array<{ id: VisualTheme; label: string }> = [
  { id: "atlas", label: "纸稿" },
  { id: "nocturne", label: "夜航" }
];

const worldOptions = ["都市异能", "东方玄幻", "仙侠宗门", "悬疑诡异", "现代言情", "科幻末日", "历史权谋", "轻奇幻经营"];
const styleOptions = ["商业网文快节奏", "悬疑递进", "群像史诗", "轻松吐槽", "克制现实", "热血升级", "甜爽事业线"];

const writingWorkflowRefs = [
  { name: "Vela", point: "本地模型、RAG、世界观和情节追踪，适合隐私优先的长篇 IDE。" },
  { name: "NovelClaw", point: "动态记忆优先，适合长篇协作生成和章节连续性控制。" },
  { name: "Novellis", point: "知识图谱、系列圣经、时间线和世界构建，适合大设定项目。" },
  { name: "InkMind", point: "章节生成、改写和评估闭环，适合写作后质检迭代。" },
  { name: "WriteFast 方案", point: "多轮处理 + 记忆账本 + 可选文风 RAG，不把超长文本塞进单次模型。" }
];

function initialTheme(): VisualTheme {
  const value = new URLSearchParams(window.location.search).get("theme");
  return value === "nocturne" || value === "night" ? "nocturne" : "atlas";
}

function initialTab(): Tab {
  const value = new URLSearchParams(window.location.search).get("tab");
  return value === "books" || value === "trends" || value === "trends-overview" || value === "studio" || value === "quality" || value === "settings" ? value : "home";
}

function isPreviewMode() {
  return new URLSearchParams(window.location.search).get("preview") === "1";
}

const demoBook: Book = {
  id: 9001,
  title: "示例拆书：雾港来信",
  filename: "preview.txt",
  status: "analyzed",
  word_count: 1286000,
  chapter_count: 412,
  summary: "以悬疑探案为主线，叠加家族旧案、城市权力网络和双主角互信成长。前三卷用连续小案推进主线线索，中段揭开旧案证词矛盾，末段完成身份反转与情感回收。",
  style_profile: {
    rhythm: "短句推进动作，长句承载心理推理",
    dialogue: "对白带试探感，常用半截信息制造悬念",
    hook: "章尾保留一个事实缺口或关系误判"
  }
};

const demoTrend: TrendSnapshot = {
  id: 7001,
  source: "preview_market",
  platform: "预览平台",
  channel: "示例榜",
  data_kind: "sample",
  status: "ok",
  captured_at: "2026-06-09T11:00:00Z",
  analysis: {
    hot_genres: ["都市异能", "悬疑探案", "现言事业线"],
    reader_rewards: ["强目标", "连续反转", "人物成长", "情绪爽点"],
    chapter_pattern: "3-5章形成一个小闭环，20-30章完成一段大故事"
  },
  items: [
    { rank: 1, title: "夜航档案", author: "样例作者", category: "悬疑", heat: "热度 92", platform: "预览平台" },
    { rank: 2, title: "旧城术士", author: "样例作者", category: "都市异能", heat: "热度 88", platform: "预览平台" },
    { rank: 3, title: "她的第二身份", author: "样例作者", category: "现言", heat: "热度 85", platform: "预览平台" }
  ]
};

const demoProject: Project = {
  id: 8001,
  title: "雾港第七封信",
  genre: "悬疑探案 / 都市异能",
  audience: "喜欢强钩子、连续反转和人物成长的连载读者",
  protagonist: "林照",
  requirements: "每章先给大致剧情走向，再细化场景卡；每5章形成一个小故事闭环，每25章完成一个大故事节点。",
  taboo: "避免无铺垫反转、人物动机漂移、连续大段说明。",
  target_words: 800000,
  target_chapters: 320,
  style_reference_book_id: demoBook.id,
  bible: "主角林照拥有读取纸张残留情绪的能力，却只能读取被刻意隐藏过的信息。核心主题是记忆、证词与选择。第一卷围绕雾港连环来信展开，第二卷进入旧案证人网络，第三卷揭开主角父亲失踪真相。",
  outline: "1-25章：雾港来信案，建立能力限制和搭档关系。26-60章：码头旧案复燃，主角误判关键证人。61-100章：幕后组织浮出水面，主角发现自己的能力并非唯一。",
  status: "preview"
};

const demoPlans: ChapterPlan[] = [
  {
    id: 8101,
    project_id: demoProject.id,
    chapter_no: 1,
    title: "第七封空白信",
    arc: "第一卷：雾港来信案",
    brief: "林照在旧书店收到一封没有文字的信，读取到恐惧情绪后，发现信纸来自三年前失踪案现场。",
    detailed: "开场展示雨夜旧书店；信封出现但无人投递；林照触碰信纸读取到码头、钟声、求救三个碎片；章尾警方档案显示同款信纸只在旧案物证中出现。",
    status: "planned"
  },
  {
    id: 8102,
    project_id: demoProject.id,
    chapter_no: 2,
    title: "码头钟声",
    arc: "第一卷：雾港来信案",
    brief: "主角追查钟声来源，遇到负责旧案复核的女警沈岚，两人因证据解释不同发生冲突。",
    detailed: "林照独自去废弃码头；沈岚设伏抓线人；信纸碎片与码头钟楼编号对应；章尾钟楼里出现第二封信。",
    status: "drafted"
  }
];

const demoDrafts: Draft[] = [
  {
    id: 8201,
    project_id: demoProject.id,
    chapter_no: 1,
    title: "第七封空白信",
    content: "雨从傍晚下到深夜，雾港旧书店的铜铃只响了一次。\n\n林照抬头时，门口没有人，只有一封被雨水洇湿的白色信封贴在门缝里。信封很轻，轻得像一段被人故意剪掉的证词。\n\n他用指尖碰到纸面，耳边忽然响起一记沉闷的钟声。",
    summary: "林照收到空白信并读取到旧案情绪碎片，确认信纸与三年前失踪案有关。",
    word_count: 1180,
    version: 2
  }
];

const demoScenes: SceneCard[] = [
  { id: 8301, project_id: demoProject.id, chapter_no: 1, scene_index: 1, title: "旧书店收信", pov: "林照", location: "雾港旧书店", goal: "建立能力与异常信件", obstacle: "信件没有文字", conflict: "是否相信情绪读取", turn: "读到码头钟声", hook: "信纸属于旧案物证", status: "done" },
  { id: 8302, project_id: demoProject.id, chapter_no: 1, scene_index: 2, title: "旧案档案", pov: "林照", location: "档案室", goal: "确认信纸来源", obstacle: "档案被封存", conflict: "朋友劝他别碰旧案", turn: "编号匹配", hook: "三年前也出现过六封信", status: "done" },
  { id: 8303, project_id: demoProject.id, chapter_no: 2, scene_index: 1, title: "码头夜探", pov: "林照", location: "废弃码头", goal: "找到钟声来源", obstacle: "警方蹲守", conflict: "与沈岚互相误会", turn: "钟楼出现第二封信", hook: "信封写着主角父亲名字", status: "planned" }
];

const demoCharacters = [
  { name: "林照", role: "主角", state: "收到空白信，怀疑父亲失踪与旧案有关" },
  { name: "沈岚", role: "搭档", state: "负责旧案复核，暂不信任林照" },
  { name: "许闻舟", role: "旧案证人", state: "掌握三年前第六封信的去向" }
];

const demoRelations = [
  { source_name: "林照", relation_type: "互相试探", target_name: "沈岚" },
  { source_name: "林照", relation_type: "追查", target_name: "许闻舟" },
  { source_name: "沈岚", relation_type: "复核旧案", target_name: "许闻舟" }
];

const demoReports: QualityReport[] = [
  {
    id: 8401,
    project_id: demoProject.id,
    chapter_no: 1,
    draft_id: 8201,
    score: 88,
    report: {
      continuity: "能力限制、旧案信纸、父亲失踪三条线索一致。",
      rhythm: "开场钩子明确，章尾反转有效。",
      risks: ["沈岚登场前可增加一句警方复核背景，减少突兀感。"]
    }
  }
];

const demoArcs: PlotArc[] = [
  { id: 8501, project_id: demoProject.id, arc_type: "major", title: "雾港来信案", chapter_start: 1, chapter_end: 25, goal: "找出空白信寄件人", conflict: "警方旧案档案与主角读取结果互相矛盾", payoff: "第七封信指向父亲失踪现场", status: "active", order_index: 1 },
  { id: 8502, project_id: demoProject.id, arc_type: "small", title: "旧书店收信", chapter_start: 1, chapter_end: 5, goal: "确认信纸来源", conflict: "线索被人为抹除", payoff: "码头钟楼出现第二封信", status: "active", order_index: 2 }
];

const demoBookDetail = {
  book: demoBook,
  chapters: [
    { chapter_index: 1, title: "雾港雨夜", word_count: 3150 },
    { chapter_index: 2, title: "空白信", word_count: 3420 },
    { chapter_index: 3, title: "旧案编号", word_count: 3380 }
  ],
  characters: demoCharacters,
  relations: demoRelations,
  facts: [
    { fact_type: "设定", content: "林照只能读取被隐藏信息残留的情绪。" },
    { fact_type: "旧案", content: "三年前失踪案现场出现过六封空白信。" }
  ],
  clues: [
    { content: "第七封信为何现在出现", status: "open" },
    { content: "码头钟楼与父亲失踪的关系", status: "open" }
  ]
};

const demoGraph: LogicGraph = {
  nodes: [
    { id: "c1", label: "林照", kind: "character", meta: {} },
    { id: "c2", label: "沈岚", kind: "character", meta: {} },
    { id: "f1", label: "空白信纸", kind: "fact", meta: {} },
    { id: "clue1", label: "码头钟声", kind: "clue", meta: {} },
    { id: "arc1", label: "雾港来信案", kind: "arc", meta: {} },
    { id: "s1", label: "旧书店收信", kind: "scene", meta: {} }
  ],
  edges: [
    { source: "c1", target: "f1", label: "读取", kind: "evidence", meta: {} },
    { source: "f1", target: "arc1", label: "触发", kind: "plot", meta: {} },
    { source: "c2", target: "arc1", label: "复核", kind: "role", meta: {} }
  ],
  summary: { characters: 3, relations: 3, facts: 2, clues: 2, arcs: 2, scenes: 3 }
};

const demoBoard: ProjectBoard = {
  project_id: demoProject.id,
  project: demoProject,
  metrics: {
    draft_count: 1,
    planned_count: 2,
    scene_count: 3,
    total_words: 1180,
    target_words: demoProject.target_words,
    avg_words_per_chapter: 1180,
    latest_chapter: 1,
    next_chapter: 2,
    estimated_target_chapters: 320,
    word_completion: 0,
    chapter_completion: 1,
    open_clue_count: 2
  },
  active_arc: demoArcs[0],
  active_small_story: { ...demoArcs[1], completion: 40 },
  arcs: demoArcs,
  small_stories: [demoArcs[1]],
  next_actions: ["第2章让沈岚带出警方视角", "第5章回收信纸编号", "保留父亲名字作为卷钩子"],
  risks: ["旧案信息密度偏高", "能力规则需要持续稳定"]
};

const demoMarket: MarketReference = {
  project_id: demoProject.id,
  snapshot: { id: demoTrend.id, source: demoTrend.source, captured_at: demoTrend.captured_at, sample_size: 36 },
  trend_fit_score: 86,
  matched_signals: ["强开篇钩子", "小案套主线", "人物互信成长", "章尾反转"],
  missing_signals: ["中段情绪奖励", "副线人物高光"],
  writing_advice: ["每3章至少给一次可验证进展。", "让能力限制制造代价，而不是直接解谜。", "人物关系从互相怀疑过渡到共同保密。"],
  market_signals: demoTrend.analysis
};

const demoTasks: CharacterTaskBoard = {
  project_id: demoProject.id,
  protagonist: "林照",
  summary: { protagonist: 1, ally: 1, witness: 1 },
  next_actions: ["沈岚下一章必须提供反证", "许闻舟第4章再露面", "主角能力需要一次误读"],
  tasks: [
    { name: "林照", role: "主角", narrative_task: "用能力打开旧案入口，同时暴露能力限制。", arc_focus: "雾港来信案", motivation: "寻找父亲失踪真相", current_state: "收到第七封信", relations: demoRelations, next_use: "第2章追查钟楼", risk: "不要让能力直接替代推理。" },
    { name: "沈岚", role: "搭档", narrative_task: "代表现实证据体系，与主角的情绪读取形成张力。", arc_focus: "旧案复核", motivation: "洗清旧案执法失误", current_state: "不信任林照", relations: demoRelations, next_use: "第2章拦截主角", risk: "" },
    { name: "许闻舟", role: "证人", narrative_task: "保留旧案关键证词缺口。", arc_focus: "证人网络", motivation: "隐藏第六封信去向", current_state: "暂未正面登场", relations: demoRelations, next_use: "第4章短暂露面", risk: "过早透露会削弱悬念。" }
  ]
};

const demoMemory: ProjectMemory = {
  facts: [
    { chapter_no: 1, fact_type: "能力", content: "林照读取到码头钟声、潮湿木板、求救情绪。" },
    { chapter_no: 1, fact_type: "证据", content: "第七封信纸编号与三年前旧案物证一致。" }
  ],
  clues: [
    { introduced_chapter: 1, status: "open", content: "为什么空白信会在三年后再次出现。" },
    { introduced_chapter: 1, status: "open", content: "林照父亲名字为何出现在钟楼信封上。" }
  ],
  ledger: "第1章：空白信触发旧案，主角确认信纸来源；开放伏笔：寄信人、钟声、父亲失踪。"
};

const demoLlm: LlmStatus = {
  configured: false,
  mode: "preview",
  base_url: "",
  chat_model: "gpt-4o-mini",
  embedding_model: "text-embedding-3-small",
  allow_fake_llm: true,
  ok: true,
  message: "预览模式"
};

function App() {
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = parseTab(searchParams.get("tab"));
  const theme = parseTheme(searchParams.get("theme"));
  const previewMode = useMemo(isPreviewMode, []);
  const [books, setBooks] = useState<Book[]>([]);
  const [trends, setTrends] = useState<TrendSnapshot[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [presets, setPresets] = useState<NovelPreset[]>([]);
  const [selectedBookId, setSelectedBookId] = useState<number | null>(null);
  const [selectedTrendId, setSelectedTrendId] = useState<number | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(() => {
    const value = Number(searchParams.get("project") || 0);
    return Number.isInteger(value) && value > 0 ? value : null;
  });
  const [bookDetail, setBookDetail] = useState<Record<string, unknown> | null>(null);
  const [bookGraph, setBookGraph] = useState<LogicGraph | null>(null);
  const [trendDetail, setTrendDetail] = useState<TrendSnapshot | null>(null);
  const [projectDetail, setProjectDetail] = useState<ProjectDetail | null>(null);
  const [projectGraph, setProjectGraph] = useState<LogicGraph | null>(null);
  const [market, setMarket] = useState<MarketReference | null>(null);
  const [board, setBoard] = useState<ProjectBoard | null>(null);
  const [characterTasks, setCharacterTasks] = useState<CharacterTaskBoard | null>(null);
  const [qualityDebt, setQualityDebt] = useState<QualityDebt | null>(null);
  const [audit, setAudit] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState<string>("");
  const [job, setJob] = useState<Job | null>(null);
  const [marathonJob, setMarathonJob] = useState<Job | null>(null);
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const [trendOverview, setTrendOverview] = useState<TrendOverview | null>(null);
  const [integrations, setIntegrations] = useState<IntegrationStatus | null>(null);
  const [error, setError] = useState<string>("");
  const systemMetrics = useQuery({
    queryKey: ["system-metrics"],
    queryFn: api.systemMetrics,
    enabled: !previewMode,
    refetchInterval: 5000,
    retry: 1
  });
  const marathonJobs = useQuery({
    queryKey: ["project-marathons", projects.map((item) => item.id).join(",")],
    queryFn: async () => {
      return Promise.all(
        projects.map(async (item) => ({
          projectId: item.id,
          job: await api.projectMarathon(item.id)
        }))
      );
    },
    enabled: !previewMode && projects.length > 0,
    refetchInterval: 5000,
    retry: 0
  });

  const selectProject = (projectId: number) => {
    if (projectId !== selectedProjectId) {
      setProjectDetail(null);
      setProjectGraph(null);
      setMarket(null);
      setBoard(null);
      setCharacterTasks(null);
      setQualityDebt(null);
      setAudit(null);
      setMarathonJob(null);
    }
    setSelectedProjectId(projectId);
    const next = new URLSearchParams(searchParams);
    next.set("tab", "studio");
    next.set("project", String(projectId));
    setSearchParams(next, { replace: true });
  };
  const bookAnalysisRuns = useQuery({
    queryKey: ["book-analysis-runs", books.map((item) => `${item.id}:${item.active_analysis_run_id ?? ""}`).join(",")],
    queryFn: async () => {
      const values = await Promise.all(
        books.map(async (item) => ({
          title: item.title,
          runs: await api.bookAnalysisRuns(item.id)
        }))
      );
      return values.flatMap((item) => item.runs
        .filter((run) => run.status === "running")
        .map((run) => ({ title: item.title, run })));
    },
    enabled: !previewMode && books.length > 0,
    refetchInterval: 5000,
    retry: 0
  });

  const refresh = async () => {
    if (previewMode) {
      setBooks([demoBook]);
      setTrends([demoTrend]);
      setProjects([demoProject]);
      setPresets([]);
      setLlm(demoLlm);
      setTrendOverview(null);
      setIntegrations(null);
      setSelectedBookId(demoBook.id);
      setSelectedTrendId(demoTrend.id);
      setSelectedProjectId(demoProject.id);
      return;
    }
    const results = await Promise.allSettled([
      api.books(),
      api.trends(),
      api.projects(),
      api.presets(),
      api.llmStatus(),
      api.trendsOverview(),
      api.integrations()
    ] as const);
    const [booksResult, trendsResult, projectsResult, presetsResult, llmResult, overviewResult, integrationsResult] = results;
    if (booksResult.status === "fulfilled") {
      setBooks(booksResult.value);
      if (!selectedBookId && booksResult.value[0]) setSelectedBookId(booksResult.value[0].id);
    }
    if (trendsResult.status === "fulfilled") {
      setTrends(trendsResult.value);
      if (!selectedTrendId && trendsResult.value[0]) setSelectedTrendId(trendsResult.value[0].id);
    }
    if (projectsResult.status === "fulfilled") {
      setProjects(projectsResult.value);
      setSelectedProjectId((current) => {
        if (current && projectsResult.value.some((item) => item.id === current)) return current;
        return projectsResult.value[0]?.id ?? null;
      });
    }
    if (presetsResult.status === "fulfilled") setPresets(presetsResult.value);
    if (llmResult.status === "fulfilled") setLlm(llmResult.value);
    if (overviewResult.status === "fulfilled") setTrendOverview(overviewResult.value);
    if (integrationsResult.status === "fulfilled") setIntegrations(integrationsResult.value);
    const failures = results.filter((result) => result.status === "rejected") as PromiseRejectedResult[];
    if (failures.length === results.length) throw failures[0].reason;
    if (failures.length) setError(`部分数据源加载失败（${failures.length}/${results.length}），其余模块已正常显示。`);
  };

  useEffect(() => {
    refresh().catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (previewMode || tab !== "studio") return;
    let disposed = false;
    const syncProjects = async () => {
      try {
        const nextProjects = await api.projects();
        if (disposed) return;
        setProjects(nextProjects);
        setSelectedProjectId((current) => {
          if (current && nextProjects.some((item) => item.id === current)) return current;
          return nextProjects[0]?.id ?? null;
        });
      } catch (err) {
        if (!disposed) setError(err instanceof Error ? err.message : String(err));
      }
    };
    void syncProjects();
    const timer = window.setInterval(syncProjects, 5000);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [previewMode, tab]);

  useEffect(() => {
    if (!selectedBookId) return;
    if (previewMode) {
      setBookDetail(demoBookDetail);
      setBookGraph(demoGraph);
      return;
    }
    api.book(selectedBookId).then(setBookDetail).catch((err) => setError(err.message));
    api.bookGraph(selectedBookId).then(setBookGraph).catch(() => setBookGraph(null));
  }, [previewMode, selectedBookId, books]);

  useEffect(() => {
    if (!selectedTrendId) return;
    if (previewMode) {
      setTrendDetail(demoTrend);
      return;
    }
    api.trend(selectedTrendId).then(setTrendDetail).catch((err) => setError(err.message));
  }, [previewMode, selectedTrendId, trends]);

  useEffect(() => {
    if (!selectedProjectId) {
      setProjectDetail(null);
      return;
    }
    if (previewMode) {
      setProjectDetail({
        project: demoProject,
        plans: demoPlans,
        drafts: demoDrafts,
        reports: demoReports,
        arcs: demoArcs,
        scenes: demoScenes,
        characters: demoCharacters,
        relations: demoRelations
      });
      setProjectGraph(demoGraph);
      setMarket(demoMarket);
      setBoard(demoBoard);
      setCharacterTasks(demoTasks);
      setQualityDebt(null);
      return;
    }
    let disposed = false;
    setProjectDetail(null);
    const loadProject = async () => {
      const [detailResult, graphResult, marketResult, boardResult, tasksResult, debtResult] = await Promise.allSettled([
        api.project(selectedProjectId),
        api.projectGraph(selectedProjectId),
        api.market(selectedProjectId, selectedTrendId),
        api.board(selectedProjectId),
        api.characterTasks(selectedProjectId),
        api.qualityDebt(selectedProjectId)
      ] as const);
      if (disposed) return;
      if (detailResult.status === "fulfilled") setProjectDetail(detailResult.value);
      else setError(detailResult.reason instanceof Error ? detailResult.reason.message : String(detailResult.reason));
      setProjectGraph(graphResult.status === "fulfilled" ? graphResult.value : null);
      setMarket(marketResult.status === "fulfilled" ? marketResult.value : null);
      setBoard(boardResult.status === "fulfilled" ? boardResult.value : null);
      setCharacterTasks(tasksResult.status === "fulfilled" ? tasksResult.value : null);
      setQualityDebt(debtResult.status === "fulfilled" ? debtResult.value : null);
    };
    void loadProject();
    return () => {
      disposed = true;
    };
  }, [previewMode, selectedProjectId, selectedTrendId]);

  useEffect(() => {
    if (previewMode || !selectedProjectId) {
      setMarathonJob(null);
      return;
    }
    let disposed = false;
    const syncMarathon = async () => {
      try {
        const next = await api.projectMarathon(selectedProjectId);
        if (!disposed) setMarathonJob(next);
      } catch (err) {
        if (!disposed) setError(err instanceof Error ? err.message : String(err));
      }
    };
    void syncMarathon();
    const timer = window.setInterval(syncMarathon, 5000);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [previewMode, selectedProjectId]);

  useEffect(() => {
    if (!job || ["done", "failed", "cancelled", "interrupted"].includes(job.status)) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await api.job(job.id);
        setJob(next);
        if (next.status === "done") {
        const projectId = typeof next.result?.project === "object" && next.result.project
          ? Number((next.result.project as Record<string, unknown>).id ?? 0)
          : 0;
        if (job.job_type === "auto_write" && projectId) {
          selectProject(projectId);
        }
          await refresh();
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    }, 1200);
    return () => window.clearInterval(timer);
  }, [job]);

  useEffect(() => {
    if (!marathonJob || ["done", "failed", "cancelled", "interrupted"].includes(marathonJob.status)) return;
    const completed = Number(marathonJob.checkpoint?.completed_chapters ?? 0);
    const timer = window.setInterval(async () => {
      try {
        const next = await api.job(marathonJob.id);
        setMarathonJob(next);
        const nextCompleted = Number(next.checkpoint?.completed_chapters ?? 0);
        if (selectedProjectId && nextCompleted !== completed) {
          const [detail, nextBoard] = await Promise.all([
            api.project(selectedProjectId),
            api.board(selectedProjectId)
          ]);
          setProjectDetail(detail);
          setBoard(nextBoard);
        }
        if (next.status === "done") await refresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [marathonJob, selectedProjectId]);

  const run = async <T,>(label: string, action: () => Promise<T>, after?: (value: T) => void) => {
    setBusy(label);
    setError("");
    try {
      const value = await action();
      after?.(value);
      await refresh();
      if (selectedBookId) {
        api.bookGraph(selectedBookId).then(setBookGraph).catch(() => setBookGraph(null));
      }
      if (selectedProjectId) {
        api.projectGraph(selectedProjectId).then(setProjectGraph).catch(() => setProjectGraph(null));
        api.market(selectedProjectId, selectedTrendId).then(setMarket).catch(() => setMarket(null));
        api.board(selectedProjectId).then(setBoard).catch(() => setBoard(null));
        api.characterTasks(selectedProjectId).then(setCharacterTasks).catch(() => setCharacterTasks(null));
        api.qualityDebt(selectedProjectId).then(setQualityDebt).catch(() => setQualityDebt(null));
      }
      return value;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const loadProjectChapter = async (projectId: number, chapterNo: number): Promise<ProjectChapterDetail | null> => {
    const chapter = await api.projectChapter(projectId, chapterNo);
    if (!chapter) return null;
    setProjectDetail((current) => {
      if (!current || current.project.id !== projectId) return current;
      const plans = current.plans.filter((item) => item.chapter_no !== chapterNo);
      const drafts = current.drafts.filter((item) => item.chapter_no !== chapterNo);
      const reports = current.reports.filter((item) => item.chapter_no !== chapterNo);
      const scenes = current.scenes.filter((item) => item.chapter_no !== chapterNo);
      if (chapter.plan) plans.push(chapter.plan);
      drafts.push(...chapter.drafts);
      reports.push(...chapter.reports);
      scenes.push(...chapter.scenes);
      plans.sort((a, b) => a.chapter_no - b.chapter_no);
      drafts.sort((a, b) => a.chapter_no - b.chapter_no || a.version - b.version);
      reports.sort((a, b) => a.chapter_no - b.chapter_no || a.id - b.id);
      scenes.sort((a, b) => a.chapter_no - b.chapter_no || a.scene_index - b.scene_index);
      return { ...current, plans, drafts, reports, scenes };
    });
    return chapter;
  };

  const selectedProject = projectDetail?.project;
  const activeBook = (bookDetail?.book as Book | undefined) ?? books[0];
  const latestReports = useMemo(() => {
    const reports = projectDetail?.reports ?? [];
    return [...reports].sort((a, b) => b.id - a.id);
  }, [projectDetail]);
  const selectedAnalysisRuns = ((bookDetail?.analysis_runs ?? []) as AnalysisRun[]);
  const activeAnalysisRun = bookAnalysisRuns.data?.find((item) => item.run.status === "running")?.run
    ?? selectedAnalysisRuns.find((item) => item.status === "running");
  const taskMarathons = Array.from(new Map(
    ([marathonJob, ...(marathonJobs.data ?? []).map((item) => item.job)].filter(Boolean) as Job[]).map((item) => [item.id, item])
  ).values());
  const dashboardJobs = Array.from(new Map(
    ([job, ...taskMarathons].filter(Boolean) as Job[]).map((item) => [item.id, item])
  ).values());

  const selectTheme = (nextTheme: VisualTheme) => {
    const next = new URLSearchParams(searchParams);
    next.set("theme", nextTheme);
    setSearchParams(next, { replace: true });
  };

  const selectTab = (nextTab: Tab) => {
    const next = new URLSearchParams(searchParams);
    next.set("tab", nextTab);
    setSearchParams(next, { replace: true });
  };

  return (
    <AppShell
      tab={tab}
      theme={theme}
      llm={llm}
      busy={busy}
      error={error}
      metrics={systemMetrics.data}
      jobs={[
        ...(job ? [{
          job,
          onCancel: () => { void run("取消任务", () => api.cancelJob(job.id), setJob); },
          onRetry: () => { void run("重试任务", () => api.retryJob(job.id), setJob); }
        }] : []),
        ...(marathonJob && marathonJob.id !== job?.id ? [{
          job: marathonJob,
          title: projects.find((item) => item.id === selectedProjectId)?.title,
          onCancel: () => { void run("取消长篇任务", () => api.cancelJob(marathonJob.id), setMarathonJob); },
          onRetry: () => { void run("重试长篇任务", () => api.retryJob(marathonJob.id), setMarathonJob); }
        }] : []),
        ...(marathonJobs.data ?? [])
          .filter((item) => item.job && item.job.id !== marathonJob?.id && item.job.id !== job?.id)
          .map((item) => ({
            job: item.job as Job,
            title: projects.find((project) => project.id === item.projectId)?.title,
            onCancel: () => { void run("取消长篇任务", () => api.cancelJob((item.job as Job).id)); },
            onRetry: () => { void run("重试长篇任务", () => api.retryJob((item.job as Job).id)); }
          }))
      ]}
      analyses={bookAnalysisRuns.data ?? (activeAnalysisRun && activeBook ? [{ run: activeAnalysisRun, title: activeBook.title }] : [])}
      onNavigate={selectTab}
      onThemeChange={selectTheme}
      onRefresh={() => { void run("刷新数据", refresh); }}
      onTestLlm={() => { void run("测试模型连接", api.llmTest, setLlm); }}
    >
      <Suspense fallback={<div className="pageLoading"><Loader2 className="spin" size={18} /><span>正在加载工作区</span></div>}>

        {tab === "home" && (
          <HomeDashboard
            books={books}
            trends={trends}
            projects={projects}
            project={selectedProject}
            board={board}
            market={market}
            llm={llm}
            reports={latestReports}
            qualityDebt={qualityDebt}
            trendOverview={trendOverview}
            jobs={dashboardJobs}
            analysisRun={activeAnalysisRun}
            metrics={systemMetrics.data}
            onOpen={selectTab}
          />
        )}

        {tab === "books" && (
          <BooksPanel
            books={books}
            selectedBookId={selectedBookId}
            setSelectedBookId={setSelectedBookId}
            detail={bookDetail}
            graph={bookGraph}
            onUpload={(file) => run("上传并切分", () => api.uploadBook(file), (book) => setSelectedBookId(book.id))}
            onAnalyze={(id, mode, depth) => run("启动拆书", () => api.analyzeBook(id, mode, depth), setJob)}
            onActivateRun={(id, runId) => run("切换分析版本", () => api.activateBookAnalysisRun(id, runId))}
            onSearch={(id, query) => run("检索知识库", () => api.searchBook(id, query))}
            onExport={(id) => window.open(api.bookExportUrl(id), "_blank")}
          />
        )}

        {tab === "trends" && (
          <TrendsPanel
            trends={trends}
            selectedTrendId={selectedTrendId}
            setSelectedTrendId={setSelectedTrendId}
            detail={trendDetail}
            onFetch={(source, url) => run("抓取榜单元数据", () => api.fetchTrends(source, url), (snapshot) => setSelectedTrendId(snapshot.id))}
            onFetchAll={() => run("抓取全部平台", api.fetchAllTrends, (result) => result.snapshots[0] && setSelectedTrendId(result.snapshots[0].id))}
            onSeed={() => run("导入趋势样本", api.seedTrends, (snapshot) => setSelectedTrendId(snapshot.id))}
            onCsv={(file) => run("导入 CSV", () => api.importTrendCsv(file), (snapshot) => setSelectedTrendId(snapshot.id))}
          />
        )}

        {tab === "trends-overview" && (
          <TrendsOverviewPanel trends={trends} overview={trendOverview} />
        )}

        {tab === "studio" && (
          <StudioPanel
            books={books}
            trends={trends}
            presets={presets}
            projects={projects}
            selectedProjectId={selectedProjectId}
            setSelectedProjectId={selectProject}
            projectJobs={marathonJobs.data ?? []}
            defaultModel={llm?.chat_model ?? "默认模型"}
            detail={projectDetail}
            graph={projectGraph}
            market={market}
            board={board}
            characterTasks={characterTasks}
            qualityDebt={qualityDebt}
            marathonJob={marathonJob}
            onLoadChapter={loadProjectChapter}
            onCreate={(payload) => run("创建项目", () => api.createProject(payload), (project) => selectProject(project.id))}
            onPolishMaterial={(payload) => run("优化扩展素材", () => api.polishMaterial(payload))}
            onMaterialPlan={(payload) =>
              run("素材规划项目", () => api.createProjectFromMaterial(payload), (project) => selectProject(project.id))
            }
            onBible={(projectId, trendId, extra, presetId) =>
              run("生成创作圣经", () => api.bibleWithPreset(projectId, trendId || undefined, extra, presetId), (project) => selectProject(project.id))
            }
            onPlan={(projectId, chapterNo, direction) =>
              run("生成章纲", () => api.chapterPlan(projectId, chapterNo, direction), () => api.project(projectId).then(setProjectDetail))
            }
            onSavePlan={(projectId, chapterNo, payload) =>
              run("保存章纲", () => api.updateChapterPlan(projectId, chapterNo, payload), () => api.project(projectId).then(setProjectDetail))
            }
            onDraft={(projectId, chapterNo, rewrite, direction) =>
              run("生成正文", () => api.draft(projectId, chapterNo, rewrite, direction), () => api.project(projectId).then(setProjectDetail))
            }
            onSaveDraft={(projectId, chapterNo, payload) =>
              run("保存正文", () => api.updateDraft(projectId, chapterNo, payload), () => api.project(projectId).then(setProjectDetail))
            }
            onRevise={(projectId, chapterNo, targetScore, maxRounds, instructions) =>
              run(
                "启动章节质量修订",
                () => api.reviseChapter(projectId, chapterNo, {
                  target_score: targetScore,
                  max_rounds: maxRounds,
                  user_direction: instructions
                }),
                setJob
              )
            }
            onRestore={(projectId, chapterNo, draftId) =>
              run("恢复历史版本", () => api.restoreDraft(projectId, chapterNo, draftId), setJob)
            }
            onContinue={(projectId, startChapter, count, direction) =>
              run("启动连续写作", () => api.continueWritingJob(projectId, startChapter, count, direction), setJob)
            }
            onAutoWrite={(payload) =>
              run("启动一键自动写作", () => api.autoWriteJob(payload), setJob)
            }
            onStartMarathon={(projectId, payload) =>
              run("启动长篇马拉松", () => api.startProjectMarathon(projectId, payload), setMarathonJob)
            }
            onCancelMarathon={(jobId) =>
              run("取消长篇任务", () => api.cancelJob(jobId), setMarathonJob)
            }
            onRetryMarathon={(jobId) =>
              run("重试长篇任务", () => api.retryJob(jobId), setMarathonJob)
            }
            onDelete={(projectId, chapterNo) =>
              run("删除章节", () => api.deleteChapter(projectId, chapterNo), () => api.project(projectId).then(setProjectDetail))
            }
            onContext={(projectId, chapterNo, direction) =>
              run("生成上下文包", () => api.context(projectId, chapterNo, direction))
            }
            onProjectSearch={(projectId, query, beforeChapter) =>
              run("检索项目记忆", () => api.searchProject(projectId, query, 10, beforeChapter))
            }
            onDeleteProject={(projectId) =>
              run("删除项目", () => api.deleteProject(projectId), () => {
                setSelectedProjectId(null);
                setProjectDetail(null);
              })
            }
            onExport={(projectId) => {
              window.open(api.exportUrl(projectId), "_blank");
            }}
          />
        )}

        {tab === "quality" && (
          <QualityPanel
            project={selectedProject}
            reports={latestReports}
            drafts={projectDetail?.drafts ?? []}
            debt={qualityDebt}
            audit={audit}
            onAudit={() =>
              selectedProjectId
                ? run("全局连续性审计", () => api.audit(selectedProjectId), setAudit)
                : Promise.resolve(undefined)
            }
            onQuality={(chapterNo) =>
              selectedProjectId
                ? run("重新质检", () => api.quality(selectedProjectId, chapterNo), () => api.project(selectedProjectId).then(setProjectDetail))
                : Promise.resolve(undefined)
            }
            onRevise={(chapterNo) =>
              selectedProjectId
                ? run(
                    "启动章节质量修订",
                    () => api.reviseChapter(selectedProjectId, chapterNo, { target_score: 78, max_rounds: 1 }),
                    setJob
                  )
                : Promise.resolve(undefined)
            }
          />
        )}

        {tab === "settings" && (
          <ApiSettingsPanel
            status={llm}
            integrations={integrations}
            onSaved={(nextStatus) => {
              setLlm(nextStatus);
              refresh().catch((err) => setError(err.message));
            }}
          />
        )}
      </Suspense>
    </AppShell>
  );
}

function ThemePicker({ theme, onChange }: { theme: VisualTheme; onChange: (theme: VisualTheme) => void }) {
  return (
    <div className="themePicker" aria-label="界面方案">
      <Palette size={16} />
      {themeOptions.map((option) => (
        <button
          key={option.id}
          className={theme === option.id ? "themeChoice active" : "themeChoice"}
          onClick={() => onChange(option.id)}
          type="button"
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

function HomePanel({
  books,
  trends,
  projects,
  project,
  book,
  board,
  market,
  llm,
  reports,
  onOpen
}: {
  books: Book[];
  trends: TrendSnapshot[];
  projects: Project[];
  project?: Project;
  book?: Book;
  board: ProjectBoard | null;
  market: MarketReference | null;
  llm: LlmStatus | null;
  reports: QualityReport[];
  onOpen: (tab: Tab) => void;
}) {
  const nextChapter = board?.metrics.next_chapter ?? 1;
  const latestScore = reports[0]?.score ?? 0;
  const targetWords = project?.target_words || board?.metrics.target_words || 0;
  const writtenWords = board?.metrics.total_words ?? 0;
  const wordPercent = targetWords ? Math.min(100, Math.round((writtenWords / targetWords) * 100)) : 0;

  return (
    <section className="homeGrid">
      <div className="commandDeck">
        <div className="deckCopy">
          <span className="eyebrow">WriteFast / AI Novel Command Center</span>
          <h2>从拆书、趋势到连续写作，一屏掌控长篇小说生产线。</h2>
          <p>
            把授权文本拆成文风样本和剧情记忆，把榜单信号变成创作策略，再用章节规划、上下文包和 AI 质检稳住长篇连载。
          </p>
          <div className="deckActions">
            <button className="primary" onClick={() => onOpen("studio")}>
              <Wand2 size={17} /> 进入创作室
            </button>
            <button className="secondary" onClick={() => onOpen("books")}>
              <LibraryBig size={17} /> 上传拆书
            </button>
          </div>
        </div>
        <div className="deckVisual" aria-hidden="true">
          <div className="orbitCore">
            <Sparkles size={30} />
            <strong>XI</strong>
          </div>
          <span className="orbitNode nodeA"><BookOpen size={16} /> 拆书</span>
          <span className="orbitNode nodeB"><BarChart3 size={16} /> 趋势</span>
          <span className="orbitNode nodeC"><PenLine size={16} /> 写作</span>
          <span className="orbitNode nodeD"><ShieldCheck size={16} /> 质检</span>
        </div>
      </div>

      <div className="homeStats">
        <HomeStat icon={<LibraryBig size={18} />} label="拆书资产" value={`${books.length}`} hint={book ? `${book.chapter_count}章 · ${book.word_count}字` : "等待上传授权文本"} />
        <HomeStat icon={<Target size={18} />} label="趋势样本" value={`${trends.length}`} hint={market ? `贴合度 ${market.trend_fit_score}分` : "可导入榜单或CSV"} />
        <HomeStat icon={<Workflow size={18} />} label="写作项目" value={`${projects.length}`} hint={project ? project.title : "创建项目后进入流水线"} />
        <HomeStat icon={<Gauge size={18} />} label="AI质检" value={latestScore ? `${latestScore}` : "--"} hint={latestScore ? "最近章节评分" : "生成正文后出现"} />
      </div>

      <div className="homeMain">
        <section className="missionPanel">
          <div className="sectionHead">
            <div>
              <span className="eyebrow">Current Mission</span>
              <h3>{project?.title ?? "还没有选中项目"}</h3>
            </div>
            <button className="secondary" onClick={() => onOpen("studio")}>打开</button>
          </div>
          <div className="missionBody">
            <div className="missionRing" style={{ "--progress": `${wordPercent}%` } as React.CSSProperties}>
              <strong>{wordPercent}%</strong>
              <span>字数进度</span>
            </div>
            <div className="missionText">
              <p>{project?.outline || "创建项目后，这里会显示全书大纲、下一章、开放伏笔和近期风险。"}</p>
              <div className="missionMeta">
                <span>下一章：第{nextChapter}章</span>
                <span>开放伏笔：{board?.metrics.open_clue_count ?? 0}</span>
                <span>草稿：{board?.metrics.draft_count ?? 0}/{board?.metrics.estimated_target_chapters ?? "--"}章</span>
              </div>
            </div>
          </div>
        </section>

        <section className="pipelinePanel">
          <div className="sectionHead">
            <div>
              <span className="eyebrow">Pipeline</span>
              <h3>小说生成流水线</h3>
            </div>
          </div>
          <div className="pipelineSteps">
            <PipelineStep icon={<FileText size={17} />} title="拆书样本" text="提炼文风、人物、事实、伏笔" active={!!book} />
            <PipelineStep icon={<BarChart3 size={17} />} title="趋势策略" text="题材卖点、读者奖励、节奏建议" active={!!market} />
            <PipelineStep icon={<Network size={17} />} title="全局记忆" text="故事线、场景卡、人物任务" active={!!board} />
            <PipelineStep icon={<Bot size={17} />} title="自动写作" text="章纲、细纲、正文、连续质检" active={!!project} />
          </div>
        </section>
      </div>

      <aside className="insightRail">
        <section className="engineCard">
          <div className="sectionHead compact">
            <h3>AI 引擎</h3>
            <span>{llm?.mode === "api" ? "ONLINE" : "DEMO"}</span>
          </div>
          <strong>{llm?.chat_model ?? "未连接"}</strong>
          <p>{llm?.message || (llm?.configured ? "模型连接已配置。" : "当前可用演示模式，适合先试流程。")}</p>
        </section>
        <section className="nextPanel">
          <div className="sectionHead compact">
            <h3>下一步动作</h3>
          </div>
          <div className="nextList">
            {(board?.next_actions.length ? board.next_actions : ["上传授权文本生成文风样本", "导入榜单趋势快照", "创建项目并生成创作圣经"]).slice(0, 4).map((item, index) => (
              <button key={index} onClick={() => onOpen(index === 0 ? "books" : "studio")}>
                <span>{index + 1}</span>
                {item}
              </button>
            ))}
          </div>
        </section>
      </aside>
    </section>
  );
}

function HomeStat({ icon, label, value, hint }: { icon: React.ReactNode; label: string; value: string; hint: string }) {
  return (
    <article className="homeStat">
      <span>{icon}</span>
      <div>
        <small>{label}</small>
        <strong>{value}</strong>
        <em>{hint}</em>
      </div>
    </article>
  );
}

function PipelineStep({ icon, title, text, active }: { icon: React.ReactNode; title: string; text: string; active: boolean }) {
  return (
    <article className={active ? "pipelineStep active" : "pipelineStep"}>
      <span>{icon}</span>
      <div>
        <strong>{title}</strong>
        <p>{text}</p>
      </div>
    </article>
  );
}

function TabButton({ active, icon, label, onClick }: { active: boolean; icon: React.ReactNode; label: string; onClick: () => void }) {
  return (
    <button className={active ? "nav active" : "nav"} onClick={onClick}>
      {icon}
      {label}
    </button>
  );
}

function LlmBadge({ status, onTest }: { status: LlmStatus; onTest: () => void }) {
  return (
    <button className={status.mode === "api" ? "llmBadge api" : "llmBadge"} onClick={onTest} title="测试模型连接">
      <ServerCog size={16} />
      <span>{status.mode === "api" ? "API模型" : "演示模式"}</span>
      <small>{status.chat_model}</small>
      {status.message && <small>{status.message}</small>}
    </button>
  );
}

const providerPresets = [
  {
    name: "DeepSeek",
    baseUrl: "https://api.deepseek.com/v1",
    chatModel: "deepseek-chat",
    embeddingModel: "text-embedding-3-small",
    note: "适合低成本多轮深拆；embedding 可先保留默认或换成你的兼容向量模型。"
  },
  {
    name: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    chatModel: "gpt-4o-mini",
    embeddingModel: "text-embedding-3-small",
    note: "兼容性最好，适合稳定测试和长文本总审。"
  },
  {
    name: "Kimi/Moonshot",
    baseUrl: "https://api.moonshot.cn/v1",
    chatModel: "moonshot-v1-128k",
    embeddingModel: "text-embedding-3-small",
    note: "长上下文友好；确认你的账号模型名后可微调。"
  }
];

function ApiSettingsPanel({
  status,
  integrations,
  onSaved
}: {
  status: LlmStatus | null;
  integrations: IntegrationStatus | null;
  onSaved: (status: LlmStatus) => void;
}) {
  const [settings, setSettings] = useState<LlmSettings | null>(null);
  const [baseUrl, setBaseUrl] = useState("");
  const [wireApi, setWireApi] = useState("auto");
  const [authMode, setAuthMode] = useState("bearer");
  const [jsonMode, setJsonMode] = useState("auto");
  const [reasoningEffort, setReasoningEffort] = useState("");
  const [temperature, setTemperature] = useState("0.7");
  const [contextLimit, setContextLimit] = useState("200000");
  const [reservedOutputTokens, setReservedOutputTokens] = useState("16000");
  const [autoClearContext, setAutoClearContext] = useState(true);
  const [useAnthropicFormat, setUseAnthropicFormat] = useState(false);
  const [systemPrompt, setSystemPrompt] = useState("");
  const [openWritePreferences, setOpenWritePreferences] = useState("");
  const [importApiKey, setImportApiKey] = useState(false);
  const [importingPreferences, setImportingPreferences] = useState(false);
  const [requestTimeout, setRequestTimeout] = useState("240");
  const [maxOutputTokens, setMaxOutputTokens] = useState("4096");
  const [maxConcurrency, setMaxConcurrency] = useState("1");
  const [apiKey, setApiKey] = useState("");
  const [chatModel, setChatModel] = useState("");
  const [embeddingModel, setEmbeddingModel] = useState("");
  const [embeddingBackend, setEmbeddingBackend] = useState("auto");
  const [embeddingModelPath, setEmbeddingModelPath] = useState("BAAI/bge-m3");
  const [allowFake, setAllowFake] = useState(true);
  const [aiFinalReport, setAiFinalReport] = useState(true);
  const [aiQualityCheck, setAiQualityCheck] = useState(true);
  const [clearKey, setClearKey] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [message, setMessage] = useState("");
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [backups, setBackups] = useState<DatabaseBackup[]>([]);

  const applySettings = (next: LlmSettings) => {
    setSettings(next);
    setBaseUrl(next.openai_base_url);
    setWireApi(next.wire_api || "auto");
    setAuthMode(next.auth_mode || "bearer");
    setJsonMode(next.llm_json_mode || "auto");
    setReasoningEffort(next.llm_reasoning_effort || "");
    setTemperature(String(next.llm_temperature ?? 0.7));
    setContextLimit(String(next.model_context_limit ?? 200000));
    setReservedOutputTokens(String(next.reserved_output_tokens ?? 16000));
    setAutoClearContext(next.auto_clear_context !== false);
    setUseAnthropicFormat(next.use_anthropic_format === true);
    setSystemPrompt(next.system_prompt || "");
    setRequestTimeout(String(next.llm_request_timeout_seconds || 240));
    setMaxOutputTokens(String(next.llm_max_output_tokens || 4096));
    setMaxConcurrency(String(next.llm_max_concurrency || 1));
    setChatModel(next.chat_model);
    setEmbeddingModel(next.embedding_model);
    setEmbeddingBackend(next.embedding_backend || "auto");
    setEmbeddingModelPath(next.embedding_model_path || "BAAI/bge-m3");
    setAllowFake(next.allow_fake_llm);
    setAiFinalReport(next.book_analysis_ai_final_report !== false);
    setAiQualityCheck(next.writer_ai_quality_check !== false);
    setApiKey("");
    setClearKey(false);
  };

  const loadSettings = async () => {
    const next = await api.llmSettings();
    applySettings(next);
  };

  useEffect(() => {
    loadSettings().catch((error) => setMessage(error instanceof Error ? error.message : String(error)));
    const loadOperations = () => {
      api.systemMetrics().then(setMetrics).catch(() => undefined);
      api.backups().then((result) => setBackups(result.backups)).catch(() => undefined);
    };
    loadOperations();
    const timer = window.setInterval(loadOperations, 3000);
    return () => window.clearInterval(timer);
  }, []);

  const createBackup = async () => {
    setSaving(true);
    try {
      const result = await api.createBackup();
      setMessage(result.message || "数据库备份完成。");
      const next = await api.backups();
      setBackups(next.backups);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  };

  const applyPreset = (preset: typeof providerPresets[number]) => {
    setBaseUrl(preset.baseUrl);
    setChatModel(preset.chatModel);
    setEmbeddingModel(preset.embeddingModel);
    setMessage(preset.note);
  };

  const save = async () => {
    setSaving(true);
    setMessage("");
    try {
      const normalizedContextLimit = Math.max(4096, Math.min(2_000_000, Number(contextLimit) || 200000));
      const normalizedReservedOutputTokens = Math.max(
        256,
        Math.min(Math.max(256, normalizedContextLimit - 2224), Number(reservedOutputTokens) || 16000)
      );
      const parsedTemperature = Number(temperature);
      const normalizedTemperature = Number.isFinite(parsedTemperature)
        ? Math.max(0, Math.min(2, parsedTemperature))
        : 0.7;
      const result = await api.saveLlmSettings({
        openai_base_url: baseUrl.trim(),
        wire_api: wireApi,
        auth_mode: authMode,
        llm_json_mode: jsonMode,
        llm_reasoning_effort: reasoningEffort,
        llm_request_timeout_seconds: Math.max(30, Number(requestTimeout) || 240),
        llm_max_output_tokens: Math.max(256, Number(maxOutputTokens) || 4096),
        llm_max_concurrency: Math.max(1, Math.min(16, Number(maxConcurrency) || 1)),
        llm_temperature: normalizedTemperature,
        model_context_limit: normalizedContextLimit,
        reserved_output_tokens: normalizedReservedOutputTokens,
        auto_clear_context: autoClearContext,
        use_anthropic_format: useAnthropicFormat,
        system_prompt: systemPrompt,
        openai_api_key: apiKey.trim(),
        chat_model: chatModel.trim(),
        embedding_model: embeddingModel.trim(),
        embedding_backend: embeddingBackend,
        embedding_model_path: embeddingModelPath.trim(),
        allow_fake_llm: allowFake,
        book_analysis_ai_final_report: aiFinalReport,
        writer_ai_quality_check: aiQualityCheck,
        clear_api_key: clearKey
      });
      applySettings(result.settings);
      onSaved(result.status);
      setMessage("API 配置已保存。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  };

  const importOpenWritePreferences = async () => {
    setImportingPreferences(true);
    setMessage("");
    try {
      const parsed: unknown = JSON.parse(openWritePreferences);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
        throw new Error("偏好设置必须是 JSON 对象。");
      }
      const preferences = { ...(parsed as Record<string, unknown>) };
      const nested = preferences.preferences;
      const topLevelHasApiKey = Object.prototype.hasOwnProperty.call(preferences, "flutter.api_key");
      const nestedHasApiKey = nested && !Array.isArray(nested) && typeof nested === "object"
        ? Object.prototype.hasOwnProperty.call(nested, "flutter.api_key")
        : false;
      const apiKeyWasOmitted = !importApiKey && (topLevelHasApiKey || nestedHasApiKey);
      if (!importApiKey) {
        delete preferences["flutter.api_key"];
        if (nested && !Array.isArray(nested) && typeof nested === "object") {
          const cleanedNested = { ...(nested as Record<string, unknown>) };
          delete cleanedNested["flutter.api_key"];
          preferences.preferences = cleanedNested;
        }
      }
      const result = await api.importOpenWriteSettings(preferences, importApiKey);
      setSettings(result.settings);
      onSaved(result.status);
      await loadSettings();
      setOpenWritePreferences("");
      setImportApiKey(false);
      const apiKeySkipped = apiKeyWasOmitted || result.sensitive_skipped.includes("flutter.api_key");
      setMessage(`已导入 ${result.imported_keys.length} 项设置${apiKeySkipped ? "，API Key 未导入" : ""}。`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setImportingPreferences(false);
    }
  };

  const test = async () => {
    setTesting(true);
    setMessage("");
    try {
      const result = await api.llmTest();
      onSaved(result);
      setMessage(`${result.ok ? "连接成功" : "连接失败"}：${result.message || result.mode}`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setTesting(false);
    }
  };

  return (
    <section className="grid two">
      <div className="panel">
        <div className="panelHead">
          <h2>API配置</h2>
          <span className={status?.mode === "api" ? "pill ok" : "pill"}>{status?.mode === "api" ? "已接入API" : "演示模式"}</span>
        </div>
        <div className="apiStatusGrid">
          <div>
            <span>当前模型</span>
            <strong>{status?.chat_model || "--"}</strong>
          </div>
          <div>
            <span>接口地址</span>
            <strong>{status?.base_url || "--"}</strong>
          </div>
          <div>
            <span>Key</span>
            <strong>{settings?.has_api_key ? "已配置" : "未配置"}</strong>
          </div>
          <div>
            <span>兜底演示</span>
            <strong>{allowFake ? "开启" : "关闭"}</strong>
          </div>
          <div>
            <span>向量后端</span>
            <strong>{status?.embedding_backend || embeddingBackend}</strong>
          </div>
          <div>
            <span>请求协议</span>
            <strong>{status?.wire_api || wireApi}</strong>
          </div>
          <div>
            <span>进程启动后请求</span>
            <strong>{metrics?.provider.request_count ?? status?.provider_metrics?.request_count ?? 0}</strong>
          </div>
          <div>
            <span>非2xx响应</span>
            <strong>{metrics?.provider.failure_count ?? status?.provider_metrics?.failure_count ?? 0}</strong>
          </div>
          <div>
            <span>本进程成功率</span>
            <strong>{providerSuccessRate(metrics, status)}%</strong>
          </div>
          <div>
            <span>平均延迟</span>
            <strong>{Math.round(metrics?.provider.average_latency_ms ?? status?.provider_metrics?.average_latency_ms ?? 0)} ms</strong>
          </div>
          <div>
            <span>最近状态</span>
            <strong>{metrics?.provider.last_request?.status ?? status?.provider_metrics?.last_request?.status ?? "--"}</strong>
          </div>
          <div>
            <span>最近模型请求</span>
            <strong>{formatProviderRequestTime(metrics, status)}</strong>
          </div>
          <div>
            <span>已报告 Token</span>
            <strong>{formatInteger(metrics?.provider.total_tokens ?? status?.provider_metrics?.total_tokens ?? 0)}</strong>
          </div>
          <div>
            <span>输入 / 输出</span>
            <strong>
              {formatInteger(metrics?.provider.input_tokens ?? status?.provider_metrics?.input_tokens ?? 0)} / {formatInteger(metrics?.provider.output_tokens ?? status?.provider_metrics?.output_tokens ?? 0)}
            </strong>
          </div>
          <div>
            <span>趋势后台</span>
            <strong>{metrics?.maintenance.workers_running ? "运行中" : "未启动"}</strong>
          </div>
          <div>
            <span>最近备份</span>
            <strong>{backups[0] ? formatBytes(backups[0].size_bytes) : "--"}</strong>
          </div>
        </div>
        <div className="actions operationActions">
          <button className="secondary" onClick={createBackup} disabled={saving} title="创建数据库在线备份">
            <Download size={16} /> 立即备份
          </button>
          <span className="muted">
            API {metrics?.api.request_count ?? 0} 次 · 5xx {metrics?.api.server_error_count ?? 0} 次
          </span>
        </div>
        {integrations && (
          <div className="integrationGrid">
            {integrations.integrations.map((item) => (
              <div className={`integrationItem ${item.active ? "active" : ""}`} key={item.id}>
                <span className="integrationDot" />
                <div>
                  <strong>{item.name}</strong>
                  <small>{item.role} · {item.active ? "已启用" : item.available ? "可用" : "未安装"}</small>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="providerGrid">
          {providerPresets.map((preset) => (
            <button key={preset.name} className="providerCard" onClick={() => applyPreset(preset)} type="button">
              <strong>{preset.name}</strong>
              <span>{preset.chatModel}</span>
              <small>{preset.baseUrl}</small>
            </button>
          ))}
        </div>
      </div>

      <div className="panel wide">
        <div className="panelHead">
          <h2>连接参数</h2>
          <div className="actions">
            <button className="secondary" onClick={() => loadSettings()} disabled={saving || testing}>
              <RefreshCw size={16} /> 读取
            </button>
            <button className="secondary" onClick={test} disabled={saving || testing}>
              {testing ? <Loader2 className="spin" size={16} /> : <ServerCog size={16} />} 测试
            </button>
            <button className="primary" onClick={save} disabled={saving || testing || !baseUrl.trim() || !chatModel.trim()}>
              {saving ? <Loader2 className="spin" size={16} /> : <CheckCircle2 size={16} />} 保存
            </button>
          </div>
        </div>
        <WorkspaceTabs
          label="API 配置分组"
          defaultValue="provider"
          tabs={[
            {
              value: "provider",
              label: "服务商与协议",
              content: <div className="settingsForm settingsGroup">
                <FormInput label="Base URL" value={baseUrl} onChange={setBaseUrl} />
                <FormInput label="Chat Model" value={chatModel} onChange={setChatModel} />
                <label className="field">
                  <span>Wire API</span>
                  <select value={wireApi} onChange={(event) => setWireApi(event.target.value)}>
                    <option value="auto">自动兼容</option>
                    <option value="responses">Responses API</option>
                    <option value="chat_completions">Chat Completions</option>
                  </select>
                </label>
                <label className="field">
                  <span>认证方式</span>
                  <select value={authMode} onChange={(event) => setAuthMode(event.target.value)}>
                    <option value="bearer">Authorization Bearer</option>
                    <option value="api_key">api-key Header</option>
                    <option value="x_api_key">x-api-key Header</option>
                    <option value="both">同时发送</option>
                    <option value="none">无需认证（本地模型）</option>
                  </select>
                </label>
                <label className="field settingsKeyField">
                  <span>API Key</span>
                  <input
                    type="password"
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    placeholder={settings?.has_api_key ? "已配置，留空表示保持不变" : "输入 API Key"}
                    autoComplete="new-password"
                  />
                  <small>{settings?.has_api_key ? "已配置" : "未配置"}</small>
                </label>
              </div>
            },
            {
              value: "generation",
              label: "生成参数",
              content: <div className="settingsForm settingsGroup">
                <label className="field">
                  <span>JSON 模式</span>
                  <select value={jsonMode} onChange={(event) => setJsonMode(event.target.value)}>
                    <option value="auto">自动降级</option>
                    <option value="native">原生 response_format</option>
                    <option value="prompt">仅提示词约束</option>
                  </select>
                </label>
                <label className="field">
                  <span>推理强度</span>
                  <select value={reasoningEffort} onChange={(event) => setReasoningEffort(event.target.value)}>
                    <option value="">服务商默认</option>
                    <option value="minimal">Minimal</option>
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </label>
                <FormInput label="请求超时（秒）" value={requestTimeout} onChange={setRequestTimeout} />
                <FormInput label="单轮最大输出 Token" value={maxOutputTokens} onChange={setMaxOutputTokens} />
                <FormInput label="API 并发请求数" value={maxConcurrency} onChange={setMaxConcurrency} />
                <FormInput label="温度（0-2）" value={temperature} onChange={setTemperature} />
                <FormInput label="模型上下文窗口（Token）" value={contextLimit} onChange={setContextLimit} />
                <FormInput label="预留输出 Token" value={reservedOutputTokens} onChange={setReservedOutputTokens} />
                <FormArea label="全局系统提示词" value={systemPrompt} onChange={setSystemPrompt} />
                <div className="toggleRows settingsToggles">
                  <label><input type="checkbox" checked={autoClearContext} onChange={(event) => setAutoClearContext(event.target.checked)} />上下文不足时自动压缩</label>
                  <label><input type="checkbox" checked={useAnthropicFormat} onChange={(event) => setUseAnthropicFormat(event.target.checked)} />使用 Anthropic Messages 协议</label>
                  <label><input type="checkbox" checked={aiFinalReport} onChange={(event) => setAiFinalReport(event.target.checked)} />全书末级报告使用 AI</label>
                  <label><input type="checkbox" checked={aiQualityCheck} onChange={(event) => setAiQualityCheck(event.target.checked)} />章节质检使用 AI</label>
                </div>
              </div>
            },
            {
              value: "embedding",
              label: "向量检索",
              content: <div className="settingsForm settingsGroup">
                <FormInput label="Embedding Model" value={embeddingModel} onChange={setEmbeddingModel} />
                <label className="field">
                  <span>Embedding Backend</span>
                  <select value={embeddingBackend} onChange={(event) => setEmbeddingBackend(event.target.value)}>
                    <option value="auto">自动选择</option>
                    <option value="openai">OpenAI 兼容 API</option>
                    <option value="bge_m3">本地 BGE-M3</option>
                    <option value="hash_ngram">本地词法兜底</option>
                  </select>
                </label>
                <FormInput label="本地向量模型路径" value={embeddingModelPath} onChange={setEmbeddingModelPath} />
                <div className="settingsInfoBand">
                  <span>当前后端</span><strong>{status?.embedding_backend || embeddingBackend}</strong>
                  <span>语义向量</span><strong>{status?.semantic_embeddings ? "已启用" : "词法兜底"}</strong>
                </div>
              </div>
            },
            {
              value: "operations",
              label: "安全与运维",
              content: <div className="settingsOperations">
                <div className="toggleRows settingsToggles">
                  <label><input type="checkbox" checked={allowFake} onChange={(event) => setAllowFake(event.target.checked)} />模型失败时允许本地演示兜底</label>
                  <label><input type="checkbox" checked={clearKey} onChange={(event) => setClearKey(event.target.checked)} />保存时清空已配置的 API Key</label>
                </div>
                <div className="settingsInfoBand">
                  <span>后台工作器</span><strong>{metrics?.maintenance.workers_running ?? 0}</strong>
                  <span>最近备份</span><strong>{backups[0] ? `${backups[0].filename} · ${formatBytes(backups[0].size_bytes)}` : "暂无"}</strong>
                </div>
                <button className="secondary" type="button" onClick={createBackup} disabled={saving}><Download size={16} /> 立即备份</button>
              </div>
            },
            {
              value: "migration",
              label: "OpenWrite 迁移",
              content: <div className="settingsForm settingsGroup">
                <FormArea label="OpenWrite 偏好 JSON" value={openWritePreferences} onChange={setOpenWritePreferences} />
                <div className="toggleRows settingsToggles">
                  <label><input type="checkbox" checked={importApiKey} onChange={(event) => setImportApiKey(event.target.checked)} />同时导入 API Key</label>
                </div>
                <button className="secondary" type="button" onClick={importOpenWritePreferences} disabled={importingPreferences || !openWritePreferences.trim()}>
                  {importingPreferences ? "正在导入" : "导入兼容设置"}
                </button>
              </div>
            }
          ]}
        />
        {message && <div className="notice">{message}</div>}
        <details className="statusDisclosure">
          <summary>连接诊断</summary>
          <div className="sourceLedger">
            <span><b>{status?.wire_api || "--"}</b> 协议</span>
            <span><b>{status?.auth_mode || "--"}</b> 鉴权</span>
            <span><b>{status?.provider_metrics?.last_request?.status ?? "--"}</b> 最近状态</span>
            <span><b>{Math.round(status?.provider_metrics?.average_latency_ms ?? 0)} ms</b> 平均延迟</span>
          </div>
        </details>
      </div>
    </section>
  );
}

function BooksPanel({
  books,
  selectedBookId,
  setSelectedBookId,
  detail,
  graph,
  onUpload,
  onAnalyze,
  onActivateRun,
  onSearch,
  onExport
}: {
  books: Book[];
  selectedBookId: number | null;
  setSelectedBookId: (id: number) => void;
  detail: Record<string, unknown> | null;
  graph: LogicGraph | null;
  onUpload: (file: File) => void;
  onAnalyze: (id: number, mode: string, depth: string) => void;
  onActivateRun: (id: number, runId: string) => void;
  onSearch: (id: number, query: string) => Promise<{ results: BookSearchHit[] } | undefined> | void;
  onExport: (id: number) => void;
}) {
  const book = detail?.book as Book | undefined;
  const chapters = (detail?.chapters ?? []) as Array<Record<string, unknown>>;
  const characters = (detail?.characters ?? []) as Array<Record<string, unknown>>;
  const relations = (detail?.relations ?? []) as Array<Record<string, unknown>>;
  const facts = (detail?.facts ?? []) as Array<Record<string, unknown>>;
  const clues = (detail?.clues ?? []) as Array<Record<string, unknown>>;
  const styleProfiles = (detail?.style_profiles ?? []) as StyleProfile[];
  const analysisRuns = (detail?.analysis_runs ?? []) as AnalysisRun[];
  const latestStyle = styleProfiles.find((item) => item.run_id === book?.active_analysis_run_id) ?? styleProfiles[styleProfiles.length - 1];
  const stylePayload = ((latestStyle?.raw && Object.keys(latestStyle.raw).length ? latestStyle.raw : book?.style_profile) ?? {}) as Record<string, unknown>;
  const analysisSource = book?.analysis_result_source || book?.llm_mode || "";
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<BookSearchHit[]>([]);
  const [analysisMode, setAnalysisMode] = useState("auto");
  const [analysisDepth, setAnalysisDepth] = useState("standard");
  const [bookQuery, setBookQuery] = useState("");
  const [bookStatus, setBookStatus] = useState("all");
  const filteredBooks = books.filter((item) => {
    const matchesQuery = !bookQuery.trim() || `${item.title} ${item.filename}`.toLowerCase().includes(bookQuery.trim().toLowerCase());
    const matchesStatus = bookStatus === "all" || item.status === bookStatus;
    return matchesQuery && matchesStatus;
  });
  return (
    <section className="grid two">
      <div className="panel">
        <div className="panelHead">
          <h2>授权文本</h2>
          <label className="iconButton" title="上传授权小说">
            <FileUp size={18} />
            <input hidden type="file" accept=".txt,.md,.epub" onChange={(e) => e.target.files?.[0] && onUpload(e.target.files[0])} />
          </label>
        </div>
        <div className="libraryFilters">
          <label><Search size={14} /><input value={bookQuery} onChange={(event) => setBookQuery(event.target.value)} placeholder="搜索书名或文件" /></label>
          <select value={bookStatus} onChange={(event) => setBookStatus(event.target.value)} aria-label="书籍状态">
            <option value="all">全部状态</option>
            <option value="uploaded">待分析</option>
            <option value="analyzing">分析中</option>
            <option value="analyzed">已分析</option>
            <option value="failed">失败</option>
          </select>
        </div>
        <div className="list">
          {filteredBooks.map((item) => (
            <button key={item.id} className={selectedBookId === item.id ? "row active" : "row"} onClick={() => setSelectedBookId(item.id)}>
              <span className="snapshotTitle">
                <strong>{item.title}</strong>
                {item.duplicate_of_id && <small className="dataKind failed">重复 #{item.duplicate_of_id}</small>}
              </span>
              <span>{item.chapter_count} 章 · {formatInteger(item.word_count)} 字 · {item.status}</span>
              <small>{item.analysis_version || "未生成版本"} · {analysisSourceLabel(item.analysis_result_source || item.llm_mode || "")}</small>
            </button>
          ))}
          {!filteredBooks.length && <Empty text={books.length ? "没有符合筛选条件的书籍。" : "上传 txt、md 或 epub 后开始拆书。"} />}
        </div>
      </div>
      <div className="panel wide">
        {book ? (
          <>
            <div className="panelHead">
              <h2>{book.title}</h2>
              <div className="actions">
                <select value={analysisMode} onChange={(event) => setAnalysisMode(event.target.value)} title="拆书模式">
                  <option value="auto">自动</option>
                  <option value="deep_layered">百万字深拆</option>
                  <option value="long_context">长上下文</option>
                  <option value="layered">分层深拆</option>
                </select>
                <select value={analysisDepth} onChange={(event) => setAnalysisDepth(event.target.value)} title="拆书深度">
                  <option value="fast">快速</option>
                  <option value="standard">标准</option>
                  <option value="deep">深度</option>
                </select>
                <button className="primary" disabled={Boolean(book.duplicate_of_id)} onClick={() => onAnalyze(book.id, analysisMode, analysisDepth)}>
                  <Brain size={16} /> 开始拆书
                </button>
                <button className="secondary" onClick={() => onExport(book.id)}>
                  <Download size={16} /> 报告
                </button>
              </div>
            </div>
            {book.duplicate_of_id && (
              <div className="sourceNotice failed">
                <strong>重复内容</strong>
                <span>该文件与书籍 #{book.duplicate_of_id} 的 SHA-256 相同，请在原始记录上分析。</span>
              </div>
            )}
            {analysisSource === "demo" && (
              <div className="sourceNotice sample">
                <strong>演示分析</strong>
                <span>这份报告由本地启发式兜底生成，不等同于真实模型精读结果。</span>
              </div>
            )}
            {(analysisSource === "partial" || book.llm_mode === "api_partial") && (
              <div className="sourceNotice imported">
                <strong>部分 AI 分析</strong>
                <span>章节与阶段由 API 模型分析；部分超时或高成本汇总步骤使用本地确定性归并，具体阶段已写入数据血缘。</span>
              </div>
            )}
            {book.llm_mode === "legacy_unknown" && (
              <div className="sourceNotice sample">
                <strong>历史报告</strong>
                <span>该分析生成于数据血缘上线之前，无法确认当时是 API 模型还是演示兜底；建议配置模型后重新分析原始记录。</span>
              </div>
            )}
            <Metrics items={[["章节", book.chapter_count], ["字数", book.word_count], ["状态", book.status]]} />
            <WorkspaceTabs
              label="拆书报告视图"
              defaultValue="overview"
              tabs={[
                {
                  value: "overview",
                  label: "总览",
                  content: <>
                    <TextBlock title="全局总结" text={book.summary || "尚未生成全书总结。"} />
                    <BookStyleOverview data={stylePayload} />
                  </>
                },
                {
                  value: "chapters",
                  label: "章节",
                  badge: chapters.length,
                  content: <>
                    <MiniTable title="章节摘要" rows={chapters.slice(0, 40)} fields={["chapter_index", "title", "summary"]} />
                    <DeepAnalysisView chapters={chapters} />
                  </>
                },
                {
                  value: "stories",
                  label: "小故事 / 分卷",
                  badge: toRecordList(stylePayload.arc_summaries).length || toRecordList(stylePayload.final_arc_summaries).length,
                  content: <StageBreakdown data={stylePayload} />
                },
                {
                  value: "characters",
                  label: "人物关系",
                  badge: characters.length,
                  content: <>
                    <GraphView
                      title="人物与势力图谱"
                      graph={graph}
                      loadFactions={selectedBookId ? () => api.bookGraphFactions(selectedBookId) : undefined}
                    />
                    <div className="columns twoCols">
                      <MiniTable title="人物" rows={characters.slice(0, 40)} fields={["name", "role", "state"]} />
                      <MiniTable title="人物关系" rows={relations.slice(0, 40)} fields={["source_name", "relation_type", "target_name"]} />
                    </div>
                  </>
                },
                {
                  value: "logic",
                  label: "伏笔与逻辑",
                  badge: clues.length,
                  content: <div className="columns twoCols">
                    <MiniTable title="事实" rows={facts.slice(0, 60)} fields={["fact_type", "content"]} />
                    <MiniTable title="伏笔" rows={clues.slice(0, 60)} fields={["content", "status"]} />
                  </div>
                },
                {
                  value: "style",
                  label: "文风 Skill",
                  content: <BookStyleSkill data={stylePayload} profile={latestStyle} />
                },
                {
                  value: "evidence",
                  label: "证据",
                  badge: analysisRuns.length,
                  content: <>
                    <AnalysisRunHistory book={book} runs={analysisRuns} onActivate={(runId) => onActivateRun(book.id, runId)} />
                    <section className="searchBox evidenceSearch">
                      <div className="searchControls">
                        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="检索人物、伏笔、设定、事件" />
                        <button
                          className="secondary"
                          onClick={async () => {
                            if (!query.trim()) return;
                            const result = await onSearch(book.id, query.trim());
                            setHits(result?.results ?? []);
                          }}
                        >
                          <Search size={16} /> 检索证据
                        </button>
                      </div>
                      {!!hits.length && (
                        <div className="searchResults">
                          {hits.map((hit, index) => (
                            <article key={index} className="hit">
                              <small>{formatSearchMetadata(hit)}</small>
                              <p>{hit.content}</p>
                            </article>
                          ))}
                        </div>
                      )}
                    </section>
                  </>
                }
              ]}
            />
          </>
        ) : (
          <Empty text="选择一本书查看拆解报告。" />
        )}
      </div>
    </section>
  );
}

function AnalysisRunHistory({
  book,
  runs,
  onActivate
}: {
  book: Book;
  runs: AnalysisRun[];
  onActivate: (runId: string) => void;
}) {
  if (!runs.length) return null;
  return (
    <section className="analysisRuns">
      <div className="sectionTitleRow">
        <h3>分析版本</h3>
        <span className="muted">{runs.length} 个版本</span>
      </div>
      <div className="analysisRunList">
        {runs.map((run) => {
          const active = run.id === book.active_analysis_run_id || run.is_active;
          const completedChapters = Array.isArray(run.checkpoint?.completed_chapters)
            ? run.checkpoint.completed_chapters.length
            : Number(run.checkpoint?.completed_chapters ?? 0);
          return (
            <article key={run.id} className={`analysisRunRow ${active ? "active" : ""}`}>
              <div className="analysisRunMain">
                <div className="analysisRunTitle">
                  <strong>{analysisModeLabel(run.mode)} · {analysisDepthLabel(run.depth)}</strong>
                  <span className={`runBadge ${run.status}`}>{analysisStatusLabel(run.status)}</span>
                  <span className={`runBadge source-${run.result_source}`}>{analysisSourceLabel(run.result_source)}</span>
                  {active && <span className="runBadge active">当前</span>}
                </div>
                <div className="analysisRunMeta">
                  <span>{run.model || "未记录模型"}</span>
                  <span>{run.stage || "created"}</span>
                  {completedChapters > 0 && <span>{completedChapters} 章已检查点</span>}
                  <span>{formatRunTime(run.completed_at || run.updated_at)}</span>
                </div>
                {run.status !== "completed" && (
                  <div className="runProgress" aria-label={`分析进度 ${run.progress}%`}>
                    <span style={{ width: `${Math.max(0, Math.min(100, run.progress))}%` }} />
                  </div>
                )}
                {run.error && <p className="runError" title={run.error}>{run.error.split("\n", 1)[0]}</p>}
              </div>
              {!active && run.status === "completed" && (
                <button className="secondary compact" onClick={() => onActivate(run.id)} title="激活此分析版本">
                  <RotateCcw size={15} /> 切换
                </button>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}

function analysisModeLabel(value: string) {
  return ({ deep_layered: "百万字深拆", long_context: "长上下文", layered: "分层拆书", legacy: "历史分析" } as Record<string, string>)[value] || value;
}

function analysisDepthLabel(value: string) {
  return ({ fast: "快速", standard: "标准", deep: "深度" } as Record<string, string>)[value] || value;
}

function analysisStatusLabel(value: string) {
  return ({ completed: "完成", running: "运行中", partial: "部分完成", failed: "失败" } as Record<string, string>)[value] || value;
}

function analysisSourceLabel(value: string) {
  return ({ api: "真实 API", demo: "演示", local_fallback: "本地归并", partial: "混合结果", failed: "无结果" } as Record<string, string>)[value] || value;
}

function formatRunTime(value?: string | null) {
  if (!value) return "时间未记录";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
}

function DeepAnalysisView({ chapters }: { chapters: Array<Record<string, unknown>> }) {
  const [expandedChapter, setExpandedChapter] = useState<number | null>(null);

  if (!chapters.length) return null;

  // 尝试从第一章提取新结构
  const firstChapter = chapters[0];
  const hasNewStructure = firstChapter && (
    firstChapter.scene_sequence ||
    firstChapter.causal_chain ||
    firstChapter.hooks_payoffs ||
    firstChapter.technique_patterns ||
    firstChapter.diagnosis
  );

  if (!hasNewStructure) {
    return (
      <section className="panel">
        <div className="panelHead">
          <h3>深度拆书分析</h3>
          <span className="muted">需要重新拆书以获取深度分析</span>
        </div>
        <p style={{ padding: '1rem', color: 'var(--text-muted)' }}>
          当前书籍使用旧版分析。请点击"开始拆书"重新分析，即可获得：
          场景Goal-Conflict-Outcome、剧情因果链、钩子爽点标注、可学技法模板、诊断建议等深度分析。
        </p>
      </section>
    );
  }

  return (
    <section className="panel wide">
      <div className="panelHead">
        <h3>深度拆书分析</h3>
        <span className="muted">Story Grid场景分析 + 可学技法</span>
      </div>

      <div style={{ marginBottom: '1rem' }}>
        <label style={{ marginRight: '0.5rem' }}>选择章节：</label>
        <select
          value={expandedChapter ?? ''}
          onChange={(e) => setExpandedChapter(e.target.value ? Number(e.target.value) : null)}
          style={{ padding: '0.25rem 0.5rem' }}
        >
          <option value="">-- 选择章节查看详细分析 --</option>
          {chapters.slice(0, 20).map((ch) => (
            <option key={ch.chapter_index as number} value={ch.chapter_index as number}>
              第{String(ch.chapter_index)}章 {String(ch.title)}
            </option>
          ))}
        </select>
      </div>

      {expandedChapter !== null && (
        <>
          <ChapterDeepAnalysis chapter={chapters.find(ch => ch.chapter_index === expandedChapter)} />
        </>
      )}
    </section>
  );
}

function ChapterDeepAnalysis({ chapter }: { chapter?: Record<string, unknown> }) {
  if (!chapter) return <p>未找到章节数据</p>;

  const sceneSeq = (chapter.scene_sequence ?? []) as any[];
  const causalChain = (chapter.causal_chain ?? []) as any[];
  const characterArcs = (chapter.character_arcs ?? []) as any[];
  const hooksPayoffs = (chapter.hooks_payoffs ?? []) as any[];
  const techniquePatterns = (chapter.technique_patterns ?? []) as any[];
  const diagnosis = (chapter.diagnosis ?? {}) as any;
  const chapterFunc = (chapter.chapter_function ?? {}) as any;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>

      {/* 章节功能 */}
      {chapterFunc.role && (
        <div className="card">
          <h4>📊 章节功能</h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.5rem' }}>
            <div><strong>结构功能：</strong>{chapterFunc.role}</div>
            <div><strong>故事层级：</strong>{chapterFunc.story_level || '待分析'}</div>
            <div><strong>张力等级：</strong>{chapterFunc.tension_level || '-'}/10</div>
            <div><strong>读者情绪：</strong>{chapterFunc.reader_emotion || '待分析'}</div>
          </div>
        </div>
      )}

      {/* 场景序列 Goal-Conflict-Outcome */}
      {sceneSeq.length > 0 && (
        <div className="card">
          <h4>🎬 场景序列（Story Grid）</h4>
          <table style={{ width: '100%', fontSize: '0.9rem' }}>
            <thead>
              <tr>
                <th>场景</th>
                <th>类型</th>
                <th>Goal 目标</th>
                <th>Conflict 冲突</th>
                <th>Outcome 结果</th>
                <th>价值变化</th>
              </tr>
            </thead>
            <tbody>
              {sceneSeq.map((scene, idx) => (
                <tr key={idx}>
                  <td>#{scene.scene_num || idx + 1}</td>
                  <td>{scene.unit_type ? (
                    <span style={{
                      padding: '2px 6px',
                      borderRadius: '3px',
                      fontSize: '0.78rem',
                      background: String(scene.unit_type).toLowerCase().includes('sequel') ? '#8b5cf6' : 'var(--accent)',
                      color: 'white',
                    }}>{String(scene.unit_type).toLowerCase().includes('sequel') ? 'Sequel' : 'Scene'}</span>
                  ) : '-'}</td>
                  <td>{scene.goal || '-'}</td>
                  <td>{scene.conflict || '-'}</td>
                  <td>{scene.outcome || '-'}</td>
                  <td>{scene.value_shift || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 剧情因果链 */}
      {causalChain.length > 0 && (
        <div className="card">
          <h4>🔗 剧情因果链</h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {causalChain.map((item, idx) => (
              <div key={idx} style={{
                borderLeft: '3px solid var(--accent)',
                paddingLeft: '0.75rem',
                background: 'var(--panel-bg)',
                padding: '0.5rem 0.75rem'
              }}>
                <div style={{ fontWeight: '500', marginBottom: '0.25rem' }}>
                  {idx + 1}. {item.event || `事件${idx + 1}`}
                </div>
                <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                  <span><strong>原因：</strong>{item.cause || '-'}</span>
                  {' → '}
                  <span><strong>结果：</strong>{item.effect || '-'}</span>
                </div>
                {item.actors && item.actors.length > 0 && (
                  <div style={{ fontSize: '0.85rem', marginTop: '0.25rem' }}>
                    <strong>相关人物：</strong>{Array.isArray(item.actors) ? item.actors.join('、') : String(item.actors)}
                  </div>
                )}
                {item.evidence && (
                  <details style={{ fontSize: '0.85rem', marginTop: '0.25rem' }}>
                    <summary style={{ cursor: 'pointer', color: 'var(--accent)' }}>查看证据</summary>
                    <div style={{ padding: '0.5rem', background: 'var(--bg)', marginTop: '0.25rem' }}>
                      {String(item.evidence)}
                    </div>
                  </details>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 人物弧光 */}
      {characterArcs.length > 0 && (
        <div className="card">
          <h4>👥 人物弧光</h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '0.75rem' }}>
            {characterArcs.map((char, idx) => (
              <div key={idx} style={{
                border: '1px solid var(--border-color)',
                padding: '0.75rem',
                borderRadius: '4px'
              }}>
                <h5 style={{ margin: '0 0 0.5rem 0' }}>{char.name || `角色${idx + 1}`}</h5>
                <div style={{ fontSize: '0.85rem', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                  {char.want && <div><strong>想要：</strong>{char.want}</div>}
                  {char.need && <div><strong>需要：</strong>{char.need}</div>}
                  {char.state_change && <div><strong>状态变化：</strong>{char.state_change}</div>}
                  {char.arc_phase && <div><strong>弧光阶段：</strong>{char.arc_phase}</div>}
                  {char.actions && Array.isArray(char.actions) && char.actions.length > 0 && (
                    <div><strong>关键行动：</strong>{char.actions.join('；')}</div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 钩子与爽点 */}
      {hooksPayoffs.length > 0 && (
        <div className="card">
          <h4>🎣 钩子爽点与回收</h4>
          <table style={{ width: '100%', fontSize: '0.9rem' }}>
            <thead>
              <tr>
                <th>类型</th>
                <th>内容</th>
                <th>状态</th>
                <th>设置位置</th>
              </tr>
            </thead>
            <tbody>
              {hooksPayoffs.map((hook, idx) => (
                <tr key={idx}>
                  <td><span style={{
                    padding: '2px 6px',
                    background: 'var(--accent)',
                    color: 'white',
                    borderRadius: '3px',
                    fontSize: '0.8rem'
                  }}>{hook.type || '未知'}</span></td>
                  <td>{hook.content || '-'}</td>
                  <td>{hook.status || '-'}</td>
                  <td style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                    {hook.setup_location || '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 写作技法模板 */}
      {techniquePatterns.length > 0 && (
        <div className="card">
          <h4>✍️ 可学技法模板</h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {techniquePatterns.map((tech, idx) => (
              <div key={idx} style={{
                border: '1px solid var(--accent)',
                padding: '0.75rem',
                borderRadius: '4px',
                background: 'var(--panel-bg)'
              }}>
                <h5 style={{ margin: '0 0 0.5rem 0', color: 'var(--accent)' }}>
                  {tech.pattern || `技法${idx + 1}`}
                </h5>
                <div style={{ fontSize: '0.85rem', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                  {tech.effectiveness && <div><strong>效果：</strong>{tech.effectiveness}</div>}
                  {tech.replicable && <div><strong>可复用性：</strong>{tech.replicable}</div>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 诊断建议 */}
      {(diagnosis.chapter_strengths || diagnosis.chapter_issues || diagnosis.suggestions) && (
        <div className="card">
          <h4>💡 诊断与建议</h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '0.75rem' }}>
            {diagnosis.chapter_strengths && diagnosis.chapter_strengths.length > 0 && (
              <div>
                <h5 style={{ color: 'green', margin: '0 0 0.5rem 0' }}>✅ 优点</h5>
                <ul style={{ margin: 0, paddingLeft: '1.25rem', fontSize: '0.85rem' }}>
                  {diagnosis.chapter_strengths.map((item: string, idx: number) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            {diagnosis.chapter_issues && diagnosis.chapter_issues.length > 0 && (
              <div>
                <h5 style={{ color: 'orange', margin: '0 0 0.5rem 0' }}>⚠️ 问题</h5>
                <ul style={{ margin: 0, paddingLeft: '1.25rem', fontSize: '0.85rem' }}>
                  {diagnosis.chapter_issues.map((item: string, idx: number) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            {diagnosis.suggestions && diagnosis.suggestions.length > 0 && (
              <div>
                <h5 style={{ color: 'var(--accent)', margin: '0 0 0.5rem 0' }}>💡 改进建议</h5>
                <ul style={{ margin: 0, paddingLeft: '1.25rem', fontSize: '0.85rem' }}>
                  {diagnosis.suggestions.map((item: string, idx: number) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          {diagnosis.pacing_notes && (
            <div style={{ marginTop: '0.75rem', padding: '0.5rem', background: 'var(--bg)', borderRadius: '4px' }}>
              <strong>节奏评价：</strong>{diagnosis.pacing_notes}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function TrendsOverviewPanel({ trends, overview }: { trends: TrendSnapshot[]; overview: TrendOverview | null }) {
  const overviewData = useMemo(() => {
    if (!trends.length) return { platforms: [], categories: [], keywords: [], totalItems: 0, validTrends: [] };

    const previewData = trends.some((snapshot) => snapshot.source === "preview_market");
    const latestBySource = new Map<string, TrendSnapshot>();
    trends.forEach((snapshot) => {
      const usableKind = previewData || !snapshot.data_kind || snapshot.data_kind === "live" || snapshot.data_kind === "imported";
      if (usableKind && snapshot.status !== "failed" && snapshot.items?.length && !latestBySource.has(snapshot.source)) {
        latestBySource.set(snapshot.source, snapshot);
      }
    });
    const validTrends = Array.from(latestBySource.values());

    if (validTrends.length === 0) {
      return { platforms: [], categories: [], keywords: [], totalItems: 0, validTrends: [] };
    }

    const platformStats: Record<string, number> = {};
    const categoryStats: Record<string, number> = {};
    const keywordStats: Record<string, number> = {};
    let totalItems = 0;

    validTrends.forEach(trend => {
      const items = trend.items || [];
      items.forEach((item) => {
        totalItems += 1;
        const platform = item.platform || trend.platform || "未知平台";
        const category = item.category || "未分类";
        platformStats[platform] = (platformStats[platform] || 0) + 1;
        categoryStats[category] = (categoryStats[category] || 0) + 1;
        (item.tags || []).forEach((tag) => {
          if (tag) keywordStats[tag] = (keywordStats[tag] || 0) + 1;
        });
      });

      const analysis = trend.analysis || {};
      const tagCloud = (analysis.tag_cloud || []) as any[];
      tagCloud.forEach((tag: any) => {
        const name = String(tag.name || '').trim();
        const count = Number(tag.count || 0);
        if (name && count > 0) {
          keywordStats[name] = (keywordStats[name] || 0) + count;
        }
      });
    });

    // 转换为数组并过滤0值
    const platforms = (overview?.platforms?.length ? overview.platforms : Object.entries(platformStats)
      .filter(([_, count]) => count > 0)
      .map(([name, count]) => ({
        name,
        count,
        percent: totalItems > 0 ? Math.round((count / totalItems) * 100) : 0
      }))
      .sort((a, b) => b.count - a.count));

    const categories = (overview?.categories?.length ? overview.categories : Object.entries(categoryStats)
      .filter(([_, count]) => count > 0)
      .map(([name, count]) => ({ name, count }))
      .sort((a, b) => b.count - a.count))
      .filter((item) => Number(item.count || 0) > 0)
      .sort((a, b) => Number(b.count || 0) - Number(a.count || 0))
      .slice(0, 15)
      .map((item) => ({ name: item.name, count: item.count }));

    const keywords = Object.entries(keywordStats)
      .filter(([_, count]) => count > 0)
      .map(([name, count]) => ({ name, count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 20);

    return { platforms, categories, keywords, totalItems: overview?.item_count ?? totalItems, validTrends };
  }, [trends, overview]);

  const categoryRadarData = useMemo(() => {
    const top8 = overviewData.categories.slice(0, 8);
    const categories = top8.map(c => c.name);
    const values = top8.map(c => c.count);
    const maxVal = Math.max(...values, 1);
    const normalized = values.map(v => Math.round((v / maxVal) * 100));
    return {
      categories,
      datasets: [{ name: overviewData.platforms.length >= 2 ? "跨平台汇总" : "单平台样本", values: normalized }]
    };
  }, [overviewData]);

  const heatmapData = useMemo(() => {
    if (!overviewData.validTrends || overviewData.validTrends.length === 0) {
      return { platforms: [], categories: [], data: [] };
    }

    // 构建跨平台类型热力图
    const platformList = overviewData.platforms.slice(0, 8).map(p => p.name);
    const categoryList = overviewData.categories.slice(0, 8).map(c => c.name);
    const counts = new Map<string, number>();

    overviewData.validTrends.forEach(trend => {
      (trend.items || []).forEach((item) => {
        const platform = item.platform || trend.platform || "未知平台";
        const category = item.category || "未分类";
        if (!platformList.includes(platform) || !categoryList.includes(category)) return;
        const key = `${platform}\u0000${category}`;
        counts.set(key, (counts.get(key) || 0) + 1);
      });
    });
    const data: Array<[number, number, number]> = [];
    counts.forEach((count, key) => {
      const [platform, category] = key.split("\u0000");
      data.push([platformList.indexOf(platform), categoryList.indexOf(category), count]);
    });

    return { platforms: platformList, categories: categoryList, data };
  }, [overviewData]);

  const overviewCapturedAt = overview?.captured_at || overviewData.validTrends[0]?.captured_at || "";
  const overviewAgeDays = overviewCapturedAt
    ? Math.max(0, Math.floor((Date.now() - new Date(overviewCapturedAt).getTime()) / 86_400_000))
    : 999;
  const overviewCanInfer = overviewData.totalItems >= 30 && overviewData.validTrends.length > 0 && overviewAgeDays <= 30;
  const overviewCanClaimCrossPlatform = overviewCanInfer && overviewData.platforms.length >= 2;
  const overviewEvidence: ReturnType<typeof buildTrendEvidence> = {
    sampleCount: overviewData.totalItems,
    platformCount: overviewData.platforms.length,
    capturedAt: overviewCapturedAt,
    ageDays: overviewAgeDays,
    validSource: overviewData.validTrends.length > 0,
    canInferTrend: overviewCanInfer,
    canClaimCrossPlatform: overviewCanClaimCrossPlatform,
    confidence: !overviewCanInfer ? "低" : overviewData.totalItems >= 100 && overviewCanClaimCrossPlatform && overviewAgeDays <= 7 ? "高" : "中",
    scope: overviewCanClaimCrossPlatform ? "跨平台趋势" : overviewCanInfer ? "单平台趋势" : "描述性样本"
  };

  if (!trends.length) {
    return (
      <section className="panel wide">
        <div className="panelHead">
          <h2>总数据分析</h2>
        </div>
        <Empty text="暂无趋势数据，请先在趋势雷达页面抓取平台数据。" />
      </section>
    );
  }

  if (overviewData.totalItems === 0) {
    return (
      <section className="panel wide">
        <div className="panelHead">
          <h2>总数据分析</h2>
          <span className="muted">已有 {trends.length} 个快照，但无有效数据</span>
        </div>
        <div style={{ padding: '2rem', textAlign: 'center' }}>
          <p style={{ marginBottom: '1rem', color: 'var(--text-muted)' }}>
            当前快照中没有有效的榜单数据。
          </p>
          <p style={{ color: 'var(--text-muted)' }}>
            建议：
          </p>
          <ul style={{ textAlign: 'left', maxWidth: '500px', margin: '1rem auto', color: 'var(--text-muted)' }}>
            <li>返回趋势雷达页面</li>
            <li>点击抓取全部平台按钮重新抓取</li>
            <li>或使用导入CSV功能导入数据</li>
          </ul>
        </div>
      </section>
    );
  }

  return (
    <section className="panel wide">
      <div className="panelHead">
        <h2>总数据分析</h2>
        <span className="muted">
          覆盖平台 {overviewData.platforms.length} 个 · 共 {overviewData.totalItems} 条数据
        </span>
      </div>
      <section className="evidenceStrip overviewEvidence" aria-label="汇总证据质量">
        <div className="evidenceItem"><span><small>样本</small><strong>N={overviewEvidence.sampleCount}</strong></span></div>
        <div className="evidenceItem"><span><small>平台</small><strong>{overviewEvidence.platformCount} 个</strong></span></div>
        <div className="evidenceItem"><span><small>有效快照</small><strong>{overviewData.validTrends.length}</strong></span></div>
        <div className="evidenceItem"><span><small>数据年龄</small><strong>{overviewEvidence.ageDays <= 30 ? `${overviewEvidence.ageDays} 天` : "已过期"}</strong></span></div>
        <div className={`evidenceConfidence confidence-${overviewEvidence.confidence}`}><span><small>可信度</small><strong>{overviewEvidence.confidence} · {overviewEvidence.scope}</strong></span></div>
      </section>
      {overview && (
        <div className="sourceLedger" aria-label="趋势数据来源">
          <span><b>{overview.data_kinds.live || 0}</b> 实时快照</span>
          <span><b>{overview.data_kinds.imported || 0}</b> 导入快照</span>
          <span><b>{overview.data_kinds.sample || 0}</b> 内置样本</span>
          <span><b>{overview.data_kinds.failed || 0}</b> 失败记录</span>
        </div>
      )}
      {overview?.source_health && (
        <section className="trendSourceHealth" aria-label="趋势来源健康度">
          <div className="trendHealthHead">
            <h3>来源健康度</h3>
            <div>
              <span><b>{overview.source_health.summary.healthy}</b> 正常</span>
              <span><b>{overview.source_health.summary.stale}</b> 过期</span>
              <span><b>{overview.source_health.summary.failing}</b> 失败</span>
              <span><b>{overview.source_health.summary.never}</b> 未成功</span>
            </div>
          </div>
          <div className="trendHealthGrid">
            {overview.source_health.sources.map((source) => (
              <article className={`trendHealthRow ${source.health}`} key={source.source} title={source.last_error || ""}>
                <div>
                  <strong>{source.platform}</strong>
                  <span>{source.channel}</span>
                </div>
                <span className="trendHealthState">{trendHealthLabel(source.health)}</span>
                <span>{source.item_count} 条</span>
                <span>题材 {Math.round(Number(source.category_rate || 0) * 100)}%</span>
                <span>{source.last_success_at ? new Date(source.last_success_at).toLocaleString() : "尚无成功记录"}</span>
              </article>
            ))}
          </div>
        </section>
      )}

      <div className="trendMetrics">
        <div>
          <span>有效平台</span>
          <strong>{overviewData.validTrends.length}</strong>
        </div>
        <div>
          <span>总样本</span>
          <strong>{overviewData.totalItems}</strong>
        </div>
        <div>
          <span>类型数</span>
          <strong>{overviewData.categories.length}</strong>
        </div>
        <div>
          <span>关键词</span>
          <strong>{overviewData.keywords.length}</strong>
        </div>
      </div>

      {overviewCanInfer ? (
        <section className="trendCharts">
          <h3>{overviewCanClaimCrossPlatform ? "跨平台数据可视化" : "单平台样本可视化"}</h3>
          <div className="trendChartGrid">
            {overviewData.platforms.length >= 2 && <div className="chartFrame"><PlatformDistributionChart data={overviewData.platforms} /></div>}
            {categoryRadarData.categories.length > 0 && <div className="chartFrame"><CategoryRadarChart categories={categoryRadarData.categories} datasets={categoryRadarData.datasets} /></div>}
            {overviewData.keywords.length > 0 && <div className="chartFrame wide"><KeywordCloudChart keywords={overviewData.keywords} /></div>}
            {overviewCanClaimCrossPlatform && heatmapData.data.length > 0 && (
              <div className="chartFrame wide"><CategoryPlatformHeatmap platforms={heatmapData.platforms} categories={heatmapData.categories} data={heatmapData.data} /></div>
            )}
            {overviewData.categories.length > 0 && (
              <div className="chartFrame wide"><DistributionBarChart categories={overviewData.categories.map((item) => item.name)} counts={overviewData.categories.map((item) => item.count)} title="类型样本分布" /></div>
            )}
          </div>
        </section>
      ) : <InsufficientEvidence evidence={overviewEvidence} />}
      <MiniTable title="平台证据明细" rows={overviewData.platforms} fields={["name", "count", "percent"]} />
    </section>
  );
}

function TrendsPanel({
  trends,
  selectedTrendId,
  setSelectedTrendId,
  detail,
  onFetch,
  onFetchAll,
  onSeed,
  onCsv
}: {
  trends: TrendSnapshot[];
  selectedTrendId: number | null;
  setSelectedTrendId: (id: number) => void;
  detail: TrendSnapshot | null;
  onFetch: (source: string, url: string) => void;
  onFetchAll: () => void;
  onSeed: () => void;
  onCsv: (file: File) => void;
}) {
  const [source, setSource] = useState("qidian_newsign");
  const [url, setUrl] = useState("");
  const analysis = detail?.analysis ?? {};
  const sourceQuality = (analysis.source_quality ?? {}) as Record<string, unknown>;
  const qualityScore = Math.round(Number(sourceQuality.score ?? 0) * 100);
  const signalCards = toRecordList(analysis.signal_cards);
  const titleDetails = toRecordList(analysis.title_pattern_details);
  const hookDetails = toRecordList(analysis.hook_details);
  const categoryRows = toRecordList(analysis.category_distribution);
  const tagRows = toRecordList(analysis.tag_cloud);
  const heatBands = (analysis.heat_bands ?? {}) as Record<string, unknown>;
  const evidence = buildTrendEvidence(detail);

  // 准备图表数据 - 只显示当前选中平台的数据
  const platformData = useMemo(() => {
    if (!detail?.items || !Array.isArray(detail.items)) return [];
    const counts = new Map<string, number>();
    detail.items.forEach((item) => {
      const platform = item.platform || detail.platform || "未知平台";
      counts.set(platform, (counts.get(platform) || 0) + 1);
    });
    const total = Math.max(1, detail.items.length);
    return Array.from(counts.entries()).map(([name, count]) => ({ name, count, percent: Math.round(count / total * 100) }));
  }, [detail]);

  const categoryChartData = useMemo(() => {
    if (categoryRows.length === 0) return { categories: [], datasets: [] };
    const categories = categoryRows.slice(0, 8).map((row: any) => String(row.name || ''));
    const values = categoryRows.slice(0, 8).map((row: any) => Number(row.count || 0));
    const maxVal = Math.max(...values, 1);
    const normalized = values.map(v => Math.round((v / maxVal) * 100));
    return {
      categories,
      datasets: [{ name: '当前趋势', values: normalized }]
    };
  }, [categoryRows]);

  const keywordData = useMemo(() => {
    if (tagRows.length === 0) return [];
    return tagRows.slice(0, 20).map((row: any) => ({
      name: String(row.name || ''),
      count: Number(row.count || 0)
    }));
  }, [tagRows]);

  const heatmapData = useMemo(() => {
    if (!detail?.items || !Array.isArray(detail.items) || categoryRows.length === 0) return { platforms: [], categories: [], data: [] };
    const platforms = Array.from(new Set(detail.items.map((item: any) => item.platform || '未知'))).slice(0, 6);
    const categories = categoryRows.slice(0, 6).map((row: any) => String(row.name || ''));
    const data: Array<[number, number, number]> = [];

    platforms.forEach((platform, pIdx) => {
      categories.forEach((category, cIdx) => {
        const count = detail.items!.filter((item: any) =>
          (item.platform || '未知') === platform && (item.category || '') === category
        ).length;
        if (count > 0) data.push([pIdx, cIdx, count]);
      });
    });

    return { platforms, categories, data };
  }, [detail, categoryRows]);

  return (
    <section className="grid two">
      <div className="panel">
        <div className="panelHead">
          <h2>趋势快照</h2>
          <div className="actions">
            <button
              className="primary"
              title="一键抓取所有主流平台"
              onClick={onFetchAll}
            >
              <RefreshCw size={18} /> 抓取全部平台
            </button>
            <button className="iconButton" title="抓取单个平台" onClick={() => onFetch(source, url)}>
              <RefreshCw size={18} />
            </button>
            <button className="iconButton" title="导入内置趋势样本" onClick={onSeed}>
              <Brain size={18} />
            </button>
            <label className="iconButton" title="导入 CSV">
              <FileUp size={18} />
              <input hidden type="file" accept=".csv" onChange={(e) => e.target.files?.[0] && onCsv(e.target.files[0])} />
            </label>
          </div>
        </div>

        {/* 平台快捷选择 */}
        <div style={{ marginBottom: '1rem' }}>
          <h3 style={{ fontSize: '0.9rem', marginBottom: '0.5rem', color: 'var(--text-muted)' }}>快速抓取</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: '0.5rem' }}>
            {[
              { id: 'qidian_newsign', name: '起点新书' },
              { id: 'qidian_yuepiao', name: '起点月票' },
              { id: 'zongheng', name: '纵横总榜' },
              { id: '17k', name: '17K' },
              { id: 'fanqie', name: '番茄' },
              { id: 'jinjiang', name: '晋江' },
              { id: 'zhangread', name: '掌阅' },
              { id: 'qimao', name: '七猫' },
              { id: 'feilu', name: '飞卢' },
              { id: 'ciweimao', name: '刺猬猫' },
              { id: 'hongxiu', name: '红袖' },
              { id: 'yunqi', name: '云起' },
            ].map(platform => (
              <button
                key={platform.id}
                className="secondary"
                style={{ fontSize: '0.85rem', padding: '0.4rem' }}
                onClick={() => onFetch(platform.id, '')}
              >
                {platform.name}
              </button>
            ))}
          </div>
        </div>

        <label className="field">
          <span>自定义来源</span>
          <select value={source} onChange={(e) => setSource(e.target.value)}>
            <optgroup label="起点系（阅文集团）">
              <option value="qidian_newsign">起点中文网 - 新书签约榜</option>
              <option value="qidian_rank">起点中文网 - 总榜</option>
              <option value="qidian_yuepiao">起点中文网 - 月票榜</option>
              <option value="qidian_hotsales">起点中文网 - 畅销榜</option>
            </optgroup>
            <optgroup label="纵横系">
              <option value="zongheng">纵横中文网 - 总榜</option>
              <option value="zongheng_yuepiao">纵横中文网 - 月票榜</option>
            </optgroup>
            <optgroup label="17K">
              <option value="17k">17K小说网 - 总榜</option>
              <option value="17k_yuepiao">17K小说网 - 月票榜</option>
            </optgroup>
            <optgroup label="字节系">
              <option value="fanqie">番茄小说 - 热门榜</option>
            </optgroup>
            <optgroup label="女频平台">
              <option value="jinjiang">晋江文学城 - 积分榜</option>
              <option value="jinjiang_yuepiao">晋江文学城 - 月票榜</option>
              <option value="hongxiu">红袖读书 - 总榜</option>
              <option value="yunqi">云起书院 - 总榜</option>
              <option value="xxsy">潇湘书院 - 总榜</option>
              <option value="changpei">长佩文学 - 积分榜</option>
            </optgroup>
            <optgroup label="其他平台">
              <option value="zhangread">掌阅文学 - 热门榜</option>
              <option value="qimao">七猫小说 - 热门榜</option>
              <option value="feilu">飞卢小说网 - 总榜</option>
              <option value="ciweimao">刺猬猫 - 总榜</option>
              <option value="huaben">话本小说 - 热门榜</option>
              <option value="tangyuan">汤圆创作 - 热门榜</option>
              <option value="motie">磨铁中文网 - 总榜</option>
            </optgroup>
            <option value="custom">自定义URL</option>
          </select>
        </label>
        <FormInput label="自定义URL" value={url} onChange={setUrl} />
        <div className="list">
          {trends.map((item) => (
            <button key={item.id} className={selectedTrendId === item.id ? "row active" : "row"} onClick={() => setSelectedTrendId(item.id)}>
              <span className="snapshotTitle">
                <strong>{item.platform || item.source}</strong>
                <small className={`dataKind ${item.data_kind || "legacy"}`}>{trendKindLabel(item.data_kind)}</small>
              </span>
              <span>{item.channel || item.source} · {item.item_count ?? item.items?.length ?? 0} 条</span>
              <span>{new Date(item.captured_at).toLocaleString()}</span>
            </button>
          ))}
          {!trends.length && <Empty text="抓取榜单或导入 CSV 建立趋势样本。" />}
        </div>
      </div>
      <div className="panel wide">
        {detail ? (
          <>
            <div className="panelHead">
              <h2>趋势分析</h2>
              <span className="muted">{detail.platform || detail.source} / {detail.channel || "榜单"} · {String(analysis.sample_size ?? detail.items?.length ?? 0)} 条</span>
            </div>
            <div className={`sourceNotice ${detail.data_kind || "legacy"}`}>
              <strong>{trendKindLabel(detail.data_kind)}</strong>
              <span>
                {detail.status === "failed"
                  ? String(analysis.note || "抓取失败，请检查来源或改用 CSV 导入。")
                  : `解析器 ${detail.parser_version || "历史版本"} · 数据不会与内置样本混合统计`}
              </span>
            </div>
            <ObjectiveEvidence snapshot={detail} />
            <div className="trendMetrics">
              <div>
                <span>样本</span>
                <strong>{String(sourceQuality.sample_size ?? detail.items?.length ?? 0)}</strong>
              </div>
              <div>
                <span>质量</span>
                <strong>{qualityScore || "--"}%</strong>
              </div>
              <div>
                <span>简介</span>
                <strong>{String(sourceQuality.with_intro ?? "--")}</strong>
              </div>
              <div>
                <span>热度</span>
                <strong>{Number(heatBands.high ?? 0)}/{Number(heatBands.mid ?? 0)}/{Number(heatBands.low ?? 0)}</strong>
              </div>
              <div>
                <span>题材覆盖</span>
                <strong>{Math.round(Number(sourceQuality.category_rate ?? 0) * 100)}%</strong>
              </div>
              <div>
                <span>推断题材</span>
                <strong>{Number(sourceQuality.inferred_categories ?? 0) + Number(sourceQuality.platform_fallback_categories ?? 0)}</strong>
              </div>
            </div>
            <div className="signalRows">
              <SignalList title="关键词" items={toTextList(analysis.keywords)} />
              <SignalList title="读者钩子" items={toTextList(analysis.reader_hooks)} />
            </div>

            {evidence.canInferTrend ? (
              <section className="trendCharts" aria-label="趋势图表">
                <h3>数据可视化</h3>
                <div className="trendChartGrid">
                  {platformData.length > 1 && <div className="chartFrame"><PlatformDistributionChart data={platformData} /></div>}
                  {categoryChartData.categories.length > 0 && (
                    <div className="chartFrame"><CategoryRadarChart categories={categoryChartData.categories} datasets={categoryChartData.datasets} /></div>
                  )}
                  {keywordData.length > 0 && <div className="chartFrame wide"><KeywordCloudChart keywords={keywordData} /></div>}
                  {heatmapData.data.length > 0 && (
                    <div className="chartFrame wide">
                      <CategoryPlatformHeatmap platforms={heatmapData.platforms} categories={heatmapData.categories} data={heatmapData.data} />
                    </div>
                  )}
                  {categoryRows.length > 0 && (
                    <div className="chartFrame wide">
                      <DistributionBarChart
                        categories={categoryRows.slice(0, 15).map((row) => String(row.name || ""))}
                        counts={categoryRows.slice(0, 15).map((row) => Number(row.count || 0))}
                        title="类型样本分布"
                      />
                    </div>
                  )}
                </div>
              </section>
            ) : <InsufficientEvidence evidence={evidence} />}

            {evidence.canInferTrend && (
              <section className="trendSignalGrid">
                {signalCards.map((card, index) => (
                  <article key={`${String(card.title ?? "signal")}-${index}`} className="trendSignalCard">
                    <strong>{String(card.title ?? "信号")}</strong>
                    <div>
                      {toTextList(card.signals).map((signal, signalIndex) => <span key={`${signal}-${signalIndex}`}>{signal}</span>)}
                    </div>
                    <p>{String(card.action ?? "")}</p>
                  </article>
                ))}
              </section>
            )}
            <div className="columns twoCols">
              <MiniTable title="题材分布" rows={categoryRows} fields={["name", "count", "share"]} />
              <MiniTable title="标签分布" rows={tagRows} fields={["name", "count", "share"]} />
            </div>
            <div className="columns twoCols">
              <MiniTable title="标题模式" rows={titleDetails} fields={["pattern", "hits", "use"]} />
              <MiniTable title="钩子用法" rows={hookDetails} fields={["hook", "usage"]} />
            </div>
            {evidence.canInferTrend && (
              <>
                <div className="signalRows">
                  <SignalList title="创作角度" items={toTextList(analysis.creation_angles)} />
                  <SignalList title="机会缺口" items={toTextList(analysis.opportunity_gaps)} />
                </div>
                <SignalList title="工作流建议" items={toTextList(analysis.workflow_recommendation)} />
              </>
            )}
            <MiniTable title="榜单元数据" rows={(detail.items ?? []).slice(0, 30)} fields={["rank", "title", "author", "category", "category_source", "heat"]} />
          </>
        ) : (
          <Empty text="选择趋势快照查看分析。" />
        )}
      </div>
    </section>
  );
}

function StudioPanel({
  books,
  trends,
  presets,
  projects,
  selectedProjectId,
  setSelectedProjectId,
  projectJobs,
  defaultModel,
  detail,
  graph,
  market,
  board,
  characterTasks,
  qualityDebt,
  marathonJob,
  onLoadChapter,
  onCreate,
  onPolishMaterial,
  onMaterialPlan,
  onBible,
  onPlan,
  onSavePlan,
  onDraft,
  onSaveDraft,
  onRevise,
  onRestore,
  onContinue,
  onAutoWrite,
  onStartMarathon,
  onCancelMarathon,
  onRetryMarathon,
  onDelete,
  onContext,
  onProjectSearch,
  onDeleteProject,
  onExport
}: {
  books: Book[];
  trends: TrendSnapshot[];
  presets: NovelPreset[];
  projects: Project[];
  selectedProjectId: number | null;
  setSelectedProjectId: (id: number) => void;
  projectJobs: Array<{ projectId: number; job: Job | null }>;
  defaultModel: string;
  detail: ProjectDetail | null;
  graph: LogicGraph | null;
  market: MarketReference | null;
  board: ProjectBoard | null;
  characterTasks: CharacterTaskBoard | null;
  qualityDebt: QualityDebt | null;
  marathonJob: Job | null;
  onLoadChapter: (projectId: number, chapterNo: number) => Promise<ProjectChapterDetail | null>;
  onCreate: (payload: Partial<Project>) => void;
  onPolishMaterial: (payload: {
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
    chapter_count?: number;
  }) => Promise<MaterialPolishResult | undefined> | void;
  onMaterialPlan: (payload: {
    material: string;
    title_hint?: string;
    trend_snapshot_id?: number | null;
    style_reference_book_id?: number | null;
    preset_id?: string;
    target_words?: number;
    target_chapters?: number;
  }) => void;
  onBible: (projectId: number, trendId: number | null, extra: string, presetId: string) => void;
  onPlan: (projectId: number, chapterNo: number, direction: string) => void;
  onSavePlan: (projectId: number, chapterNo: number, payload: Partial<ChapterPlan>) => void;
  onDraft: (projectId: number, chapterNo: number, rewrite: boolean, direction: string) => void;
  onSaveDraft: (projectId: number, chapterNo: number, payload: Pick<Draft, "title" | "content" | "summary">) => void;
  onRevise: (projectId: number, chapterNo: number, targetScore: number, maxRounds: number, instructions: string) => void;
  onRestore: (projectId: number, chapterNo: number, draftId: number) => void;
  onContinue: (projectId: number, startChapter: number, count: number, direction: string) => void;
  onAutoWrite: (payload: {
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
  }) => void;
  onStartMarathon: (projectId: number, payload: NovelMarathonPayload) => void;
  onCancelMarathon: (jobId: string) => void;
  onRetryMarathon: (jobId: string) => void;
  onDelete: (projectId: number, chapterNo: number) => void;
  onContext: (projectId: number, chapterNo: number, direction: string) => Promise<ChapterContext | undefined> | void;
  onProjectSearch: (
    projectId: number,
    query: string,
    beforeChapter?: number | null
  ) => Promise<{ results: ProjectSearchHit[] } | undefined> | void;
  onDeleteProject: (projectId: number) => void;
  onExport: (projectId: number) => void;
}) {
  const [form, setForm] = useState<Partial<Project>>({
    title: "",
    genre: "",
    audience: "",
    protagonist: "",
    requirements: "",
    taboo: "",
    target_words: 300000
  });
  const [materialText, setMaterialText] = useState("");
  const [materialTitle, setMaterialTitle] = useState("");
  const [worldType, setWorldType] = useState(worldOptions[0]);
  const [worldMap, setWorldMap] = useState("一座有明确阶层、势力边界和隐藏规则的城市/宗门/地区");
  const [writingStyle, setWritingStyle] = useState(styleOptions[0]);
  const [chapterCount, setChapterCount] = useState(120);
  const [polished, setPolished] = useState<MaterialPolishResult | null>(null);
  const [trendId, setTrendId] = useState<number | null>(trends[0]?.id ?? null);
  const [presetId, setPresetId] = useState("");
  const [chapterNo, setChapterNo] = useState(1);
  const [continueCount, setContinueCount] = useState(3);
  const [marathonTargetWords, setMarathonTargetWords] = useState(2_000_000);
  const [marathonMinimumChapter, setMarathonMinimumChapter] = useState(650);
  const [marathonMaxChapter, setMarathonMaxChapter] = useState(680);
  const [marathonAuditEvery, setMarathonAuditEvery] = useState(20);
  const [memory, setMemory] = useState<ProjectMemory | null>(null);
  const [memoryQuery, setMemoryQuery] = useState("");
  const [memoryHits, setMemoryHits] = useState<ProjectSearchHit[]>([]);
  const [context, setContext] = useState<ChapterContext | null>(null);
  const [direction, setDirection] = useState("");
  const [revisionTarget, setRevisionTarget] = useState(78);
  const [revisionRounds, setRevisionRounds] = useState(1);
  const [viewDraftId, setViewDraftId] = useState<number | null>(null);
  const [planEdit, setPlanEdit] = useState({ title: "", arc: "", brief: "", detailed: "" });
  const [draftEdit, setDraftEdit] = useState({ title: "", content: "", summary: "" });
  const [studioView, setStudioView] = useState<"create" | "write" | "plan" | "memory">("write");
  const [creationStep, setCreationStep] = useState(1);
  const [projectFilter, setProjectFilter] = useState("");
  const project = detail?.project;
  const isPreviewProject = project?.status === "preview";
  const selectedPlan = (detail?.plans ?? []).find((plan) => plan.chapter_no === chapterNo);
  const chapterDrafts = [...(detail?.drafts ?? [])]
    .filter((draft) => draft.chapter_no === chapterNo)
    .sort((a, b) => b.version - a.version || b.id - a.id);
  const latestDraft = chapterDrafts[0];
  const selectedDraft = chapterDrafts.find((draft) => draft.id === viewDraftId) ?? latestDraft;
  const selectedReport = [...(detail?.reports ?? [])]
    .filter((report) => report.chapter_no === chapterNo && (!selectedDraft || report.draft_id === selectedDraft.id))
    .sort((a, b) => b.id - a.id)[0];
  const selectedScenes = (detail?.scenes ?? []).filter((scene) => scene.chapter_no === chapterNo);
  const chapterNumbers = Array.from(new Set([
    ...(detail?.plans ?? []).map((item) => item.chapter_no),
    ...(detail?.drafts ?? []).map((item) => item.chapter_no),
    chapterNo
  ])).sort((a, b) => a - b).slice(-120);
  const selectedPreset = presets.find((preset) => preset.id === presetId);
  const selectedStyleBook = books.find((book) => book.id === form.style_reference_book_id);
  const targetWords = Number(form.target_words || 300000);
  const avgChapterWords = Math.max(1, Math.round(targetWords / Math.max(1, chapterCount)));
  const usableMaterial = polished?.expanded_material?.trim() || materialText.trim();
  const studioRequirements = [
    polished?.requirements_block,
    form.requirements,
    `世界类型：${worldType}`,
    `底图：${worldMap}`,
    `文风方向：${writingStyle}`,
    selectedPreset ? `题材模板：${selectedPreset.name}` : "",
    selectedStyleBook ? `参考文风：${selectedStyleBook.title}` : "参考文风：不使用作者文风样本",
    `规划规模：约 ${targetWords} 字，${chapterCount} 章，平均每章约 ${avgChapterWords} 字。`,
    "章节结构：每3-8章一个小故事，每15-30章一个大故事；持续更新事实、伏笔、人物状态和关系账本。"
  ].filter(Boolean).join("\n");
  const marathonCheckpoint = marathonJob?.checkpoint ?? {};
  const marathonActive = Boolean(marathonJob && ["queued", "running"].includes(marathonJob.status));
  const projectJobMap = useMemo(
    () => new Map(projectJobs.filter((item) => item.job).map((item) => [item.projectId, item.job as Job])),
    [projectJobs]
  );
  const visibleProjects = useMemo(() => {
    const query = projectFilter.trim().toLocaleLowerCase("zh-CN");
    return [...projects]
      .filter((item) => !query || `${item.title} ${item.genre} ${item.status}`.toLocaleLowerCase("zh-CN").includes(query))
      .sort((left, right) => {
        const leftActive = ["queued", "running"].includes(projectJobMap.get(left.id)?.status ?? "") ? 1 : 0;
        const rightActive = ["queued", "running"].includes(projectJobMap.get(right.id)?.status ?? "") ? 1 : 0;
        return rightActive - leftActive || right.id - left.id;
      });
  }, [projectFilter, projectJobMap, projects]);
  const loadedChapterKey = `${selectedPlan?.id ?? 0}:${selectedDraft?.id ?? 0}:${selectedReport?.id ?? 0}:${selectedScenes.length}`;
  const materialPayload = () => ({
    material: [
      usableMaterial,
      "",
      "【创作设置】",
      studioRequirements
    ].filter(Boolean).join("\n"),
    title_hint: materialTitle || form.title || polished?.title_candidates?.[0] || "",
    trend_snapshot_id: trendId,
    style_reference_book_id: form.style_reference_book_id ?? null,
    preset_id: presetId,
    target_words: targetWords,
    target_chapters: chapterCount
  });
  const polishPayload = () => ({
    material: materialText,
    title_hint: materialTitle || form.title || "",
    genre: form.genre || worldType,
    world_type: worldType,
    world_map: worldMap,
    writing_style: writingStyle,
    preset_id: presetId,
    trend_snapshot_id: trendId,
    style_reference_book_id: form.style_reference_book_id ?? null,
    target_words: targetWords,
    chapter_count: chapterCount
  });

  const applyPreset = () => {
    if (!selectedPreset) return;
    setForm({
      ...form,
      genre: selectedPreset.genre,
      audience: selectedPreset.audience,
      requirements: mergeText(form.requirements ?? "", presetText(selectedPreset)),
      taboo: mergeText(form.taboo ?? "", selectedPreset.taboo ?? "")
    });
  };

  useEffect(() => {
    if (!project?.id) return;
    setChapterNo(Math.max(1, Number(detail?.chapter_window?.latest || 1)));
    setContext(null);
    setMemoryHits([]);
    setMemoryQuery("");
    setDirection("");
    setViewDraftId(null);
  }, [project?.id]);

  useEffect(() => {
    if (!project?.id) return;
    const projectTarget = Math.max(10_000, Number(project.target_words || 2_000_000));
    const estimatedChapters = Math.max(1, Number(project.target_chapters || Math.ceil(projectTarget / 3000)));
    const checkpointTarget = Number(marathonCheckpoint.target_words ?? 0);
    const checkpointMinimum = Number(marathonCheckpoint.minimum_chapter ?? 0);
    const checkpointMaximum = Number(marathonCheckpoint.max_chapter ?? 0);
    setMarathonTargetWords(checkpointTarget || projectTarget);
    setChapterCount(estimatedChapters);
    setMarathonMinimumChapter(checkpointMinimum || estimatedChapters);
    setMarathonMaxChapter(checkpointMaximum || Math.max(estimatedChapters + 30, estimatedChapters));
  }, [project?.id, marathonJob?.id]);

  useEffect(() => {
    if (!project?.id || isPreviewProject) return;
    if (selectedPlan || selectedDraft || selectedReport || selectedScenes.length) return;
    onLoadChapter(project.id, chapterNo).catch(() => undefined);
  }, [project?.id, chapterNo, isPreviewProject, loadedChapterKey]);

  useEffect(() => {
    if (!project?.id) {
      setMemory(null);
      setMemoryHits([]);
      return;
    }
    if (isPreviewProject) {
      setMemory(demoMemory);
      return;
    }
    api.memory(project.id).then(setMemory).catch(() => setMemory(null));
  }, [isPreviewProject, project?.id, detail?.drafts.length]);

  useEffect(() => {
    setViewDraftId(null);
  }, [project?.id, chapterNo, latestDraft?.id]);

  useEffect(() => {
    setPlanEdit({
      title: selectedPlan?.title ?? "",
      arc: selectedPlan?.arc ?? "",
      brief: selectedPlan?.brief ?? "",
      detailed: selectedPlan?.detailed ?? ""
    });
  }, [selectedPlan?.id, selectedPlan?.title, selectedPlan?.arc, selectedPlan?.brief, selectedPlan?.detailed, chapterNo]);

  useEffect(() => {
    setDraftEdit({
      title: selectedDraft?.title ?? selectedPlan?.title ?? "",
      content: selectedDraft?.content ?? "",
      summary: selectedDraft?.summary ?? ""
    });
  }, [selectedDraft?.id, selectedDraft?.title, selectedDraft?.content, selectedDraft?.summary, selectedPlan?.title, chapterNo]);

  const openProject = (projectId: number) => {
    setSelectedProjectId(projectId);
    setStudioView("write");
  };

  return (
    <section className={`grid studio studio-${studioView}`}>
      <div className="studioModeBar">
        <div className="studioModes" role="tablist" aria-label="创作室视图">
          <button className={studioView === "create" ? "active" : ""} type="button" onClick={() => setStudioView("create")}><Wand2 size={15} /> 新建项目</button>
          <button className={studioView === "write" ? "active" : ""} type="button" onClick={() => setStudioView("write")} disabled={!project}><PenLine size={15} /> 正文编辑</button>
          <button className={studioView === "plan" ? "active" : ""} type="button" onClick={() => setStudioView("plan")} disabled={!project}><FileText size={15} /> 规划</button>
          <button className={studioView === "memory" ? "active" : ""} type="button" onClick={() => setStudioView("memory")} disabled={!project}><Network size={15} /> 记忆与质检</button>
        </div>
        <label className="studioProjectSelect">
          <span>当前项目</span>
          <select
            value={selectedProjectId ?? ""}
            onChange={(event) => {
              if (!event.target.value) return;
              openProject(Number(event.target.value));
            }}
          >
            <option value="">选择项目</option>
            {projects.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </label>
      </div>
      <aside className="studioProjectRail" aria-label="项目导航">
        <div className="studioProjectRailHead">
          <div>
            <strong>项目</strong>
            <span>{projects.length} 个</span>
          </div>
          <button className="iconButton" type="button" title="新建项目" onClick={() => setStudioView("create")}>
            <Wand2 size={16} />
          </button>
        </div>
        <label className="studioProjectSearch">
          <Search size={14} />
          <input
            aria-label="搜索项目"
            value={projectFilter}
            onChange={(event) => setProjectFilter(event.target.value)}
            placeholder="搜索项目"
          />
        </label>
        <div className="studioProjectList">
          {visibleProjects.map((item) => {
            const itemJob = projectJobMap.get(item.id);
            const completed = Number(itemJob?.checkpoint?.completed_chapters ?? 0);
            const words = Number(itemJob?.checkpoint?.total_words ?? 0);
            const status = itemJob?.status ?? item.status;
            return (
              <button
                aria-current={selectedProjectId === item.id ? "page" : undefined}
                className={selectedProjectId === item.id ? "studioProjectItem active" : "studioProjectItem"}
                data-project-id={item.id}
                key={item.id}
                type="button"
                onClick={() => openProject(item.id)}
              >
                <span className="studioProjectItemTitle">
                  <i className={`projectStatusDot status-${status}`} />
                  <strong>{item.title}</strong>
                </span>
                <span className="studioProjectItemMeta">
                  {item.model_name || defaultModel} · {projectStatusLabel(status)}
                </span>
                <span className="studioProjectItemProgress"><i style={{ width: `${Math.max(0, Math.min(100, itemJob?.progress ?? 0))}%` }} /></span>
                <small>
                  {completed ? `${completed}/${item.target_chapters || "--"} 章` : `${item.target_chapters || "--"} 章目标`}
                  {words ? ` · ${formatInteger(words)} 字` : ""}
                </small>
              </button>
            );
          })}
          {!visibleProjects.length && <span className="studioProjectEmpty">没有匹配的项目</span>}
        </div>
      </aside>
      <div className="panel studioCreatePanel">
        <section className="workflowBox">
          <div className="workflowHead">
            <h3>项目创建向导</h3>
            <span>{chapterCount}章 · {avgChapterWords}字/章</span>
          </div>
          <div className="creationSteps" role="tablist" aria-label="项目创建步骤">
            {["灵感", "世界与文风", "Skill", "大纲参数"].map((label, index) => (
              <button className={creationStep === index + 1 ? "active" : ""} type="button" key={label} onClick={() => setCreationStep(index + 1)}>
                <span>{index + 1}</span>{label}
              </button>
            ))}
          </div>

          <div className="workflowStep" hidden={creationStep !== 1}>
            <span className="stepBadge">1</span>
            <div>
              <h3>灵感输入</h3>
              <FormInput label="标题提示" value={materialTitle} onChange={setMaterialTitle} />
              <FormArea label="一段话" value={materialText} onChange={setMaterialText} />
              <button
                className="secondary full"
                onClick={async () => {
                  const result = await onPolishMaterial(polishPayload());
                  if (result) setPolished(result);
                }}
                disabled={materialText.trim().length < 5}
              >
                <Wand2 size={16} /> 优化扩展
              </button>
              {polished && (
                <div className="polishPreview">
                  <strong>{polished.core_hook || polished.title_candidates?.[0] || "扩展素材"}</strong>
                  <p>{polished.expanded_material}</p>
                  <div className="tagLine">
                    {toTextList(polished.selling_points).map((item, itemIndex) => <span key={`${item}-${itemIndex}`}>{item}</span>)}
                  </div>
                  <button className="ghost full" onClick={() => setMaterialText(polished.expanded_material)}>
                    <CheckCircle2 size={16} /> 采用扩展稿
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="workflowStep" hidden={creationStep !== 2}>
            <span className="stepBadge">2</span>
            <div>
              <h3>世界与文风</h3>
              <label className="field">
                <span>世界</span>
                <select
                  value={worldType}
                  onChange={(event) => {
                    setWorldType(event.target.value);
                    setForm({ ...form, genre: form.genre || event.target.value });
                  }}
                >
                  {worldOptions.map((option) => <option key={option} value={option}>{option}</option>)}
                </select>
              </label>
              <FormArea label="底图" value={worldMap} onChange={setWorldMap} />
              <label className="field">
                <span>写文风格</span>
                <select value={writingStyle} onChange={(event) => setWritingStyle(event.target.value)}>
                  {styleOptions.map((option) => <option key={option} value={option}>{option}</option>)}
                </select>
              </label>
            </div>
          </div>

          <div className="workflowStep" hidden={creationStep !== 3}>
            <span className="stepBadge">3</span>
            <div>
              <h3>模板与文风库</h3>
              <label className="field">
                <span>题材模板</span>
                <select value={presetId} onChange={(e) => setPresetId(e.target.value)}>
                  <option value="">自由创作</option>
                  {presets.map((preset) => (
                    <option key={preset.id} value={preset.id}>{preset.name}</option>
                  ))}
                </select>
              </label>
              <button className="secondary full" onClick={applyPreset} disabled={!selectedPreset}>
                <CheckCircle2 size={16} /> 套用模板
              </button>
              {selectedPreset && (
                <section className="presetBox">
                  <strong>{selectedPreset.name}</strong>
                  <span>{selectedPreset.genre} · {selectedPreset.audience}</span>
                  <p>{selectedPreset.selling_points.join(" / ")}</p>
                </section>
              )}
              <label className="field">
                <span>作者文风</span>
                <select value={form.style_reference_book_id ?? ""} onChange={(e) => setForm({ ...form, style_reference_book_id: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">不使用</option>
                  {books.map((book) => (
                    <option key={book.id} value={book.id}>{book.title}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>趋势快照</span>
                <select value={trendId ?? ""} onChange={(e) => setTrendId(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">不使用</option>
                  {trends.map((trend) => (
                    <option key={trend.id} value={trend.id}>{trend.source} #{trend.id}</option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          <div className="workflowStep" hidden={creationStep !== 4}>
            <span className="stepBadge">4</span>
            <div>
              <h3>大纲参数</h3>
              <div className="paramGrid">
                <label className="field">
                  <span>目标字数</span>
                  <input type="number" min={10000} step={10000} value={targetWords} onChange={(e) => setForm({ ...form, target_words: Number(e.target.value) })} />
                </label>
                <label className="field">
                  <span>章节数</span>
                  <input type="number" min={1} max={2000} value={chapterCount} onChange={(e) => setChapterCount(Number(e.target.value))} />
                </label>
              </div>
              <FormInput label="项目标题" value={form.title ?? ""} onChange={(value) => setForm({ ...form, title: value })} />
              <FormInput label="受众" value={form.audience ?? ""} onChange={(value) => setForm({ ...form, audience: value })} />
              <FormInput label="主角" value={form.protagonist ?? ""} onChange={(value) => setForm({ ...form, protagonist: value })} />
              <FormArea label="补充要求" value={form.requirements ?? ""} onChange={(value) => setForm({ ...form, requirements: value })} />
              <FormArea label="禁忌" value={form.taboo ?? ""} onChange={(value) => setForm({ ...form, taboo: value })} />
              <div className="stackedActions">
                <button
                  className="secondary full"
                  onClick={() =>
                    onCreate({
                      ...form,
                      title: form.title || materialTitle || polished?.title_candidates?.[0] || "未命名项目",
                      genre: form.genre || worldType,
                      requirements: studioRequirements,
                      target_words: targetWords,
                      target_chapters: chapterCount
                    })
                  }
                >
                  <CheckCircle2 size={16} /> 创建项目
                </button>
                <button className="secondary full" onClick={() => onMaterialPlan(materialPayload())} disabled={usableMaterial.length < 20}>
                  <Brain size={16} /> 生成圣经项目
                </button>
                <button
                  className="primary full"
                  onClick={() =>
                    onAutoWrite({
                      ...materialPayload(),
                      start_chapter: 1,
                      count: continueCount,
                      user_direction: direction
                    })
                  }
                  disabled={usableMaterial.length < 20}
                  title="自动完成项目规划、圣经、大纲、章纲、正文、记忆更新和质检"
                >
                  <PenLine size={16} /> 一键自动写作
                </button>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div className="panel wide studioProjectPanel">
        {project ? (
          <>
            <div className="panelHead projectHead">
              <div className="projectHeading">
                <h2>{project.title}</h2>
                <div className="projectMetaLine">
                  <span className={`projectStatusBadge status-${marathonJob?.status ?? project.status}`}>
                    {projectStatusLabel(marathonJob?.status ?? project.status)}
                  </span>
                  <span>{project.model_name || defaultModel}</span>
                  <span>{project.target_chapters || "--"} 章</span>
                  <span>{formatInteger(project.target_words)} 字目标</span>
                  {marathonJob?.checkpoint?.completed_chapters != null && (
                    <span>已写 {Number(marathonJob.checkpoint.completed_chapters)} 章</span>
                  )}
                </div>
              </div>
              <div className="actions">
                <button className="iconButton" type="button" title="导出项目" onClick={() => onExport(project.id)}>
                  <Download size={16} />
                </button>
                <button
                  className="iconButton dangerIcon"
                  type="button"
                  title="删除项目"
                  onClick={() => window.confirm(`确认删除项目《${project.title}》及其全部章节和记忆？`) && onDeleteProject(project.id)}
                >
                  <Trash2 size={16} />
                </button>
              </div>
            </div>
            <section className="studioPlanningView">
            <div className="planningToolbar">
              <label>
                <span>趋势依据</span>
                <select value={trendId ?? ""} onChange={(e) => setTrendId(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">不使用趋势</option>
                  {trends.map((trend) => (
                    <option key={trend.id} value={trend.id}>{trend.source} #{trend.id}</option>
                  ))}
                </select>
              </label>
              <button className="primary" type="button" onClick={() => onBible(project.id, trendId, direction, presetId)}>
                <Brain size={16} /> 重新生成圣经
              </button>
            </div>
            <MarathonControl
              job={marathonJob}
              board={board}
              targetWords={marathonTargetWords}
              minimumChapter={marathonMinimumChapter}
              maxChapter={marathonMaxChapter}
              auditEvery={marathonAuditEvery}
              onTargetWords={setMarathonTargetWords}
              onMinimumChapter={(value) => {
                setMarathonMinimumChapter(value);
                if (value > marathonMaxChapter) setMarathonMaxChapter(value);
              }}
              onMaxChapter={(value) => setMarathonMaxChapter(Math.max(marathonMinimumChapter, value))}
              onAuditEvery={setMarathonAuditEvery}
              onStart={() =>
                onStartMarathon(project.id, {
                  start_chapter: Math.max(1, Number(board?.metrics.next_chapter || chapterNo)),
                  target_words: Math.max(10_000, marathonTargetWords),
                  target_chapters: Math.max(1, Number(project.target_chapters || marathonMinimumChapter)),
                  minimum_chapter: Math.max(1, marathonMinimumChapter),
                  max_chapter: Math.max(marathonMinimumChapter, marathonMaxChapter),
                  audit_every_chapters: Math.max(0, marathonAuditEvery),
                  user_direction: direction
                })
              }
              onCancel={() => marathonJob && onCancelMarathon(marathonJob.id)}
              onRetry={() => marathonJob && onRetryMarathon(marathonJob.id)}
              active={marathonActive}
            />
            <div className="split">
              <TextBlock title="创作圣经" text={project.bible || "先生成创作圣经。"} />
              <TextBlock title="全书大纲" text={project.outline || "先生成全书大纲。"} />
            </div>
            <MarketPanel market={market} />
            <BoardPanel board={board} />
            </section>
            <section className="studioMemoryView">
            {qualityDebt && (
              <section className="qualityDebtBand" aria-label="质量债务">
                <div>
                  <span>待修章节</span>
                  <strong>{qualityDebt.summary.debt_count}</strong>
                </div>
                <div>
                  <span>严重问题</span>
                  <strong>{qualityDebt.summary.critical_count}</strong>
                </div>
                <div>
                  <span>平均质检</span>
                  <strong>{qualityDebt.summary.average_score || "--"}</strong>
                </div>
                <div>
                  <span>通过章节</span>
                  <strong>{qualityDebt.summary.passing_count}/{qualityDebt.summary.chapter_count}</strong>
                </div>
              </section>
            )}
            <CharacterTaskPanel board={characterTasks} />
            <GraphView
              title="项目逻辑图谱"
              graph={graph}
              loadFactions={selectedProjectId ? () => api.projectGraphFactions(selectedProjectId) : undefined}
            />
            <section className="searchBox">
              <div className="searchControls memoryControls">
                <input
                  value={memoryQuery}
                  onChange={(event) => setMemoryQuery(event.target.value)}
                  placeholder="检索旧章节、人物状态、伏笔、事实、关系"
                />
                <label className="inlineCheck">
                  <input type="checkbox" checked readOnly />
                  <span>只看本章前</span>
                </label>
                <button
                  className="secondary"
                  onClick={async () => {
                    const query = memoryQuery.trim() || direction.trim();
                    if (!query) return;
                    const result = await onProjectSearch(project.id, query, chapterNo);
                    setMemoryHits(result?.results ?? []);
                  }}
                >
                  <Search size={16} /> 检索记忆
                </button>
              </div>
              <div className="searchResults">
                {memoryHits.map((hit, index) => (
                  <div className="hit memoryHit" key={`${hit.kind}-${hit.source_id ?? index}`}>
                    <small>
                      {memoryKindLabel(hit.kind)} · {hit.metadata} · score {hit.score}
                    </small>
                    <p>{hit.content}</p>
                  </div>
                ))}
                {!memoryHits.length && <span className="muted">可按人物、道具、伏笔、章节事件检索项目记忆。</span>}
              </div>
            </section>
            </section>
            <section className="studioWritingView">
            <div className="chapterTools">
              {detail?.chapter_window && (
                <span className="muted chapterWindowStat">
                  窗口 {detail.chapter_window.start}-{detail.chapter_window.end} · 最新 {detail.chapter_window.latest}
                </span>
              )}
              <label className="smallField">
                <span>章节</span>
                <input type="number" min={1} value={chapterNo} onChange={(e) => setChapterNo(Number(e.target.value))} />
              </label>
              <textarea value={direction} onChange={(e) => setDirection(e.target.value)} placeholder="本章方向、想要的反转、必须出现的人物或线索" />
              <button className="secondary" onClick={() => onPlan(project.id, chapterNo, direction)}>生成章纲</button>
              <button className="primary" onClick={() => onDraft(project.id, chapterNo, false, direction)}>生成正文</button>
              <button className="secondary" onClick={() => onDraft(project.id, chapterNo, true, direction)}>重写</button>
              <label className="smallField">
                <span>目标分</span>
                <input type="number" min={50} max={95} value={revisionTarget} onChange={(e) => setRevisionTarget(Number(e.target.value))} />
              </label>
              <label className="smallField">
                <span>修订轮次</span>
                <input type="number" min={1} max={3} value={revisionRounds} onChange={(e) => setRevisionRounds(Number(e.target.value))} />
              </label>
              <button
                className="secondary"
                onClick={() => onRevise(project.id, chapterNo, revisionTarget, revisionRounds, direction)}
                disabled={!latestDraft || marathonActive}
                title={marathonActive ? "长篇任务运行时先暂停，再修订同一项目" : "根据最新质检保留剧情事实并生成修订版本"}
              >
                <Wand2 size={16} /> 质检修订
              </button>
              <label className="smallField">
                <span>连续</span>
                <input type="number" min={1} max={20} value={continueCount} onChange={(e) => setContinueCount(Number(e.target.value))} />
              </label>
              <button className="secondary" onClick={() => onContinue(project.id, chapterNo, continueCount, direction)}>续写</button>
              <button
                className="primary"
                onClick={() =>
                  onAutoWrite({
                    project_id: project.id,
                    material: materialText,
                    title_hint: materialTitle,
                    trend_snapshot_id: trendId,
                    style_reference_book_id: project.style_reference_book_id ?? null,
                    preset_id: presetId,
                    target_words: project.target_words || form.target_words || 300000,
                    target_chapters: project.target_chapters || chapterCount,
                    start_chapter: chapterNo,
                    count: continueCount,
                    user_direction: direction
                  })
                }
                title="对当前项目自动生成多章章纲、正文、记忆和质检"
              >
                自动写
              </button>
              <button
                className="secondary"
                onClick={async () => {
                  const value = await onContext(project.id, chapterNo, direction);
                  if (value) setContext(value);
                }}
              >
                上下文
              </button>
              <button
                className="danger"
                onClick={() => window.confirm(`确认删除第 ${chapterNo} 章及其事实、伏笔和质检记录？`) && onDelete(project.id, chapterNo)}
                title="删除本章"
              >
                <Trash2 size={16} />
              </button>
            </div>
            <div className="chapterWorkspace">
            <aside className="chapterNavigator" aria-label="章节导航">
              <div className="chapterNavigatorHead">
                <h3>章节</h3>
                <div>
                  <button className="iconButton" type="button" title="上一章" onClick={() => setChapterNo(Math.max(1, chapterNo - 1))}><ChevronLeft size={15} /></button>
                  <button className="iconButton" type="button" title="下一章" onClick={() => setChapterNo(chapterNo + 1)}><ChevronRight size={15} /></button>
                </div>
              </div>
              <div className="chapterNavList">
                {chapterNumbers.map((number) => {
                  const plan = (detail?.plans ?? []).find((item) => item.chapter_no === number);
                  const draft = (detail?.drafts ?? []).filter((item) => item.chapter_no === number).sort((a, b) => b.version - a.version)[0];
                  return (
                    <button className={chapterNo === number ? "active" : ""} type="button" key={number} onClick={() => setChapterNo(number)}>
                      <span>第 {number} 章</span>
                      <strong>{draft?.title || plan?.title || "未命名"}</strong>
                      <small>{draft ? `${draft.word_count} 字 · v${draft.version}` : plan ? plan.status : "未规划"}</small>
                    </button>
                  );
                })}
              </div>
            </aside>
            <section className="chapterDesk">
              <div className="deskHeader">
                <h3>第{chapterNo}章编辑台</h3>
                <span>
                  {selectedPlan ? `${selectedPlan.status} · 章纲 ${selectedPlan.quality?.score ?? "--"}分 · ` : ""}
                  {selectedDraft
                    ? `${selectedDraft.word_count} 字 · v${selectedDraft.version}${selectedDraft.id !== latestDraft?.id ? "（历史）" : "（当前）"}`
                    : "未生成正文"}
                </span>
              </div>
              <div className="deskGrid editGrid">
                <FormInput label="章节标题" value={planEdit.title} onChange={(value) => setPlanEdit({ ...planEdit, title: value })} />
                <FormInput label="故事位置" value={planEdit.arc} onChange={(value) => setPlanEdit({ ...planEdit, arc: value })} />
                <FormArea label="大致剧情走向" value={planEdit.brief} onChange={(value) => setPlanEdit({ ...planEdit, brief: value })} />
                <FormArea label="细纲" value={planEdit.detailed} onChange={(value) => setPlanEdit({ ...planEdit, detailed: value })} />
              </div>
              <button className="secondary" onClick={() => onSavePlan(project.id, chapterNo, planEdit)}>保存章纲</button>
              <MiniTable title="本章场景卡" rows={selectedScenes} fields={["scene_index", "title", "goal", "outcome", "status"]} />
              <div className="draftEditor">
                {chapterDrafts.length > 0 && (
                  <div className="draftVersionBar">
                    <label>
                      <span>正文版本</span>
                      <select
                        value={selectedDraft?.id ?? ""}
                        onChange={(event) => setViewDraftId(Number(event.target.value))}
                      >
                        {chapterDrafts.map((draft) => (
                          <option key={draft.id} value={draft.id}>
                            v{draft.version} · {draft.word_count}字{draft.id === latestDraft?.id ? " · 当前" : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      className="secondary"
                      type="button"
                      disabled={!selectedDraft || selectedDraft.id === latestDraft?.id || marathonActive}
                      onClick={() =>
                        selectedDraft &&
                        window.confirm(`确认把第 ${chapterNo} 章 v${selectedDraft.version} 恢复为新的当前版本？`) &&
                        onRestore(project.id, chapterNo, selectedDraft.id)
                      }
                      title={marathonActive ? "长篇任务运行时不能恢复同一项目章节" : "保留全部历史，并把所选旧稿恢复为新版本"}
                    >
                      <RotateCcw size={16} /> 恢复此版
                    </button>
                  </div>
                )}
                <FormInput label="正文标题" value={draftEdit.title} onChange={(value) => setDraftEdit({ ...draftEdit, title: value })} />
                <FormArea label="章节摘要" value={draftEdit.summary} onChange={(value) => setDraftEdit({ ...draftEdit, summary: value })} />
                <label className="field">
                  <span>正文</span>
                  <textarea
                    className="manuscript"
                    value={draftEdit.content}
                    onChange={(event) => setDraftEdit({ ...draftEdit, content: event.target.value })}
                    placeholder="生成或粘贴本章正文后保存为新版本。"
                  />
                </label>
                <button
                  className="primary"
                  onClick={() => onSaveDraft(project.id, chapterNo, draftEdit)}
                  disabled={!draftEdit.content.trim()}
                  title="保存为新版本，并同步更新记忆账本与AI质检"
                >
                  保存并质检
                </button>
              </div>
            </section>
            <aside className="chapterContextRail" aria-label="本章上下文与质检">
              <section>
                <div className="contextRailHead"><span>本章状态</span><strong>{selectedReport?.score ?? "--"} 分</strong></div>
                <dl>
                  <div><dt>场景卡</dt><dd>{selectedScenes.length}</dd></div>
                  <div><dt>事实记忆</dt><dd>{memory?.facts.length ?? 0}</dd></div>
                  <div><dt>开放伏笔</dt><dd>{memory?.clues.filter((item) => String(item.status).toLowerCase() !== "closed").length ?? 0}</dd></div>
                  <div><dt>上下文</dt><dd>{context?.compiled_context ? `${context.compiled_context.estimated_tokens} token` : "未编译"}</dd></div>
                </dl>
              </section>
              <section>
                <h3>质检问题</h3>
                <ul>
                  {toTextList(selectedReport?.report?.issues).slice(0, 6).map((item) => <li key={item}>{item}</li>)}
                  {!toTextList(selectedReport?.report?.issues).length && <li className="muted">当前版本没有记录问题。</li>}
                </ul>
              </section>
              <section>
                <h3>修订建议</h3>
                <ul>
                  {toTextList(selectedReport?.report?.suggestions).slice(0, 6).map((item) => <li key={item}>{item}</li>)}
                  {!toTextList(selectedReport?.report?.suggestions).length && <li className="muted">生成质检后显示建议。</li>}
                </ul>
              </section>
              {context?.compiled_context && (
                <section>
                  <h3>取材预算</h3>
                  <dl>
                    <div><dt>预算</dt><dd>{context.compiled_context.token_budget}</dd></div>
                    <div><dt>预计</dt><dd>{context.compiled_context.estimated_tokens}</dd></div>
                    <div><dt>已选资料</dt><dd>{context.compiled_context.manifest.filter((item) => item.included).length}</dd></div>
                    <div><dt>裁剪</dt><dd>{context.compiled_context.truncated ? "是" : "否"}</dd></div>
                  </dl>
                </section>
              )}
            </aside>
            </div>
            </section>
            <section className="studioPlanningView">
            <div className="columns twoCols">
              <MiniTable title="故事线" rows={detail?.arcs ?? []} fields={["arc_type", "title", "chapter_start", "chapter_end", "payoff"]} />
              <MiniTable title="场景卡" rows={(detail?.scenes ?? []).slice(-16)} fields={["chapter_no", "scene_index", "title", "outcome", "status"]} />
            </div>
            </section>
            <section className="studioMemoryView">
            <div className="columns twoCols">
              <MiniTable title="人物" rows={detail?.characters ?? []} fields={["name", "role", "state"]} />
              <MiniTable title="关系" rows={detail?.relations ?? []} fields={["source_name", "relation_type", "target_name"]} />
            </div>
            </section>
            <section className="studioPlanningView">
            <div className="columns twoCols">
              <MiniTable title="章纲" rows={detail?.plans ?? []} fields={["chapter_no", "title", "status"]} />
              <MiniTable title="草稿" rows={detail?.drafts ?? []} fields={["chapter_no", "title", "word_count", "version"]} />
            </div>
            </section>
            <section className="studioMemoryView">
            {memory && (
              <div className="columns twoCols">
                <MiniTable title="事实账本" rows={memory.facts.slice(-12)} fields={["chapter_no", "fact_type", "content"]} />
                <MiniTable title="伏笔账本" rows={memory.clues.slice(-12)} fields={["introduced_chapter", "status", "content"]} />
              </div>
            )}
            {context?.compiled_context && (
              <div className="contextBudget">
                <div className="sourceLedger">
                  <span><b>{context.compiled_context.estimated_tokens}</b> 预计 token</span>
                  <span><b>{context.compiled_context.token_budget}</b> 上限</span>
                  <span><b>{context.compiled_context.manifest.filter((item) => item.included).length}</b> 已选资料</span>
                  <span><b>{context.compiled_context.truncated ? "是" : "否"}</b> 发生裁剪</span>
                </div>
                <MiniTable title="上下文取材清单" rows={context.compiled_context.manifest} fields={["name", "included_chars", "priority", "truncated"]} />
              </div>
            )}
            </section>
          </>
        ) : selectedProjectId ? (
          <div className="studioProjectLoading"><Loader2 className="spin" size={18} /><span>正在加载项目...</span></div>
        ) : (
          <Empty text="创建或选择写作项目。" />
        )}
      </div>
    </section>
  );
}

function WritingWorkflowReference() {
  return (
    <section className="workflowReference">
      <div className="workflowHead">
        <h3>方案参考</h3>
        <span>多轮 + 记忆 + RAG</span>
      </div>
      <div className="referenceList">
        {writingWorkflowRefs.map((item) => (
          <div key={item.name}>
            <strong>{item.name}</strong>
            <p>{item.point}</p>
          </div>
        ))}
      </div>
      <div className="referenceDecision">
        <strong>采用方案</strong>
        <p>超长文本先拆分，后台多次总结，再聚合成圣经、故事线和文风卡；写正文时按项目记忆/RAG 取相关片段，避免单次模型吃超大文。</p>
      </div>
    </section>
  );
}


function FormInput({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

function FormArea({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="field">
      <span>{label}</span>
      <textarea value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

function Metrics({ items }: { items: Array<[string, string | number]> }) {
  return (
    <div className="metrics">
      {items.map(([label, value]) => (
        <div key={label}>
          <span>{label}</span>
          <strong>{value}</strong>
        </div>
      ))}
    </div>
  );
}

function TextBlock({ title, text, tall = false }: { title: string; text: string; tall?: boolean }) {
  return (
    <section className={tall ? "textBlock tall" : "textBlock"}>
      <h3>{title}</h3>
      <p>{text}</p>
    </section>
  );
}

function JsonBlock({ title, data }: { title: string; data: unknown }) {
  return (
    <section className="textBlock">
      <h3>{title}</h3>
      <pre>{JSON.stringify(data ?? {}, null, 2)}</pre>
    </section>
  );
}

function BookStyleOverview({ data }: { data: Record<string, unknown> }) {
  const strategy = (data.analysis_strategy ?? {}) as Record<string, unknown>;
  const plotArcs = toTextList(data.plot_arcs);
  const logicNotes = toTextList(data.logic_notes);
  const lessons = toTextList(data.writing_lessons);
  return (
    <>
      <BookCoreOverview data={data} />
      <section className="styleProfileBox">
        <h3>拆书策略与结构</h3>
        <div className="styleMeta">
          <span>模式：{String(strategy.mode ?? "自动")}</span>
          <span>深度：{String(strategy.depth ?? "标准")}</span>
          <span>分段：{String(strategy.chunk_chars ?? "--")} 字</span>
          <span>阶段：{String(strategy.arc_chapters ?? "--")} 章</span>
        </div>
        <div className="styleProfileGrid">
          <SignalList title="剧情线" items={plotArcs} />
          <SignalList title="逻辑" items={logicNotes} />
          <SignalList title="方法" items={lessons} />
        </div>
      </section>
    </>
  );
}

function BookStyleSkill({ data, profile }: { data: Record<string, unknown>; profile?: StyleProfile }) {
  const authorStyle = (data.author_style ?? {}) as Record<string, unknown>;
  const reusableSkill = (data.reusable_skill ?? {}) as Record<string, unknown>;
  const strategy = (data.analysis_strategy ?? {}) as Record<string, unknown>;
  const hasData = Boolean(profile || Object.keys(authorStyle).length || Object.keys(reusableSkill).length);
  if (!hasData) return <Empty text="当前分析版本尚未产出文风 Skill。" />;
  return (
    <section className="styleSkillView">
      <div className="styleSkillMeta">
        <span><small>分析模式</small><strong>{String(strategy.mode ?? "未记录")}</strong></span>
        <span><small>节奏</small><strong>{profile?.pacing || String(authorStyle.pacing ?? "未提炼")}</strong></span>
        <span><small>叙述声音</small><strong>{profile?.tone || String(authorStyle.voice ?? "未提炼")}</strong></span>
        <span><small>句式</small><strong>{profile?.sentence || String(authorStyle.narration ?? "未提炼")}</strong></span>
      </div>
      <div className="styleSkillGrid">
        <SignalList title="章节钩子" items={profile?.hooks ?? toTextList(authorStyle.signature_moves)} />
        <SignalList title="冲突组织" items={profile?.conflicts ?? []} />
        <SignalList title="读者奖励" items={profile?.reader_rewards ?? []} />
        <SignalList title="写作方法" items={profile?.lessons ?? toTextList(reusableSkill.steps)} />
      </div>
      <div className="skillDefinition">
        <div><span>Skill 名称</span><strong>{String(reusableSkill.name ?? "未命名文风 Skill")}</strong></div>
        <div><span>适用场景</span><p>{String(reusableSkill.use_when ?? "未记录")}</p></div>
        <div><span>避免事项</span><p>{toTextList(reusableSkill.avoid).join("；") || "未记录"}</p></div>
      </div>
      {!!String(reusableSkill.prompt_template ?? "").trim() && (
        <details className="skillPromptDisclosure">
          <summary>提示词模板</summary>
          <p>{String(reusableSkill.prompt_template)}</p>
        </details>
      )}
    </section>
  );
}

function BookCoreOverview({ data }: { data: Record<string, unknown> }) {
  const story = (data.story_overview ?? {}) as Record<string, unknown>;
  const emotion = (data.protagonist_emotional_story ?? {}) as Record<string, unknown>;
  const world = (data.worldbuilding ?? {}) as Record<string, unknown>;
  const goldenFinger = (data.golden_finger ?? {}) as Record<string, unknown>;
  const authorStyle = (data.author_style ?? {}) as Record<string, unknown>;
  const reusableSkill = (data.reusable_skill ?? {}) as Record<string, unknown>;
  const hasCore = [story, emotion, world, goldenFinger, authorStyle, reusableSkill].some((item) => Object.keys(item).length);
  if (!hasCore) return null;
  return (
    <section className="styleProfileBox">
      <h3>主编核心拆书卡</h3>
      <div className="coreGrid">
        <CoreCard title="讲了什么故事" rows={[
          ["故事", story.what_story],
          ["类型", story.story_type],
          ["冲突", story.core_conflict],
          ["承诺", story.reader_promise],
        ]} />
        <CoreCard title="主角情感故事" rows={[
          ["主角", emotion.protagonist],
          ["外在目标", emotion.outer_goal],
          ["内在需求", emotion.inner_need],
          ["情感弧", emotion.emotional_arc],
          ["关键关系", toTextList(emotion.key_relationships).join("；")],
        ]} />
        <CoreCard title="世界观" rows={[
          ["类型", world.world_type],
          ["规则", toTextList(world.rules).join("；")],
          ["势力", world.power_structure],
          ["质感", world.daily_texture],
          ["新鲜点", world.freshness],
        ]} />
        <CoreCard title="金手指" rows={[
          ["名称", goldenFinger.name],
          ["触发", goldenFinger.trigger],
          ["规则", toTextList(goldenFinger.rules).join("；")],
          ["代价", toTextList(goldenFinger.costs).join("；")],
          ["功能", goldenFinger.story_function],
        ]} />
        <CoreCard title="作者文风" rows={[
          ["声音", authorStyle.voice],
          ["叙述", authorStyle.narration],
          ["对话", authorStyle.dialogue],
          ["节奏", authorStyle.pacing],
          ["标志写法", toTextList(authorStyle.signature_moves).join("；")],
        ]} />
        <CoreCard title="可复用 Skill" rows={[
          ["名称", reusableSkill.name],
          ["使用场景", reusableSkill.use_when],
          ["步骤", toTextList(reusableSkill.steps).join("；")],
          ["避坑", toTextList(reusableSkill.avoid).join("；")],
        ]} />
      </div>
      {!!String(reusableSkill.prompt_template ?? "").trim() && (
        <div className="skillPrompt">
          <strong>Skill 提示词模板</strong>
          <p>{String(reusableSkill.prompt_template)}</p>
        </div>
      )}
    </section>
  );
}

function CoreCard({ title, rows }: { title: string; rows: Array<[string, unknown]> }) {
  return (
    <article className="coreCard">
      <strong>{title}</strong>
      {rows.filter(([, value]) => String(value ?? "").trim()).map(([label, value]) => (
        <p key={label}><span>{label}</span>{String(value)}</p>
      ))}
    </article>
  );
}

function StageBreakdown({ data }: { data: Record<string, unknown> }) {
  const arcs = toRecordList(data.arc_summaries).length ? toRecordList(data.arc_summaries) : toRecordList(data.final_arc_summaries);
  if (!arcs.length) return null;
  return (
    <section className="stageBox">
      <h3>阶段拆解</h3>
      <div className="stageGrid">
        {arcs.slice(0, 18).map((arc, index) => (
          <article className="stageCard" key={index}>
            <div>
              <strong>{String(arc.title ?? `阶段 ${index + 1}`)}</strong>
              <span>第{String(arc.chapter_start ?? "?")}-{String(arc.chapter_end ?? "?")}章</span>
            </div>
            <p>{String(arc.summary ?? "")}</p>
            {!!toTextList(arc.open_clues).length && <small>伏笔：{toTextList(arc.open_clues).slice(0, 3).join("；")}</small>}
          </article>
        ))}
      </div>
    </section>
  );
}

function GraphView({
  title,
  graph,
  loadFactions
}: {
  title: string;
  graph: LogicGraph | null;
  loadFactions?: () => Promise<GraphFactions>;
}) {
  const nodes = graph?.nodes ?? [];
  const edges = graph?.edges ?? [];
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const summary = graph?.summary ?? {};
  const analysis = graph?.analysis;

  const [factions, setFactions] = useState<GraphFactions | null>(null);
  const [factionsLoading, setFactionsLoading] = useState(false);
  const [factionsError, setFactionsError] = useState<string | null>(null);

  // 图谱数据变化时清空已生成的阵营解读，避免张冠李戴
  useEffect(() => {
    setFactions(null);
    setFactionsError(null);
    setFactionsLoading(false);
  }, [graph]);

  const onLoadFactions = async () => {
    if (!loadFactions) return;
    setFactionsLoading(true);
    setFactionsError(null);
    try {
      setFactions(await loadFactions());
    } catch (error) {
      setFactionsError(error instanceof Error ? error.message : String(error));
    } finally {
      setFactionsLoading(false);
    }
  };

  return (
    <section className="graphBox">
      <div className="graphHead">
        <h3>{title}</h3>
        <div className="graphStats">
          {Object.entries(summary).map(([key, value]) => (
            <span key={key}>{graphLabel(key)} {value}</span>
          ))}
        </div>
      </div>
      {nodes.length ? (
        <>
          <div className="graphGrid">
            <div className="nodeCloud">
              {nodes.slice(0, 36).map((node) => (
                <span key={node.id} className={`nodePill ${node.kind}`} title={JSON.stringify(node.meta ?? {})}>
                  {node.label}
                </span>
              ))}
            </div>
            <div className="edgeList">
              {edges.slice(0, 28).map((edge, index) => (
                <div key={`${edge.source}-${edge.target}-${index}`} className="edgeRow">
                  <strong>{nodeById.get(edge.source)?.label ?? edge.source}</strong>
                  <span>{edge.label}</span>
                  <strong>{nodeById.get(edge.target)?.label ?? edge.target}</strong>
                </div>
              ))}
              {!edges.length && <span className="muted">暂无边关系</span>}
            </div>
          </div>
          {analysis && analysis.available && (
            <div className="graphAnalysis">
              {analysis.key_characters.length > 0 && (
                <div className="analysisBlock">
                  <h4>核心人物 <span className="muted">PageRank 中心度</span></h4>
                  <div className="rankRow">
                    {analysis.key_characters.slice(0, 10).map((person) => (
                      <span key={person.name} className="rankPill" title={`连接数 ${person.degree}`}>
                        {person.name}<em>{person.centrality.toFixed(3)}</em>
                      </span>
                    ))}
                  </div>
                </div>
              )}
              {analysis.bridges.length > 0 && (
                <div className="analysisBlock">
                  <h4>桥接人物 <span className="muted">连接不同势力的枢纽</span></h4>
                  <div className="rankRow">
                    {analysis.bridges.map((bridge) => (
                      <span key={bridge.name} className="rankPill bridge">
                        {bridge.name}<em>{bridge.bridge_score.toFixed(3)}</em>
                      </span>
                    ))}
                  </div>
                </div>
              )}
              {analysis.communities.length > 0 && (() => {
                const displayFactions = factions?.factions ?? analysis.communities.map((community) => ({
                  id: community.id,
                  core: community.core,
                  size: community.size,
                  members: community.members,
                  label: `${community.core || "未知"}一系`,
                  role: "",
                  summary: ""
                }));
                return (
                  <div className="analysisBlock">
                    <h4>
                      人物势力
                      <span className="muted">
                        {communityMethodLabel(analysis.metrics.community_method)} · {displayFactions.length} 个势力{factions ? " · AI 解读" : ""}
                      </span>
                      {loadFactions && (
                        <button className="ghost factionBtn" onClick={onLoadFactions} disabled={factionsLoading}>
                          {factionsLoading ? "生成中…" : factions ? "重新解读" : "AI 阵营解读"}
                        </button>
                      )}
                    </h4>
                    {factionsError && <p className="muted">阵营解读失败：{factionsError}</p>}
                    <div className="communityGrid">
                      {displayFactions.map((faction) => (
                        <div key={faction.id} className="communityCard">
                          <div className="communityHead">
                            <strong>{faction.label || `${faction.core || "未知"}一系`}</strong>
                            <span className="muted">{faction.size} 人</span>
                          </div>
                          {faction.role && <div className="communityRole">{faction.role}</div>}
                          {faction.summary && <p className="communitySummary">{faction.summary}</p>}
                          <div className="memberRow">
                            {faction.members.slice(0, 10).map((member) => (
                              <span key={member} className={`memberPill ${member === faction.core ? "core" : ""}`}>
                                {member}
                              </span>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })()}
            </div>
          )}
        </>
      ) : (
        <Empty text="完成拆书或生成项目记忆后会出现图谱。" />
      )}
    </section>
  );
}

function MarketPanel({ market }: { market: MarketReference | null }) {
  if (!market) {
    return <section className="marketBox"><Empty text="选择趋势快照后会生成项目趋势参考。" /></section>;
  }
  return (
    <section className="marketBox">
      <div className="marketHead">
        <h3>趋势创作参考</h3>
        <strong>{market.trend_fit_score}分</strong>
      </div>
      <div className="marketMeta">
        <span>{market.snapshot ? `${market.snapshot.source} #${market.snapshot.id}` : "暂无趋势快照"}</span>
        {market.snapshot && <span>{market.snapshot.sample_size} 条样本</span>}
      </div>
      <div className="signalRows">
        <SignalList title="已命中" items={market.matched_signals} />
        <SignalList title="可补强" items={market.missing_signals} />
      </div>
      <ul className="adviceList">
        {market.writing_advice.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

function BoardPanel({ board }: { board: ProjectBoard | null }) {
  if (!board) {
    return <section className="boardBox"><Empty text="生成故事线或章节后会出现阶段看板。" /></section>;
  }
  const metrics = board.metrics;
  const activeArc = board.active_arc ?? {};
  const activeSmall = board.active_small_story ?? {};
  return (
    <section className="boardBox">
      <div className="boardHead">
        <h3>阶段看板</h3>
        <span>下一章：第{metrics.next_chapter}章</span>
      </div>
      <div className="boardMetrics">
        <div>
          <span>正文</span>
          <strong>{metrics.draft_count}/{metrics.estimated_target_chapters}章</strong>
        </div>
        <div>
          <span>字数</span>
          <strong>{metrics.total_words}/{metrics.target_words || "-"}</strong>
        </div>
        <div>
          <span>开放伏笔</span>
          <strong>{metrics.open_clue_count}</strong>
        </div>
      </div>
      <div className="boardFocus">
        <div>
          <span>当前大故事</span>
          <strong>{String(activeArc.title ?? "未命中")}</strong>
          <p>{String(activeArc.goal ?? "继续推进主线目标。")}</p>
        </div>
        <div>
          <span>当前小故事</span>
          <strong>{String(activeSmall.title ?? "未命中")}</strong>
          <p>第{String(activeSmall.chapter_start ?? "?")}-{String(activeSmall.chapter_end ?? "?")}章 · {String(activeSmall.completion ?? 0)}%</p>
        </div>
      </div>
      <div className="boardLists">
        <SignalList title="下一步" items={board.next_actions} />
        <SignalList title="风险" items={board.risks} />
      </div>
      <div className="columns twoCols">
        <MiniTable title="大故事进度" rows={board.arcs.slice(0, 8)} fields={["status", "title", "completion", "next_chapter"]} />
        <MiniTable title="小故事节奏" rows={board.small_stories.slice(0, 8)} fields={["status", "title", "chapter_start", "chapter_end"]} />
      </div>
    </section>
  );
}

function CharacterTaskPanel({ board }: { board: CharacterTaskBoard | null }) {
  if (!board) {
    return <section className="taskBox"><Empty text="生成或保存人物记忆后会出现人物任务分配。" /></section>;
  }
  return (
    <section className="taskBox">
      <div className="boardHead">
        <h3>人物任务分配</h3>
        <span>{board.tasks.length} 人物</span>
      </div>
      <div className="taskGrid">
        {board.tasks.slice(0, 8).map((task) => (
          <article key={task.name} className={task.risk ? "taskCard risk" : "taskCard"}>
            <div>
              <strong>{task.name}</strong>
              <span>{task.role || "人物"} · {task.arc_focus || "主线"}</span>
            </div>
            <p>{task.narrative_task}</p>
            <small>{task.next_use}</small>
            {task.risk && <em>{task.risk}</em>}
          </article>
        ))}
        {!board.tasks.length && <Empty text="暂无人物任务。" />}
      </div>
      <div className="taskActions">
        {board.next_actions.slice(0, 4).map((item, index) => (
          <span key={index}>{item}</span>
        ))}
      </div>
    </section>
  );
}

function SignalList({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="signalGroup">
      <span>{title}</span>
      <div>
        {items.slice(0, 10).map((item, index) => (
          <strong key={`${item}-${index}`}>{item}</strong>
        ))}
        {!items.length && <em>暂无</em>}
      </div>
    </div>
  );
}

function toRecordList(value: unknown): Array<Record<string, unknown>> {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Record<string, unknown> => !!item && typeof item === "object" && !Array.isArray(item));
}

function toTextList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => {
      if (typeof item === "string") return item;
      if (item && typeof item === "object") {
        const record = item as Record<string, unknown>;
        return String(record.title ?? record.summary ?? record.content ?? record.goal ?? "");
      }
      return String(item ?? "");
    })
    .filter(Boolean)
    .slice(0, 12);
}

function graphLabel(key: string) {
  return {
    characters: "人物",
    relations: "关系",
    facts: "事实",
    clues: "伏笔",
    arcs: "故事线",
    scenes: "场景"
  }[key] ?? key;
}

function communityMethodLabel(method: string) {
  return {
    leiden: "Leiden 社区检测",
    modularity: "模块度社区检测"
  }[method] ?? "社区检测";
}

function memoryKindLabel(kind: string) {
  return {
    project: "项目",
    chapter_plan: "章纲",
    draft: "草稿",
    fact: "事实",
    clue: "伏笔",
    character: "人物",
    relation: "关系"
  }[kind] ?? kind;
}

function projectStatusLabel(value: string) {
  return ({
    queued: "排队中",
    running: "生成中",
    writing: "写作中",
    outlined: "已规划",
    created: "待规划",
    completed: "已完成",
    done: "已完成",
    failed: "失败",
    cancelled: "已取消",
    interrupted: "已中断",
    preview: "预览"
  } as Record<string, string>)[value] ?? value;
}

function presetText(preset: NovelPreset) {
  const structure = preset.story_structure ?? {};
  return [
    `题材模板：${preset.name}`,
    `核心卖点：${preset.selling_points.join("、")}`,
    preset.opening_hooks?.length ? `开篇钩子：${preset.opening_hooks.join("、")}` : "",
    preset.reader_rewards?.length ? `读者奖励：${preset.reader_rewards.join("、")}` : "",
    structure.major_arc ? `大故事：${structure.major_arc}` : "",
    structure.small_story ? `小故事：${structure.small_story}` : "",
    structure.chapter ? `单章：${structure.chapter}` : "",
    preset.requirements ? `写作要求：${preset.requirements}` : "",
    preset.style_prompt ? `文风方向：${preset.style_prompt}` : ""
  ].filter(Boolean).join("\n");
}

function mergeText(current: string, addition: string) {
  if (!addition.trim()) return current;
  if (!current.trim()) return addition;
  if (current.includes(addition)) return current;
  return `${current.trim()}\n\n${addition}`;
}

function formatBytes(value: number) {
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  if (value < 1024) return `${Math.round(value)} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 * 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  return `${(value / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}

function providerSuccessRate(metrics: SystemMetrics | null, status: LlmStatus | null) {
  const requests = metrics?.provider.request_count ?? status?.provider_metrics?.request_count ?? 0;
  const failures = metrics?.provider.failure_count ?? status?.provider_metrics?.failure_count ?? 0;
  return requests ? Math.max(0, Math.round(((requests - failures) / requests) * 100)) : 0;
}

function formatProviderRequestTime(metrics: SystemMetrics | null, status: LlmStatus | null) {
  const value = metrics?.provider.last_request?.at ?? status?.provider_metrics?.last_request?.at;
  if (!value) return "--";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "--" : date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function MiniTable({ title, rows, fields }: { title: string; rows: Array<Record<string, unknown>>; fields: string[] }) {
  return (
    <section className="mini">
      <h3>{title}</h3>
      <div className="miniRows">
        {rows.map((row, idx) => (
          <div className="miniRow" key={idx}>
            {fields.map((field) => (
              <span key={field}>{String(row[field] ?? "")}</span>
            ))}
          </div>
        ))}
        {!rows.length && <span className="muted">暂无数据</span>}
      </div>
    </section>
  );
}

function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>;
}

function tabTitle(tab: Tab) {
  return {
    home: "WriteFast",
    books: "拆书库",
    trends: "趋势雷达",
    "trends-overview": "总数据",
    studio: "创作室",
    quality: "AI质检",
    settings: "API配置"
  }[tab];
}

function trendKindLabel(kind?: string) {
  switch (kind) {
    case "live": return "实时抓取";
    case "imported": return "导入数据";
    case "sample": return "内置样本";
    case "failed": return "抓取失败";
    default: return "历史快照";
  }
}

function trendHealthLabel(value: string) {
  return ({
    healthy: "正常",
    stale: "已过期",
    failing: "最近失败",
    never: "未成功"
  } as Record<string, string>)[value] ?? value;
}

function formatSearchMetadata(hit: BookSearchHit) {
  if (typeof hit.metadata === "string") return hit.metadata;
  const citation = hit.citation;
  if (citation) {
    return `${hit.retrieval || "hybrid"} · 第${citation.chapter_id || "?"}章 · 片段${citation.chunk_id || "?"} · ${Number(hit.score || 0).toFixed(3)}`;
  }
  return Object.entries(hit.metadata || {}).map(([key, value]) => `${key}=${String(value)}`).join(" · ");
}

function contextDisplayData(context: ChapterContext) {
  if (!context.compiled_context) return context;
  return {
    ...context,
    compiled_context: {
      ...context.compiled_context,
      text: `[已编译 ${context.compiled_context.characters} 字，正文预览省略]`
    }
  };
}

function tabSubtitle(tab: Tab) {
  return {
    home: "AI 长篇小说指挥台，把素材、文风、趋势、记忆和连续写作放在同一条流水线。",
    books: "上传授权文本，拆解文风、剧情、人物、事实和伏笔。",
    trends: "读取公开榜单元数据或导入 CSV，分析单个平台的市场信号。",
    "trends-overview": "汇总所有已抓取平台的数据，展示全局趋势和跨平台对比。",
    studio: "分阶段生成创作圣经、全书大纲、章纲、细纲和正文。",
    quality: "检查主题贴合、人物动机、上下文连续性和节奏问题。",
    settings: "配置 DeepSeek、OpenAI 或其他 OpenAI 兼容接口，保存后用于拆书和创作。"
  }[tab];
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 2000,
      refetchOnWindowFocus: false
    }
  }
});

createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </BrowserRouter>
);
