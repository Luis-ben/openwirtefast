import { expect, test, type Route } from "@playwright/test";

const status = {
  configured: false,
  mode: "demo",
  base_url: "https://api.example/v1",
  wire_api: "auto",
  auth_mode: "bearer",
  chat_model: "model-a",
  embedding_model: "text-embedding-3-small",
  embedding_backend: "hash_ngram",
  semantic_embeddings: false,
  allow_fake_llm: true
};

const settings = {
  openai_base_url: "https://api.example/v1",
  wire_api: "auto",
  auth_mode: "bearer",
  chat_model: "model-a",
  llm_request_timeout_seconds: 240,
  llm_max_output_tokens: 4096,
  llm_max_concurrency: 1,
  llm_reasoning_effort: "",
  llm_json_mode: "auto",
  llm_temperature: 0.7,
  model_context_limit: 200000,
  reserved_output_tokens: 16000,
  auto_clear_context: true,
  use_anthropic_format: false,
  system_prompt: "",
  embedding_model: "text-embedding-3-small",
  embedding_backend: "hash_ngram",
  embedding_model_path: "BAAI/bge-m3",
  allow_fake_llm: true,
  book_analysis_ai_final_report: true,
  writer_ai_quality_check: true,
  has_api_key: false,
  api_key_preview: ""
};

test("OpenWrite preference migration keeps API-key import opt-in", async ({ page }) => {
  let activeSettings = settings;
  let importRequest: Record<string, unknown> | null = null;
  let saveRequest: Record<string, unknown> | null = null;

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/compat/openwrite/settings") {
      importRequest = route.request().postDataJSON() as Record<string, unknown>;
      activeSettings = { ...settings, chat_model: "migrated-model", llm_temperature: 0.45 };
      return reply(route, {
        saved: true,
        settings: activeSettings,
        status: { ...status, chat_model: "migrated-model" },
        imported_keys: ["flutter.model", "flutter.temperature"],
        ignored_keys: [],
        deferred_keys: [],
        sensitive_skipped: ["flutter.api_key"],
        invalid_keys: []
      });
    }
    if (path === "/api/llm/settings" && route.request().method() === "PUT") {
      saveRequest = route.request().postDataJSON() as Record<string, unknown>;
      activeSettings = {
        ...activeSettings,
        llm_temperature: Number(saveRequest.llm_temperature)
      };
      return reply(route, { saved: true, settings: activeSettings, status });
    }
    if (path === "/api/llm/settings") return reply(route, activeSettings);
    if (path === "/api/llm/status") return reply(route, status);
    if (path === "/api/system/integrations") return reply(route, { embedding_backend: "hash_ngram", note: "", integrations: [] });
    if (path === "/api/system/metrics") return reply(route, emptySystemMetrics());
    if (path === "/api/system/backups") return reply(route, { backups: [] });
    if (path === "/api/books" || path === "/api/projects" || path === "/api/presets" || path === "/api/trends") return reply(route, []);
    if (path === "/api/trends/overview") return reply(route, {});
    return reply(route, { detail: `Unhandled ${path}` }, 404);
  });

  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/?tab=settings");
  await expect(page.getByRole("heading", { name: "API配置" })).toBeVisible();
  await page.getByRole("tab", { name: "OpenWrite 迁移" }).click();
  await expect(page.getByLabel("OpenWrite 偏好 JSON")).toBeVisible();
  await page.getByLabel("OpenWrite 偏好 JSON").fill(JSON.stringify({
    "flutter.model": "migrated-model",
    "flutter.temperature": 0.45,
    "flutter.api_key": "must-not-be-sent-by-default",
    preferences: { "flutter.api_key": "nested-key-must-not-be-sent" }
  }));
  await page.getByRole("button", { name: "导入兼容设置" }).click();

  await expect.poll(() => importRequest).not.toBeNull();
  expect(importRequest).toMatchObject({ include_api_key: false });
  expect((importRequest?.preferences as Record<string, unknown>)["flutter.api_key"]).toBeUndefined();
  expect(((importRequest?.preferences as Record<string, unknown>).preferences as Record<string, unknown>)["flutter.api_key"]).toBeUndefined();
  await expect(page.getByText("已导入 2 项设置，API Key 未导入。", { exact: true })).toBeVisible();
  await expect(page.getByLabel("OpenWrite 偏好 JSON")).toHaveValue("");
  await page.screenshot({ path: "../.playwright-results/settings-migration-desktop.png", fullPage: true });

  await page.getByRole("tab", { name: "生成参数" }).click();
  await page.getByLabel("温度（0-2）").fill("0");
  await page.getByRole("button", { name: "保存" }).click();
  await expect.poll(() => saveRequest).not.toBeNull();
  expect(saveRequest?.llm_temperature).toBe(0);
  await expect(page.getByLabel("温度（0-2）")).toHaveValue("0");

  await page.getByRole("tab", { name: "OpenWrite 迁移" }).click();

  await page.setViewportSize({ width: 390, height: 844 });
  const overflow = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth
  }));
  expect(overflow.document).toBeLessThanOrEqual(overflow.viewport + 1);
  expect(overflow.body).toBeLessThanOrEqual(overflow.viewport + 1);
  await page.screenshot({ path: "../.playwright-results/settings-migration-mobile.png", fullPage: true });
});

function emptySystemMetrics() {
  return {
    api: { captured_at: "2026-08-03T00:00:00Z", request_count: 0, server_error_count: 0, average_latency_ms: 0, top_routes: [] },
    provider: { request_count: 0, failure_count: 0, average_latency_ms: 0, input_tokens: 0, output_tokens: 0, total_tokens: 0, cached_tokens: 0, token_reporting: "unavailable", endpoints: {}, statuses: {}, last_request: null },
    maintenance: { workers_running: 0 }
  };
}

async function reply(route: Route, body: unknown, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
