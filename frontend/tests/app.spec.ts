import { expect, test, type Route } from "@playwright/test";

test("desktop workspace renders its primary views", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/?preview=1&tab=home");
  await expect(page.getByRole("heading", { name: "工作台" })).toBeVisible();
  await expect(page.getByRole("button", { name: /拆书库/ })).toBeVisible();
  await page.getByRole("button", { name: "创作室", exact: true }).click();
  await expect(page.getByRole("heading", { name: "创作室" })).toBeVisible();
  await expect(page.getByRole("button", { name: /正文编辑/ })).toBeVisible();
  await expect(page.getByText("第1章编辑台")).toBeVisible();
  await page.screenshot({ path: "../.playwright-results/studio-desktop.png", fullPage: true });
});

test("insufficient trend evidence suppresses charts and conclusions", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/?preview=1&tab=trends-overview");
  await expect(page.getByRole("heading", { name: "总数据分析" })).toBeVisible();
  await expect(page.getByText("样本不足，暂不生成趋势图与创作结论")).toBeVisible();
  expect(await page.locator("canvas").count()).toBe(0);
  await page.screenshot({ path: "../.playwright-results/trends-desktop.png", fullPage: true });
});

test("qualified cross-platform evidence renders painted charts", async ({ page }) => {
  const snapshots = makeQualifiedTrendSnapshots();
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/trends") return reply(route, snapshots);
    if (path === "/api/trends/overview") return reply(route, {
      captured_at: "2026-07-17T10:00:00Z",
      snapshot_count: 2,
      item_count: 40,
      data_kinds: { live: 2, imported: 0, sample: 0, failed: 0 },
      platforms: [{ name: "平台甲", count: 20, percent: 50 }, { name: "平台乙", count: 20, percent: 50 }],
      categories: [{ name: "仙侠", count: 24, percent: 60 }, { name: "都市", count: 16, percent: 40 }],
      snapshots
    });
    if (path === "/api/books" || path === "/api/projects" || path === "/api/presets") return reply(route, []);
    if (path === "/api/llm/status") return reply(route, { configured: false, mode: "preview", chat_model: "test", allow_fake_llm: true });
    if (path === "/api/system/integrations") return reply(route, { embedding_backend: "hash_ngram", note: "", integrations: [] });
    if (path === "/api/system/metrics") return reply(route, {
      api: { captured_at: "2026-07-17T10:00:00Z", request_count: 0, server_error_count: 0, average_latency_ms: 0, top_routes: [] },
      provider: { request_count: 0, failure_count: 0, average_latency_ms: 0, input_tokens: 0, output_tokens: 0, total_tokens: 0, cached_tokens: 0, token_reporting: "none", endpoints: {}, statuses: {}, last_request: null },
      maintenance: { workers_running: 0 }
    });
    return reply(route, { detail: `Unhandled ${path}` }, 404);
  });
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/?tab=trends-overview");
  await expect(page.getByRole("heading", { name: "跨平台数据可视化" })).toBeVisible();
  const canvases = page.locator("canvas");
  await expect(canvases.first()).toBeVisible();
  const hasPaintedCanvas = await canvases.evaluateAll((items) => items.some((item) => {
    const canvas = item as HTMLCanvasElement;
    const context = canvas.getContext("2d");
    if (!context || canvas.width === 0 || canvas.height === 0) return false;
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
    for (let index = 3; index < pixels.length; index += 64) if (pixels[index] > 0) return true;
    return false;
  }));
  expect(hasPaintedCanvas).toBeTruthy();
});

test("mobile studio has no horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?preview=1&tab=studio");
  await expect(page.getByRole("heading", { name: "创作室" })).toBeVisible();
  await expect(page.getByRole("button", { name: /正文编辑/ })).toBeVisible();
  const overflow = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth
  }));
  expect(overflow.document).toBeLessThanOrEqual(overflow.viewport + 1);
  expect(overflow.body).toBeLessThanOrEqual(overflow.viewport + 1);
  await page.screenshot({ path: "../.playwright-results/studio-mobile.png", fullPage: true });
});

function makeQualifiedTrendSnapshots() {
  return ["平台甲", "平台乙"].map((platform, platformIndex) => ({
    id: platformIndex + 1,
    source: `source-${platformIndex + 1}`,
    platform,
    channel: "热榜",
    data_kind: "live",
    status: "ok",
    parser_version: "test-v1",
    captured_at: "2026-07-17T10:00:00Z",
    item_count: 20,
    analysis: {
      sample_size: 20,
      category_distribution: [{ name: "仙侠", count: 12 }, { name: "都市", count: 8 }],
      tag_cloud: [{ name: "升级", count: 10 }, { name: "逆袭", count: 8 }]
    },
    items: Array.from({ length: 20 }, (_, index) => ({
      rank: index + 1,
      title: `${platform}作品${index + 1}`,
      category: index < 12 ? "仙侠" : "都市",
      platform,
      tags: [index % 2 ? "升级" : "逆袭"]
    }))
  }));
}

async function reply(route: Route, body: unknown, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
