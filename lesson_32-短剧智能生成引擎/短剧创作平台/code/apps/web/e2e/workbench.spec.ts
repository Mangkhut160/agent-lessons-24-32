import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';

import { expect, test } from '@playwright/test';

import type { Page } from '@playwright/test';

async function capture(
  page: Page,
  rootDir: string,
  group: string,
  filename: string,
): Promise<void> {
  const directory = join(rootDir, '..', '..', '..', 'harness', 'evidence', group);
  await mkdir(directory, { recursive: true });
  await page.screenshot({
    path: join(directory, filename),
    fullPage: true,
    animations: 'disabled',
  });
}

async function openSeedProject(page: Page): Promise<void> {
  await page.goto('/projects');
  const projectCard = page.getByRole('link', {
    name: '进入项目 流浪地球·逃逸时代 的剧本工作台',
    exact: true,
  });
  await expect(projectCard).toBeVisible();
  await projectCard.click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/script$/);
  await expect(
    page.getByRole('heading', { name: '剧本工作台', exact: true }),
  ).toBeVisible();
}

async function clickModule(page: Page, name: string): Promise<void> {
  await page
    .getByRole('navigation', { name: '项目功能' })
    .getByRole('link', { name, exact: true })
    .click();
}

test('seed 项目全模块可读且深链定位子分镜', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') {
      consoleErrors.push(`${message.text()} (${message.location().url})`);
    }
  });

  await page.goto('/projects');
  await expect(
    page.getByRole('link', {
      name: '进入项目 流浪地球·逃逸时代 的剧本工作台',
      exact: true,
    }),
  ).toBeVisible();

  // 首页直接打开素材库时自动选择唯一项目，不能再出现空素材库。
  await page.getByRole('button', { name: '素材库', exact: true }).click();
  const homeAssets = page.getByRole('dialog', { name: '素材库' });
  await expect(homeAssets).toBeVisible();
  await expect(homeAssets).toContainText('流浪地球·逃逸时代');
  const projectSelector = homeAssets.getByLabel('素材库项目');
  if ((await projectSelector.count()) > 0) {
    await projectSelector.selectOption({ label: '流浪地球·逃逸时代' });
  }
  await expect(homeAssets.locator('article').first()).toBeVisible();
  await page.getByRole('button', { name: '关闭素材库' }).click();

  await page
    .getByRole('link', {
      name: '进入项目 流浪地球·逃逸时代 的剧本工作台',
      exact: true,
    })
    .click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/script$/);
  await expect(
    page.getByRole('heading', { name: '剧本工作台', exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('table', { name: '场次表' })).toBeVisible();
  await expect(page.getByLabel('场次标题')).toHaveCount(3);
  await expect(page.getByLabel('场次标题').first()).toHaveValue(
    '地下城关闭与流星轰炸',
  );
  await capture(page, test.info().config.rootDir, 'AC-01', '01-script.png');

  await clickModule(page, '角色');
  await expect(
    page.getByRole('heading', { name: '角色库', exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel('角色列表')).toContainText('加代子');
  await expect(page.getByLabel('角色列表')).toContainText('最高执政官');
  await capture(page, test.info().config.rootDir, 'AC-02', '01-characters.png');

  await clickModule(page, '分镜');
  await expect(
    page.getByRole('heading', { name: '分镜工作台', exact: true }),
  ).toBeVisible();
  const sceneSwitch = page.getByRole('navigation', { name: '场次切换' });
  await expect(
    sceneSwitch.getByRole('button').filter({ hasText: '地下城关闭与流星轰炸' }),
  ).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('table', { name: '分镜工作表' })).toBeVisible();
  const collapsedToggle = page.getByRole('button', {
    name: '展开脚本 1 子分镜',
    exact: true,
  });
  if (await collapsedToggle.isVisible()) {
    await collapsedToggle.click();
  }
  await expect(
    page.getByRole('button', { name: '收起脚本 1 子分镜', exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel('子分镜 1 关键帧落点')).toBeVisible();
  await expect(
    page.getByRole('button', { name: '子分镜 1 从素材库选择关键帧' }),
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: '子分镜 1 生成新关键帧' }),
  ).toBeVisible();
  await capture(
    page,
    test.info().config.rootDir,
    'AC-15',
    '01-storyboard.png',
  );

  await page.getByRole('button', { name: '素材库', exact: true }).click();
  const drawer = page.getByRole('dialog', { name: '素材库' });
  await expect(drawer).toBeVisible();
  await expect(drawer.locator('article').first()).toBeVisible();
  await expect(drawer).toContainText('处引用');
  await capture(
    page,
    test.info().config.rootDir,
    'AC-11',
    '01-assets.png',
  );
  await page.getByRole('button', { name: '关闭素材库' }).click();

  await clickModule(page, '视频');
  await expect(
    page.getByRole('heading', { name: '视频', exact: true }),
  ).toBeVisible();
  await expect(page.locator('video').first()).toBeVisible();
  await capture(page, test.info().config.rootDir, 'AC-16', '01-video.png');

  await clickModule(page, '画布');
  await expect(
    page.getByRole('heading', { name: '画布', exact: true }),
  ).toBeVisible();
  await page
    .getByRole('button', { name: /1.*地下城关闭与流星轰炸/ })
    .click();
  await expect(page.getByText(/分镜1：铁门关闭/).first()).toBeVisible();
  await capture(page, test.info().config.rootDir, 'AC-12', '01-canvas.png');

  expect(consoleErrors, consoleErrors.join('\n')).toEqual([]);
});

test('移动端各主模块不产生页面级横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openSeedProject(page);

  for (const moduleName of ['剧本', '角色', '分镜', '视频', '画布']) {
    if (moduleName !== '剧本') {
      await clickModule(page, moduleName);
    }
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth + 1,
        ),
      )
      .toBe(true);
  }
});

test('分镜工作台可从素材库挂载关键帧并用参考图生成', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') {
      consoleErrors.push(`${message.text()} (${message.location().url})`);
    }
  });

  await openSeedProject(page);
  await clickModule(page, '分镜');
  await expect(page.getByRole('table', { name: '分镜工作表' })).toBeVisible();

  await page
    .getByRole('button', { name: '子分镜 2 从素材库选择关键帧' })
    .click();
  const picker = page.getByRole('dialog', { name: '从素材库选择关键帧' });
  await expect(picker).toBeVisible();
  await picker
    .getByRole('button', { name: /选择素材 / })
    .first()
    .click();
  const attachPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith('/api/references') &&
      response.request().method() === 'POST',
  );
  await picker.getByRole('button', { name: '设为首帧', exact: true }).click();
  expect((await attachPromise).ok()).toBe(true);
  await expect(picker).toBeHidden();
  await expect(page.getByLabel('子分镜 2 首帧')).toBeVisible();

  await page
    .getByRole('button', { name: '子分镜 1 生成新关键帧' })
    .click();
  const generator = page.getByRole('dialog', {
    name: '生成关键帧 · 子分镜 1',
  });
  await expect(generator).toBeVisible();
  await generator.getByRole('button', { name: '参考图生图' }).click();
  await generator
    .getByRole('button', { name: /选择素材 .*定妆候选/ })
    .first()
    .click();
  await generator.getByLabel('关键帧生图提示词').fill(
    '参考人物定妆形象，生成地下城入口的关键帧',
  );
  const generatePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith('/keyframes') &&
      response.request().method() === 'POST',
  );
  await generator
    .getByRole('button', { name: '开始生成', exact: true })
    .click();
  expect((await generatePromise).ok()).toBe(true);
  await expect(generator).toBeHidden();
  await expect(page.getByText('首帧重抽任务已排队')).toBeVisible();

  expect(consoleErrors, consoleErrors.join('\n')).toEqual([]);
});

test('新建项目后走通场次、角色定妆、分镜拆分与视频生成', async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') {
      consoleErrors.push(`${message.text()} (${message.location().url})`);
    }
  });

  await page.goto('/projects');
  await page.getByRole('button', { name: '新建项目', exact: true }).click();
  const createDialog = page.getByRole('dialog', { name: '新建项目' });
  await createDialog.getByLabel('项目名称').fill(`E2E 全链路-${Date.now()}`);
  await createDialog.getByLabel('题材').fill('科幻');
  await createDialog.getByRole('button', { name: '创建项目' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/script$/);

  const source =
    '我、加代子和演讲者进入地下城。警报响起，入口正在关闭。\n\n' +
    '加代子回头看向人群，演讲者宣布立即撤离。\n\n' +
    '铁门彻底关闭，三人沿着通道继续前进。';
  await page.getByLabel('小说原文或梗概').fill(source);
  await page
    .getByRole('button', { name: /保存并生成场次|生成场次/, exact: true })
    .click();

  await expect
    .poll(async () => page.getByLabel('场次标题').count(), { timeout: 20_000 })
    .toBeGreaterThanOrEqual(3);
  await page.getByRole('button', { name: '确认场次' }).first().click();
  await expect(page.getByText('已确认', { exact: true }).first()).toBeVisible();

  await clickModule(page, '角色');
  await expect
    .poll(
      async () =>
        page.getByLabel('角色列表').getByText('加代子', { exact: true }).count(),
      { timeout: 20_000 },
    )
    .toBeGreaterThan(0);
  await page.getByLabel('角色列表').getByRole('button').first().click();
  await page.getByRole('button', { name: '生成定妆照', exact: true }).click();
  const versionButton = page
    .getByRole('button', { name: /设为当前定妆图/ })
    .first();
  await expect(versionButton).toBeVisible({ timeout: 20_000 });
  await versionButton.click();
  const impactDialog = page.getByRole('dialog', {
    name: '更换当前定妆图',
  });
  await expect
    .poll(
      async () =>
        (await impactDialog.isVisible()) ||
        (await page
          .getByRole('button', { name: /当前定妆图/ })
          .count()) > 0,
      { timeout: 15_000 },
    )
    .toBe(true);
  if (await impactDialog.isVisible()) {
    await impactDialog
      .getByRole('button', { name: '仅新生成使用', exact: true })
      .click();
    await expect(impactDialog).toBeHidden();
  }

  await clickModule(page, '分镜');
  await expect(
    page.getByRole('heading', { name: '分镜工作台', exact: true }),
  ).toBeVisible();
  await page
    .getByRole('button', { name: '生成分镜脚本', exact: true })
    .first()
    .click();
  const generateDialog = page.getByRole('dialog', {
    name: '生成分镜脚本',
  });
  await generateDialog
    .getByRole('button', { name: '开始生成', exact: true })
    .click();

  const table = page.getByRole('table', { name: '分镜工作表' });
  await expect(table).toBeVisible({ timeout: 20_000 });
  await table.getByRole('button', { name: '拆分', exact: true }).first().click();
  const splitDialog = page.getByRole('dialog', { name: '拆分子分镜' });
  await splitDialog
    .getByRole('button', { name: '生成子分镜', exact: true })
    .click();
  await expect(page.getByLabel('子分镜 1 画面描述')).toBeVisible({
    timeout: 20_000,
  });

  await page.getByRole('button', { name: '素材库', exact: true }).click();
  const assetDrawer = page.getByRole('dialog', { name: '素材库' });
  await expect(assetDrawer).toBeVisible();
  const keyframeAsset = assetDrawer
    .locator('article')
    .filter({ hasText: '关键帧' })
    .first();
  await expect(keyframeAsset).toBeVisible({ timeout: 20_000 });
  const dropTarget = page.getByLabel('子分镜 1 关键帧落点');
  const attachPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith('/api/references') &&
      response.request().method() === 'POST',
  );
  await keyframeAsset.dragTo(dropTarget);
  const attachResponse = await attachPromise;
  expect(attachResponse.ok()).toBe(true);
  await page.getByRole('button', { name: '关闭素材库' }).click();

  await table
    .getByRole('button', { name: '生成视频', exact: true })
    .first()
    .click();
  await expect(
    table.getByText('已出视频', { exact: true }).first(),
  ).toBeVisible({ timeout: 20_000 });
  await capture(
    page,
    test.info().config.rootDir,
    'AC-16',
    '02-generated-script.png',
  );

  await clickModule(page, '视频');
  await expect(page.locator('video').first()).toBeVisible();
  await expect(page.getByText('已有视频').first()).toBeVisible();

  await page.getByRole('button', { name: '打开任务面板' }).click();
  const taskPanel = page.getByRole('region', { name: '任务面板' });
  await expect(taskPanel).toBeVisible();
  await expect(taskPanel).toContainText('已完成');
  await page.getByRole('button', { name: '收起任务面板' }).click();

  expect(consoleErrors, consoleErrors.join('\n')).toEqual([]);
});
