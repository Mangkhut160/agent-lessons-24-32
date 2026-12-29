import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';

import { expect, test as base } from '@playwright/test';

import type { ConsoleMessage, Page } from '@playwright/test';

type SmokeFixtures = {
  consoleErrors: string[];
};

function getEvidenceDirectory(rootDir: string): string {
  // Playwright 的 rootDir 为 apps/web/e2e，向上三级回到仓库根目录。
  return join(rootDir, '..', '..', '..', 'harness', 'evidence', 'M0-07');
}

// 每个用例独立收集控制台 error，避免把前一个用例的浏览器错误带入当前断言。
const test = base.extend<SmokeFixtures>({
  consoleErrors: async ({ page }, use) => {
    const consoleErrors: string[] = [];
    const handleConsole = (message: ConsoleMessage) => {
      if (message.type() === 'error') {
        consoleErrors.push(`${message.text()} (${message.location().url})`);
      }
    };

    page.on('console', handleConsole);
    await use(consoleErrors);
    page.off('console', handleConsole);
  },
});

async function captureStep(
  page: Page,
  evidenceDirectory: string,
  filename: string,
): Promise<void> {
  // 证据目录已被 gitignore 忽略，但重跑和 CI 干净工作区中仍需自动创建。
  await mkdir(evidenceDirectory, { recursive: true });
  await page.screenshot({
    path: join(evidenceDirectory, filename),
    fullPage: true,
    animations: 'disabled',
  });
}

test('项目列表 → 新建项目 → 进入剧本页', async ({ page, consoleErrors }, testInfo) => {
  const evidenceDirectory = getEvidenceDirectory(testInfo.config.rootDir);
  const projectName = `M0-07-${Date.now()}`;

  // 第一步：真实读取 seed 项目，列表必须完成加载且不能显示读取失败。
  await page.goto('/projects');
  const projectCards = page.getByRole('link', {
    name: /进入项目 .+ 的剧本工作台/,
  });
  await expect(projectCards.first()).toBeVisible();
  expect(await projectCards.count()).toBeGreaterThan(0);
  await expect(
    page.getByRole('heading', { name: /项目列表(读取|加载)失败/ }),
  ).toHaveCount(0);
  await captureStep(page, evidenceDirectory, '01-project-list.png');

  // 第二步：通过真实表单创建项目，题材和画幅均使用页面上的可访问标签定位。
  await page.getByRole('button', { name: '新建项目', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: '新建项目' });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel('项目名称').fill(projectName);
  await dialog.getByLabel('题材').fill('科幻');
  await dialog
    .getByLabel('画幅')
    .selectOption({ label: '9:16（竖屏）' });

  const createResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith('/projects') &&
      response.request().method() === 'POST',
  );
  await dialog.getByRole('button', { name: '创建项目', exact: true }).click();
  const createResponse = await createResponsePromise;
  expect(createResponse.ok()).toBe(true);

  // 当前交互在创建成功后直接进入剧本页；等待项目名加载完成，避免立刻返回造成请求取消。
  await expect(page).toHaveURL(/\/p\/[^/]+\/script$/);
  await expect(
    page.getByRole('banner').getByText(projectName, { exact: true }),
  ).toBeVisible();

  // 第三步：回到列表确认新项目已持久化并可见，再点击该项目卡片进入剧本页。
  await page.goto('/projects');
  const createdProjectCard = page.getByRole('link', {
    name: `进入项目 ${projectName} 的剧本工作台`,
    exact: true,
  });
  await expect(createdProjectCard).toBeVisible();
  await expect(
    createdProjectCard.getByRole('heading', { name: projectName, exact: true }),
  ).toBeVisible();
  await captureStep(page, evidenceDirectory, '02-project-created-in-list.png');

  const expectedPath = await createdProjectCard.getAttribute('href');
  expect(expectedPath).toMatch(/^\/p\/[^/]+\/script$/);
  await createdProjectCard.click();

  await expect
    .poll(() => new URL(page.url()).pathname)
    .toBe(expectedPath);
  const topBar = page.getByRole('banner');
  await expect(
    topBar.getByText(projectName, { exact: true }),
  ).toBeVisible();

  const scriptNavigationLink = page
    .getByRole('navigation', { name: '项目功能' })
    .getByRole('link', { name: '剧本', exact: true });
  await expect(scriptNavigationLink).toHaveAttribute('aria-current', 'page');
  await expect(scriptNavigationLink).toHaveClass(/bg-accent-soft/);
  await expect(
    page.getByRole('heading', { name: '剧本工作台', exact: true }),
  ).toBeVisible();
  await captureStep(page, evidenceDirectory, '03-script-page.png');

  // 最后统一检查整条路径上的浏览器控制台，任何 error 都不能被静默忽略。
  expect(
    consoleErrors,
    `浏览器控制台存在 error：\n${consoleErrors.join('\n')}`,
  ).toEqual([]);
});
