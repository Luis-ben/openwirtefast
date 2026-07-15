import { expect, test } from "@playwright/test";

test("desktop workspace renders its primary views", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/?preview=1&tab=home");
  await expect(page.getByRole("heading", { name: "Xizebooker" })).toBeVisible();
  await expect(page.getByRole("button", { name: /拆书库/ })).toBeVisible();
  await page.getByRole("button", { name: "创作室", exact: true }).click();
  await expect(page.getByRole("heading", { name: "创作流水线" })).toBeVisible();
  await expect(page.getByText("第1章编辑台")).toBeVisible();
  await page.screenshot({ path: "../.playwright-results/studio-desktop.png", fullPage: true });
});

test("trend overview renders nonblank charts", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/?preview=1&tab=trends-overview");
  await expect(page.getByRole("heading", { name: "总数据分析" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "全平台数据可视化" })).toBeVisible();
  const canvases = page.locator("canvas");
  await expect(canvases.first()).toBeVisible();
  expect(await canvases.count()).toBeGreaterThan(0);
  const hasPaintedCanvas = await canvases.evaluateAll((items) =>
    items.some((item) => {
      const canvas = item as HTMLCanvasElement;
      const context = canvas.getContext("2d");
      if (!context || canvas.width === 0 || canvas.height === 0) return false;
      const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
      for (let index = 3; index < pixels.length; index += 64) {
        if (pixels[index] > 0) return true;
      }
      return false;
    })
  );
  expect(hasPaintedCanvas).toBeTruthy();
  await page.screenshot({ path: "../.playwright-results/trends-desktop.png", fullPage: true });
});

test("mobile studio has no horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?preview=1&tab=studio");
  await expect(page.getByRole("heading", { name: "创作流水线" })).toBeVisible();
  const overflow = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth
  }));
  expect(overflow.document).toBeLessThanOrEqual(overflow.viewport + 1);
  expect(overflow.body).toBeLessThanOrEqual(overflow.viewport + 1);
  await page.screenshot({ path: "../.playwright-results/studio-mobile.png", fullPage: true });
});
