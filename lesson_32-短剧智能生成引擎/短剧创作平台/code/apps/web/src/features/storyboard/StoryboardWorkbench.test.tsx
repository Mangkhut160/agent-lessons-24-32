import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ErrorCode, JobState } from '@/shared/contracts';

import { StoryboardPage, StoryboardWorkbench } from './StoryboardWorkbench';
import {
  envelope,
  jsonResponse,
  makeAsset,
  makeCharacter,
  makeJob,
  makeReference,
  makeScene,
  makeScript,
  makeSubshot,
} from './testFixtures';

import type {
  Asset,
  Job,
  Reference,
  Scene,
  Script,
  Subshot,
} from '@/shared/contracts';

function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

interface MockState {
  scene?: Scene;
  character?: ReturnType<typeof makeCharacter>;
  scripts?: Script[];
  subshots?: Subshot[];
  jobs?: Job[];
  patchSubshot?: (
    url: string,
    init?: RequestInit,
  ) => Response | Promise<Response>;
  referenceResponse?: Reference;
  videoResponse?: Job;
  splitResponse?: Job;
  unlockResponse?: Script;
  generateScriptResponse?: Job;
  keyframeResponse?: Job;
  assets?: Asset[];
}

function createStoryboardFetch(state: MockState = {}) {
  const scene = state.scene ?? makeScene();
  const character = state.character ?? makeCharacter();
  const scripts = state.scripts ?? [makeScript()];
  const subshots = state.subshots ?? [makeSubshot()];
  const jobs = state.jobs ?? [];
  const assets = state.assets ?? [];

  return vi.fn(
    async (url: string, init?: RequestInit): Promise<Response> => {
      const method = init?.method ?? 'GET';

      if (url === '/api/projects/project-1/scenes' && method === 'GET') {
        return jsonResponse(200, envelope([scene]));
      }
      if (url === '/api/projects/project-1/characters' && method === 'GET') {
        return jsonResponse(200, envelope([character]));
      }
      if (url === '/api/scenes/scene-1/scripts' && method === 'GET') {
        return jsonResponse(200, envelope(scripts));
      }
      if (url === '/api/scripts/script-1/subshots' && method === 'GET') {
        return jsonResponse(200, envelope(subshots));
      }
      if (url === '/api/projects/project-1/jobs' && method === 'GET') {
        return jsonResponse(200, envelope(jobs));
      }
      if (
        url === '/api/projects/project-1/assets?kind=image' &&
        method === 'GET'
      ) {
        return jsonResponse(200, envelope(assets));
      }
      if (url === '/api/scripts/script-1' && method === 'PATCH') {
        const body = JSON.parse(String(init?.body ?? '{}')) as Partial<Script>;
        const current = scripts[0];
        return jsonResponse(
          200,
          envelope({
            ...current,
            ...body,
            revision: (current?.revision ?? 1) + 1,
          }),
        );
      }
      if (url === '/api/subshots/subshot-1' && method === 'PATCH') {
        if (state.patchSubshot) {
          return state.patchSubshot(url, init);
        }
        const body = JSON.parse(String(init?.body ?? '{}')) as Partial<Subshot>;
        return jsonResponse(
          200,
          envelope({
            ...subshots[0],
            ...body,
            revision: (subshots[0]?.revision ?? 1) + 1,
          }),
        );
      }
      if (url === '/api/subshots/subshot-1/keyframes' && method === 'POST') {
        return jsonResponse(
          200,
          envelope(
            state.keyframeResponse ??
              makeJob({
                id: 'job-keyframe',
                jobType: 'keyframe.generate',
                state: JobState.queued,
              }),
          ),
        );
      }
      if (url === '/api/scripts/script-1/video' && method === 'POST') {
        return jsonResponse(
          200,
          envelope(
            state.videoResponse ??
              makeJob({
                id: 'job-video',
                jobType: 'video.generate',
                state: JobState.queued,
                warnings: ['部分子分镜缺少首帧，将使用文字参考生成'],
              }),
          ),
        );
      }
      if (url === '/api/scripts/script-1/split' && method === 'POST') {
        return jsonResponse(
          200,
          envelope(
            state.splitResponse ??
              makeJob({
                id: 'job-split',
                jobType: 'script.split',
                state: JobState.queued,
              }),
          ),
        );
      }
      if (url === '/api/scripts/script-1/unlock' && method === 'POST') {
        return jsonResponse(
          200,
          envelope(
            state.unlockResponse ??
              makeScript({ locked: false, lockedAt: null, revision: 3 }),
          ),
        );
      }
      if (url === '/api/scripts/generate' && method === 'POST') {
        return jsonResponse(
          200,
          envelope(
            state.generateScriptResponse ??
              makeJob({
                id: 'job-generate-script',
                jobType: 'script.generate',
                state: JobState.queued,
              }),
          ),
        );
      }
      if (url === '/api/references' && method === 'POST') {
        return jsonResponse(
          200,
          envelope(state.referenceResponse ?? makeReference()),
        );
      }

      throw new Error(`未处理的测试请求：${method} ${url}`);
    },
  );
}

function renderStoryboard(
  fetchMock: ReturnType<typeof vi.fn>,
  options: {
    url?: string;
    usePage?: boolean;
    saveDelayMs?: number;
  } = {},
) {
  vi.stubGlobal('fetch', fetchMock);
  const queryClient = createQueryClient();
  const url =
    options.url ?? '/p/project-1/storyboard?scene=scene-1&script=script-1';

  const result = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter
        initialEntries={[url]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Routes>
          <Route
            path="/p/:projectId/storyboard"
            element={
              options.usePage ? (
                <StoryboardPage />
              ) : (
                <StoryboardWorkbench
                  projectId="project-1"
                  saveDelayMs={options.saveDelayMs ?? 15}
                />
              )
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  return { ...result, queryClient };
}

function findPostCall(
  fetchMock: ReturnType<typeof vi.fn>,
  url: string,
): [string, RequestInit] | undefined {
  return fetchMock.mock.calls.find(
    ([calledUrl, init]) =>
      calledUrl === url && (init as RequestInit | undefined)?.method === 'POST',
  ) as [string, RequestInit] | undefined;
}

function createDragEvent(
  type: 'dragover' | 'drop',
  dataTransfer: {
    types: string[];
    dropEffect: string;
    getData: (format: string) => string;
  },
  altKey: boolean,
): MouseEvent {
  // jsdom 未实现 DragEvent；用 MouseEvent 保留 altKey，再挂载 DataTransfer 形状。
  const event = new MouseEvent(type, {
    bubbles: true,
    cancelable: true,
    altKey,
  });
  Object.defineProperty(event, 'dataTransfer', { value: dataTransfer });
  return event;
}

afterEach(() => {
  window.sessionStorage.clear();
});

describe('分镜工作台', () => {
  it('按 ?scene=&script= 深链定位并展开子分镜，同时展示三组状态', async () => {
    const fetchMock = createStoryboardFetch();
    const { queryClient } = renderStoryboard(fetchMock, { usePage: true });

    expect(
      await screen.findByLabelText('子分镜 1 画面描述'),
    ).toBeInTheDocument();
    const scriptRow = document.getElementById('script-row-script-1');
    expect(scriptRow).toHaveAttribute('aria-current', 'true');
    expect(
      screen.getByRole('button', { name: '收起脚本 1 子分镜' }),
    ).toHaveAttribute('aria-expanded', 'true');

    const statusGroups = screen.getAllByLabelText('流程、任务、结果状态');
    expect(statusGroups.length).toBeGreaterThanOrEqual(2);
    const scriptStatuses = within(statusGroups[0] as HTMLElement);
    expect(scriptStatuses.getByText('流程')).toBeInTheDocument();
    expect(scriptStatuses.getByText('已拆分')).toBeInTheDocument();
    expect(scriptStatuses.getByText('任务')).toBeInTheDocument();
    expect(scriptStatuses.getByText('空闲')).toBeInTheDocument();
    expect(scriptStatuses.getByText('结果')).toBeInTheDocument();
    expect(scriptStatuses.getByText('未出视频')).toBeInTheDocument();
    expect(screen.getByText('02-01-1')).toBeInTheDocument();

    queryClient.clear();
  });

  it('子分镜时间编辑即时标黄，409 时回读最新资源并保留用户草稿', async () => {
    const original = makeSubshot({ revision: 2, start: 0, end: 5, duration: 5 });
    const fetchMock = createStoryboardFetch({
      subshots: [original],
      patchSubshot: async () =>
        jsonResponse(
          409,
          envelope(
            {
              code: ErrorCode.REVISION_CONFLICT,
              details: {},
              current: {
                ...original,
                revision: 3,
              },
            },
            '资源已被其他人修改，请刷新后重试',
            'req-conflict',
          ),
        ),
    });
    const { queryClient } = renderStoryboard(fetchMock);

    const startInput = await screen.findByLabelText(
      '子分镜 1 开始时间（秒）',
    );
    fireEvent.change(startInput, { target: { value: '2' } });

    expect(await screen.findByText(/时间轴存在断档/)).toBeInTheDocument();
    expect(
      screen.getByText(/子分镜时长与时间区间长度不一致/),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === '/api/subshots/subshot-1' &&
            (init as RequestInit | undefined)?.method === 'PATCH',
        ),
      ).toBe(true);
    });
    const patchCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === '/api/subshots/subshot-1' &&
        (init as RequestInit | undefined)?.method === 'PATCH',
    ) as [string, RequestInit];
    expect(JSON.parse(String(patchCall[1].body))).toEqual({
      revision: 2,
      start: 2,
    });

    expect(
      await screen.findByText('资源已被其他操作更新，草稿已保留。'),
    ).toBeInTheDocument();
    expect(startInput).toHaveValue(2);
    expect(
      screen.getByRole('button', { name: '用草稿覆盖' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: '采用最新版本' }),
    ).toBeInTheDocument();

    queryClient.clear();
  });

  it('缺参考提示不阻断视频生成，并携带当前 revision 与幂等键', async () => {
    const fetchMock = createStoryboardFetch({
      character: makeCharacter({ currentVersionId: null }),
      subshots: [makeSubshot({ firstFrameVersionId: null })],
    });
    const { queryClient } = renderStoryboard(fetchMock);

    expect(
      await screen.findByText(/部分出场人物缺少定妆图，仍可生成视频/),
    ).toBeInTheDocument();
    const videoButton = screen.getByRole('button', { name: /生成视频/ });
    expect(videoButton).toBeEnabled();

    fireEvent.click(videoButton);

    await waitFor(() => {
      expect(findPostCall(fetchMock, '/api/scripts/script-1/video')).toBeDefined();
    });
    const call = findPostCall(fetchMock, '/api/scripts/script-1/video');
    expect(call).toBeDefined();
    expect(new Headers(call?.[1].headers).get('Idempotency-Key')).toBeTruthy();
    expect(JSON.parse(String(call?.[1].body))).toEqual({
      revision: 2,
      useSubshotFirstFrames: true,
    });
    expect(
      await screen.findByText('视频生成任务已排队'),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText(/部分子分镜缺少首帧，将使用文字参考生成/).length,
    ).toBeGreaterThan(0);
    await waitFor(() => expect(videoButton).toBeEnabled());

    queryClient.clear();
  });

  it('拆分对话框提交 replace 模式、revision 与幂等键', async () => {
    const fetchMock = createStoryboardFetch();
    const { queryClient } = renderStoryboard(fetchMock);

    await screen.findByLabelText('子分镜 1 画面描述');
    fireEvent.click(screen.getByRole('button', { name: '拆分' }));
    expect(
      await screen.findByRole('dialog', { name: '拆分子分镜' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/将作废现有 1 个子分镜/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '生成子分镜' }));

    await waitFor(() => {
      expect(findPostCall(fetchMock, '/api/scripts/script-1/split')).toBeDefined();
    });
    const call = findPostCall(fetchMock, '/api/scripts/script-1/split');
    expect(new Headers(call?.[1].headers).get('Idempotency-Key')).toBeTruthy();
    expect(JSON.parse(String(call?.[1].body))).toEqual({
      revision: 2,
      mode: 'replace',
      generateFirstFrames: true,
      targetDuration: 30,
    });
    expect(
      await screen.findByText('拆分子分镜任务已排队'),
    ).toBeInTheDocument();

    queryClient.clear();
  });

  it('解锁需要二次确认并提交最新 revision', async () => {
    const lockedScript = makeScript({
      locked: true,
      lockedAt: '2026-12-22T08:30:00Z',
    });
    const fetchMock = createStoryboardFetch({
      scripts: [lockedScript],
    });
    const { queryClient } = renderStoryboard(fetchMock);

    const content = await screen.findByLabelText('脚本 1 内容');
    expect(content).toHaveAttribute('readonly');
    fireEvent.click(screen.getByRole('button', { name: '解锁' }));
    expect(
      await screen.findByRole('dialog', { name: '解锁脚本' }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '确认解锁' }));

    await waitFor(() => {
      expect(
        findPostCall(fetchMock, '/api/scripts/script-1/unlock'),
      ).toBeDefined();
    });
    const call = findPostCall(fetchMock, '/api/scripts/script-1/unlock');
    expect(JSON.parse(String(call?.[1].body))).toEqual({ revision: 2 });
    expect(await screen.findByText('脚本已解锁')).toBeInTheDocument();

    queryClient.clear();
  });

  it('无脚本空态可打开生成对话框并提交契约字段', async () => {
    const fetchMock = createStoryboardFetch({ scripts: [], subshots: [] });
    const { queryClient } = renderStoryboard(fetchMock, {
      url: '/p/project-1/storyboard?scene=scene-1',
    });

    const generateButtons = await screen.findAllByRole('button', {
      name: '生成分镜脚本',
    });
    await waitFor(() => expect(generateButtons[0]).toBeEnabled());
    fireEvent.click(generateButtons[0]);
    expect(
      await screen.findByRole('dialog', { name: '生成分镜脚本' }),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('生成提示词（可选）'), {
      target: { value: '强调入口关闭的压迫感' },
    });
    fireEvent.change(screen.getByLabelText('目标时长（秒，可选）'), {
      target: { value: '45' },
    });
    fireEvent.click(screen.getByRole('button', { name: '开始生成' }));

    await waitFor(() => {
      expect(findPostCall(fetchMock, '/api/scripts/generate')).toBeDefined();
    });
    const call = findPostCall(fetchMock, '/api/scripts/generate');
    expect(new Headers(call?.[1].headers).get('Idempotency-Key')).toBeTruthy();
    expect(JSON.parse(String(call?.[1].body))).toEqual({
      sceneId: 'scene-1',
      revision: 2,
      prompt: '强调入口关闭的压迫感',
      targetDuration: 45,
    });

    queryClient.clear();
  });

  it('AC-06：素材拖入关键帧格默认替换首帧，Alt 追加为参考帧', async () => {
    const fetchMock = createStoryboardFetch();
    const { queryClient } = renderStoryboard(fetchMock);

    await screen.findByLabelText('子分镜 1 画面描述');
    let dropZone = document.querySelector(
      '[aria-label="子分镜 1 关键帧落点"]',
    ) as HTMLElement;
    const payload = JSON.stringify({
      assetId: 'asset-1',
      assetVersionId: 'av-frame-1',
      kind: 'image',
      name: '入口首帧',
      thumbnailUrl: '/asset-versions/av-frame-1/thumbnail',
    });

    const replaceTransfer = {
      types: ['application/x-storyline-asset'],
      dropEffect: 'none',
      getData: () => payload,
    };
    fireEvent(dropZone, createDragEvent('dragover', replaceTransfer, false));
    expect(await screen.findByText('松开：替换首帧')).toBeInTheDocument();
    fireEvent(dropZone, createDragEvent('drop', replaceTransfer, false));

    await waitFor(() => {
      expect(findPostCall(fetchMock, '/api/references')).toBeDefined();
    });
    const replaceCall = findPostCall(fetchMock, '/api/references');
    expect(JSON.parse(String(replaceCall?.[1].body))).toEqual({
      targetType: 'subshot',
      targetId: 'subshot-1',
      revision: 2,
      assetId: 'asset-1',
      assetVersionId: 'av-frame-1',
      role: 'keyframe',
      isFirst: true,
    });
    expect(await screen.findByText('已替换首帧')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.queryByText('正在挂载素材…')).not.toBeInTheDocument();
    });

    dropZone = document.querySelector(
      '[aria-label="子分镜 1 关键帧落点"]',
    ) as HTMLElement;
    const appendTransfer = {
      types: ['application/x-storyline-asset'],
      dropEffect: 'none',
      getData: () => payload,
    };
    fireEvent(dropZone, createDragEvent('dragover', appendTransfer, true));
    expect(
      await screen.findByText('松开：追加参考帧（Alt）'),
    ).toBeInTheDocument();
    fireEvent(dropZone, createDragEvent('drop', appendTransfer, true));

    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(
        ([url, init]) =>
          url === '/api/references' &&
          (init as RequestInit | undefined)?.method === 'POST',
      );
      expect(calls.length).toBeGreaterThanOrEqual(2);
    });
    const referenceCalls = fetchMock.mock.calls.filter(
      ([url, init]) =>
        url === '/api/references' &&
        (init as RequestInit | undefined)?.method === 'POST',
    );
    const lastReferenceCall = referenceCalls[
      referenceCalls.length - 1
    ] as [string, RequestInit];
    expect(JSON.parse(String(lastReferenceCall[1].body))).toEqual(
      expect.objectContaining({ role: 'keyframe', isFirst: false }),
    );
    expect(await screen.findByText('已追加参考帧')).toBeInTheDocument();

    queryClient.clear();
  });

  it('人物列支持移除与添加，并写回脚本和子分镜的 characterIds', async () => {
    const fetchMock = createStoryboardFetch();
    const { queryClient } = renderStoryboard(fetchMock);

    await screen.findByLabelText('子分镜 1 画面描述');
    const scriptRow = document.getElementById('script-row-script-1');
    expect(scriptRow).not.toBeNull();
    fireEvent.click(
      within(scriptRow as HTMLElement).getAllByRole('button', {
        name: '移除人物 加代子',
      })[0],
    );
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === '/api/scripts/script-1' &&
            (init as RequestInit | undefined)?.method === 'PATCH',
        ),
      ).toBe(true);
    });
    const scriptPatch = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === '/api/scripts/script-1' &&
        (init as RequestInit | undefined)?.method === 'PATCH',
    ) as [string, RequestInit];
    expect(JSON.parse(String(scriptPatch[1].body))).toEqual({
      revision: 2,
      characterIds: [],
    });

    fireEvent.click(
      screen.getByRole('button', { name: '编辑子分镜 1 出场人物' }),
    );
    const picker = await screen.findByRole('dialog', {
      name: '编辑子分镜 1 出场人物',
    });
    const checkbox = within(picker).getByRole('checkbox');
    expect(checkbox).not.toBeChecked();
    fireEvent.click(checkbox);
    fireEvent.click(within(picker).getByRole('button', { name: '应用人物' }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === '/api/subshots/subshot-1' &&
            (init as RequestInit | undefined)?.method === 'PATCH',
        ),
      ).toBe(true);
    });
    const subshotPatch = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === '/api/subshots/subshot-1' &&
        (init as RequestInit | undefined)?.method === 'PATCH',
    ) as [string, RequestInit];
    expect(JSON.parse(String(subshotPatch[1].body))).toEqual({
      revision: 2,
      characterIds: ['character-1'],
    });

    queryClient.clear();
  });

  it('关键帧格可从素材库选图，并用素材库参考图生成新图', async () => {
    const frameAsset = makeAsset();
    const portraitAsset = makeAsset({
      id: 'asset-portrait',
      originalName: '1.jpg',
      description: '加代子的四张定妆候选',
      group: 'portrait',
      tags: ['demo', 'portrait', '加代子'],
      currentVersionId: 'av-portrait-1',
      thumbnailVersionId: 'av-portrait-1',
      thumbnailUrl: '/asset-versions/av-portrait-1/thumbnail',
    });
    const fetchMock = createStoryboardFetch({
      assets: [frameAsset, portraitAsset],
    });
    const { queryClient } = renderStoryboard(fetchMock);

    await screen.findByLabelText('子分镜 1 画面描述');
    fireEvent.click(
      screen.getByRole('button', {
        name: '子分镜 1 从素材库选择关键帧',
      }),
    );
    const picker = await screen.findByRole('dialog', {
      name: '从素材库选择关键帧',
    });
    fireEvent.click(
      await within(picker).findByRole('button', {
        name: '选择素材 入口关键帧.png',
      }),
    );
    fireEvent.click(within(picker).getByRole('button', { name: '设为首帧' }));
    await waitFor(() => {
      expect(findPostCall(fetchMock, '/api/references')).toBeDefined();
    });
    const referenceCall = findPostCall(fetchMock, '/api/references');
    expect(JSON.parse(String(referenceCall?.[1].body))).toEqual({
      targetType: 'subshot',
      targetId: 'subshot-1',
      revision: 2,
      assetId: 'asset-1',
      assetVersionId: 'av-frame-1',
      role: 'keyframe',
      isFirst: true,
    });

    fireEvent.click(
      screen.getByRole('button', { name: '子分镜 1 生成新关键帧' }),
    );
    const generator = await screen.findByRole('dialog', {
      name: '生成关键帧 · 子分镜 1',
    });
    fireEvent.click(
      within(generator).getByRole('button', { name: '参考图生图' }),
    );
    fireEvent.click(
      await within(generator).findByRole('button', {
        name: '选择素材 加代子的四张定妆候选',
      }),
    );
    fireEvent.change(within(generator).getByLabelText('关键帧生图提示词'), {
      target: { value: '保持加代子定妆形象，生成地下城入口镜头' },
    });
    fireEvent.click(
      within(generator).getByRole('button', { name: '开始生成' }),
    );
    await waitFor(() => {
      expect(
        findPostCall(fetchMock, '/api/subshots/subshot-1/keyframes'),
      ).toBeDefined();
    });
    const keyframeCall = findPostCall(
      fetchMock,
      '/api/subshots/subshot-1/keyframes',
    );
    expect(JSON.parse(String(keyframeCall?.[1].body))).toEqual({
      revision: 2,
      isFirst: true,
      prompt: '保持加代子定妆形象，生成地下城入口镜头',
      references: [
        {
          assetId: 'asset-portrait',
          assetVersionId: 'av-portrait-1',
          role: 'character',
        },
      ],
      count: 1,
    });

    queryClient.clear();
  });
});
