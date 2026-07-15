import { expect, test, type Page, type Route } from "@playwright/test";

const emptyGraph = { nodes: [], edges: [], summary: {} };
const project = {
  id: 1,
  title: "旧街铜钱",
  genre: "东方玄幻",
  audience: "连载读者",
  protagonist: "林澈",
  requirements: "强钩子",
  taboo: "无铺垫反转",
  target_words: 300000,
  target_chapters: 120,
  style_reference_book_id: 1,
  bible: "项目圣经",
  outline: "全书大纲",
  planning: {},
  plan_version: 1,
  status: "writing"
};
const drafts = [
  { id: 11, project_id: 1, chapter_no: 1, title: "旧版", content: "旧版正文", summary: "旧摘要", word_count: 4, version: 1, generation: {} },
  { id: 12, project_id: 1, chapter_no: 1, title: "雨夜来客", content: "雨夜里，林澈握紧铜钱。", summary: "巡夜司逼近。", word_count: 13, version: 2, generation: {} }
];
const report = {
  id: 21,
  project_id: 1,
  chapter_no: 1,
  draft_id: 12,
  score: 62,
  report: {
    dimensions: {
      coherence: { score: 68, comment: "因果尚可" },
      character_consistency: { score: 70, comment: "人物稳定" },
      pacing: { score: 55, comment: "开场偏慢" },
      prose: { score: 65, comment: "表达可压缩" },
      theme_fit: { score: 72, comment: "符合设定" },
      originality: { score: 80, comment: "未见照搬" }
    },
    issues: ["开场冲突不足"],
    suggestions: ["提前巡夜司敲门"]
  }
};

test("upload, analyze, revision and restore workflows call durable APIs", async ({ page }) => {
  const calls = await installWorkspaceApi(page);
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/?tab=books");
  await expect(page.getByRole("heading", { name: "授权文本" })).toBeVisible();

  await page.locator('input[type="file"][accept*=".txt"]').setInputFiles({
    name: "上传测试书.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("第一章 雨夜\n这是测试正文。", "utf8")
  });
  await expect(page.getByRole("heading", { name: "上传测试书" })).toBeVisible();
  await page.getByRole("button", { name: /开始拆书/ }).click();
  await expect.poll(() => calls.analyze).toBe(1);

  await page.getByRole("button", { name: "创作室", exact: true }).click();
  await expect(page.getByRole("heading", { name: "旧街铜钱" })).toBeVisible();
  await expect(page.getByText("正文版本")).toBeVisible();
  await page.getByRole("button", { name: /质检修订/ }).click();
  await expect.poll(() => calls.revise).toBe(1);

  await page.getByLabel("正文版本").selectOption("11");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: /恢复此版/ }).click();
  await expect.poll(() => calls.restore).toBe(1);

  await page.getByRole("button", { name: "AI质检", exact: true }).click();
  await expect(page.getByRole("heading", { name: "质量债务" })).toBeVisible();
  await expect(page.locator(".qualityDebtRow p", { hasText: "开场冲突不足" })).toBeVisible();
  await page.getByTitle("按质检报告自动修订").click();
  await expect.poll(() => calls.revise).toBe(2);
});

async function installWorkspaceApi(page: Page) {
  const calls = { analyze: 0, revise: 0, restore: 0 };
  let book = makeBook(1, "测试原书");
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();

    if (method === "POST" && path === "/api/books/upload") {
      book = makeBook(2, "上传测试书");
      return reply(route, book);
    }
    if (method === "POST" && /^\/api\/books\/\d+\/analyze$/.test(path)) {
      calls.analyze += 1;
      return reply(route, job("analysis", "book_analysis"));
    }
    if (method === "POST" && path.endsWith("/revision-job")) {
      calls.revise += 1;
      return reply(route, job(`revision-${calls.revise}`, "revise_chapter"));
    }
    if (method === "POST" && path.endsWith("/restore-job")) {
      calls.restore += 1;
      return reply(route, job("restore", "restore_draft"));
    }

    if (path === "/api/books") return reply(route, [book]);
    if (/^\/api\/books\/\d+$/.test(path)) return reply(route, bookDetail(book));
    if (/^\/api\/books\/\d+\/graph$/.test(path)) return reply(route, emptyGraph);
    if (path === "/api/trends") return reply(route, [trend]);
    if (path === "/api/trends/overview") return reply(route, trendOverview);
    if (path === "/api/trends/1") return reply(route, trend);
    if (path === "/api/projects") return reply(route, [project]);
    if (path === "/api/projects/1") return reply(route, projectDetail);
    if (path === "/api/projects/1/graph") return reply(route, emptyGraph);
    if (path === "/api/projects/1/market") return reply(route, market);
    if (path === "/api/projects/1/board") return reply(route, board);
    if (path === "/api/projects/1/character-tasks") return reply(route, characterTasks);
    if (path === "/api/projects/1/quality-debt") return reply(route, qualityDebt);
    if (path === "/api/projects/1/memory") return reply(route, { facts: [], clues: [], ledger: "" });
    if (path === "/api/projects/1/marathon-job") return reply(route, { detail: "not found" }, 404);
    if (path === "/api/presets") return reply(route, []);
    if (path === "/api/llm/status") return reply(route, llmStatus);
    if (path === "/api/system/integrations") return reply(route, { embedding_backend: "hash_ngram", note: "", integrations: [] });
    if (path.startsWith("/api/jobs/")) return reply(route, job(path.split("/").pop() || "job", "revise_chapter"));
    return reply(route, { detail: `Unhandled test route ${method} ${path}` }, 404);
  });
  return calls;
}

function makeBook(id: number, title: string) {
  return {
    id,
    title,
    filename: `${title}.txt`,
    status: "uploaded",
    word_count: 1200,
    chapter_count: 3,
    summary: "",
    style_profile: {},
    provenance: {},
    analysis_result_source: "api"
  };
}

function bookDetail(book: ReturnType<typeof makeBook>) {
  return { book, chapters: [], characters: [], relations: [], facts: [], clues: [], style_profiles: [], analysis_runs: [] };
}

function job(id: string, jobType: string) {
  return {
    id,
    job_type: jobType,
    status: "done",
    progress: 100,
    message: "完成",
    result: {},
    checkpoint: {},
    error: "",
    attempts: 1,
    max_attempts: 3,
    resumable: true,
    cancel_requested: false
  };
}

async function reply(route: Route, body: unknown, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

const trend = {
  id: 1,
  source: "test",
  platform: "测试平台",
  channel: "热榜",
  data_kind: "live",
  status: "ok",
  captured_at: "2026-07-15T10:00:00Z",
  analysis: { category_distribution: [], tag_cloud: [], source_quality: {} },
  items: [{ rank: 1, title: "山河问道", category: "仙侠", platform: "测试平台", tags: ["修仙"] }]
};
const trendOverview = {
  captured_at: "2026-07-15T10:00:00Z",
  snapshot_count: 1,
  item_count: 1,
  data_kinds: { live: 1, imported: 0, sample: 0, failed: 0 },
  platforms: [{ name: "测试平台", count: 1, percent: 100 }],
  categories: [{ name: "仙侠", count: 1, percent: 100 }],
  snapshots: [trend]
};
const projectDetail = {
  project,
  plans: [{ id: 1, project_id: 1, chapter_no: 1, title: "雨夜来客", arc: "开篇", brief: "巡夜司逼近", detailed: "敲门、藏物、反转", entry_state: {}, exit_state: {}, quality: { score: 82 }, status: "needs_revision" }],
  drafts,
  reports: [report],
  arcs: [],
  scenes: [],
  characters: [],
  relations: [],
  chapter_window: { start: 1, end: 1, latest: 1, limit: 80, has_older: false }
};
const board = {
  project_id: 1,
  project: {},
  metrics: { draft_count: 1, planned_count: 1, scene_count: 0, total_words: 13, target_words: 300000, avg_words_per_chapter: 13, latest_chapter: 1, next_chapter: 2, estimated_target_chapters: 120, word_completion: 1, chapter_completion: 1, open_clue_count: 0 },
  active_arc: null,
  active_small_story: null,
  arcs: [],
  small_stories: [],
  next_actions: [],
  risks: []
};
const market = { project_id: 1, snapshot: null, trend_fit_score: 0, matched_signals: [], missing_signals: [], writing_advice: [], market_signals: {} };
const characterTasks = { project_id: 1, protagonist: "林澈", tasks: [], summary: {}, next_actions: [] };
const qualityDebt = {
  project_id: 1,
  threshold: 70,
  summary: { chapter_count: 1, passing_count: 0, debt_count: 1, critical_count: 0, unscored_count: 0, average_score: 62 },
  items: [{ chapter_no: 1, draft_id: 12, version: 2, version_count: 2, title: "雨夜来客", word_count: 13, score: 62, status: "needs_revision", severity: "warning", quality_mode: "api", issues: ["开场冲突不足"], suggestions: ["提前巡夜司敲门"] }]
};
const llmStatus = {
  configured: true,
  mode: "api",
  base_url: "https://relay.example/v1",
  wire_api: "responses",
  auth_mode: "bearer",
  chat_model: "gpt-5.5",
  embedding_model: "text-embedding-3-small",
  allow_fake_llm: true,
  ok: true
};
