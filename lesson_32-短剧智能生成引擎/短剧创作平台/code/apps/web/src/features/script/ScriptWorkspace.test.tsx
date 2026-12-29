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

import {
  AspectRatio,
  ErrorCode,
  JobState,
} from '@/shared/contracts';

import { ScriptWorkspace } from './ScriptWorkspace';

import type { Job, Project, Scene } from '@/shared/contracts';

const NOW = '2026-12-22T01:00:00Z';
const queryClients: QueryClient[] = [];

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'X-Request-ID': 'req-test',
    },
  });
}

function envelope<T>(data: T, message = 'ok', requestId = 'req-test') {
  return { data, message, requestId };
}

function createQueryClient(): QueryClient {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  queryClients.push(client);
  return client;
}

function makeProject(overrides: Partial<Project> = {}): Project {
  return {
    id: 'project-1',
    name: '雨夜',
    genre: '悬疑',
    aspectRatio: AspectRatio.Value9_16,
    stylePreset: '写实',
    originalText: '旧原文',
    revision: 2,
    sceneCount: 0,
    scriptCount: 0,
    scriptDoneCount: 0,
    pointsSpent: 0,
    coverAssetVersionId: null,
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

function makeScene(overrides: Partial<Scene> = {}): Scene {
  return {
    id: 'scene-1',
    projectId: 'project-1',
    number: 1,
    sortOrder: 0,
    title: '雨夜重逢',
    location: '街口',
    characters: ['林夏', '陈默'],
    conflict: '旧误会尚未解开',
    summary: '两人在雨夜街口再次相遇。',
    confirmed: false,
    revision: 1,
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

function makeJob(overrides: Partial<Job> = {}): Job {
  return {
    id: 'job-1',
    jobId: 'job-1',
    projectId: 'project-1',
    jobType: 'scene.generate',
    state: JobState.queued,
    progress: 0,
    estimatedPoints: 1,
    releasedPoints: 0,
    attempt: 0,
    maxAttempts: 2,
    cancelRequested: false,
    errorCode: null,
    errorMessage: null,
    result: {},
    warnings: [],
    createdAt: NOW,
    updatedAt: NOW,
    startedAt: null,
    finishedAt: null,
    ...overrides,
  };
}

function renderWorkspace(queryClient: QueryClient) {
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter
        initialEntries={['/p/project-1/script']}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Routes>
          <Route
            path="/p/:projectId/script"
            element={<ScriptWorkspace />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  queryClients.splice(0).forEach((client) => client.clear());
});

describe('剧本工作台', () => {
  it('保存原文后创建场次生成任务，轮询 Job 完成并刷新场次', async () => {
    const project = makeProject();
    const generatedScene = makeScene();
    let sceneListRequests = 0;
    let jobRequests = 0;
    let generateBody: unknown = null;
    let generateKey: string | null = null;

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        const method = init?.method ?? 'GET';
        if (url === '/api/projects/project-1' && method === 'GET') {
          return jsonResponse(200, envelope(project));
        }
        if (url === '/api/projects/project-1/scenes' && method === 'GET') {
          sceneListRequests += 1;
          return jsonResponse(
            200,
            envelope(sceneListRequests === 1 ? [] : [generatedScene]),
          );
        }
        if (url === '/api/projects/project-1' && method === 'PATCH') {
          const body = JSON.parse(String(init?.body));
          expect(body).toEqual({ revision: 2, originalText: '新原文' });
          return jsonResponse(
            200,
            envelope({ ...project, revision: 3, originalText: '新原文' }),
          );
        }
        if (url === '/api/scenes/generate' && method === 'POST') {
          generateBody = JSON.parse(String(init?.body));
          generateKey = new Headers(init?.headers).get('Idempotency-Key');
          return jsonResponse(200, envelope(makeJob()));
        }
        if (url === '/api/jobs/job-1') {
          jobRequests += 1;
          return jsonResponse(
            200,
            envelope(
              makeJob({
                state:
                  jobRequests === 1
                    ? JobState.running
                    : JobState.succeeded,
                progress: jobRequests === 1 ? 50 : 100,
              }),
            ),
          );
        }
        throw new Error(`未模拟请求：${method} ${url}`);
      },
    );
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = createQueryClient();

    renderWorkspace(queryClient);

    const sourceInput = await screen.findByLabelText('小说原文或梗概');
    fireEvent.change(sourceInput, { target: { value: '新原文' } });
    fireEvent.click(
      screen.getByRole('button', { name: '保存并生成场次' }),
    );

    expect(
      await screen.findByText('场次生成完成，列表已刷新', undefined, {
        timeout: 3_000,
      }),
    ).toBeInTheDocument();
    expect(await screen.findByDisplayValue('雨夜重逢')).toBeInTheDocument();
    expect(generateBody).toEqual({
      projectId: 'project-1',
      text: '新原文',
      revision: 3,
      replaceExisting: false,
    });
    expect(generateKey).toBeTruthy();
    expect(sceneListRequests).toBeGreaterThanOrEqual(2);
  });

  it('场次行内编辑遇到 409 时保留草稿并展示服务端错误提示', async () => {
    const project = makeProject({ originalText: '' });
    const scene = makeScene({
      title: '原始标题',
      revision: 2,
    });
    const latestScene = makeScene({
      title: '服务端最新标题',
      revision: 3,
    });
    let patchCalls = 0;
    let patchBody: unknown = null;

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        const method = init?.method ?? 'GET';
        if (url === '/api/projects/project-1' && method === 'GET') {
          return jsonResponse(200, envelope(project));
        }
        if (url === '/api/projects/project-1/scenes' && method === 'GET') {
          return jsonResponse(200, envelope([scene]));
        }
        if (url === '/api/scenes/scene-1' && method === 'PATCH') {
          patchCalls += 1;
          patchBody = JSON.parse(String(init?.body));
          return jsonResponse(409, {
            data: {
              code: ErrorCode.REVISION_CONFLICT,
              details: {},
              current: latestScene,
            },
            message: '资源已被其他人修改，请刷新后重试',
            requestId: 'req-conflict',
          });
        }
        throw new Error(`未模拟请求：${method} ${url}`);
      },
    );
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = createQueryClient();

    renderWorkspace(queryClient);

    const titleInput = await screen.findByLabelText('场次标题');
    fireEvent.change(titleInput, { target: { value: '我的草稿标题' } });

    await waitFor(
      () => {
        expect(patchCalls).toBe(1);
      },
      { timeout: 2_000 },
    );
    expect(patchBody).toEqual({
      revision: 2,
      title: '我的草稿标题',
    });
    expect(
      await screen.findByText('资源已被其他人修改，请刷新后重试'),
    ).toBeInTheDocument();
    expect(titleInput).toHaveValue('我的草稿标题');

    await new Promise((resolve) => window.setTimeout(resolve, 750));
    expect(patchCalls).toBe(1);

    fireEvent.click(
      screen.getByRole('button', { name: '载入最新版本' }),
    );
    expect(titleInput).toHaveValue('服务端最新标题');
    expect(
      screen.queryByText('资源已被其他人修改，请刷新后重试'),
    ).not.toBeInTheDocument();
  });

  it('未确认场次禁用生成分镜，确认动作携带幂等键并触发任务', async () => {
    const project = makeProject({ originalText: '' });
    const scene = makeScene({ revision: 1 });
    const confirmedScene = makeScene({
      confirmed: true,
      revision: 2,
    });
    const confirmJob = makeJob({
      id: 'job-confirm',
      jobId: 'job-confirm',
      jobType: 'character.sync',
    });
    let confirmKey: string | null = null;

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        const method = init?.method ?? 'GET';
        if (url === '/api/projects/project-1' && method === 'GET') {
          return jsonResponse(200, envelope(project));
        }
        if (url === '/api/projects/project-1/scenes' && method === 'GET') {
          return jsonResponse(200, envelope([scene]));
        }
        if (
          url === '/api/scenes/scene-1/confirm?revision=1' &&
          method === 'POST'
        ) {
          confirmKey = new Headers(init?.headers).get('Idempotency-Key');
          return jsonResponse(
            200,
            envelope({
              ...confirmedScene,
              scene: confirmedScene,
              jobId: 'job-confirm',
              job: confirmJob,
              state: JobState.queued,
              estimatedPoints: 1,
            }),
          );
        }
        if (url === '/api/jobs/job-confirm') {
          return jsonResponse(
            200,
            envelope({
              ...confirmJob,
              state: JobState.succeeded,
              progress: 100,
            }),
          );
        }
        throw new Error(`未模拟请求：${method} ${url}`);
      },
    );
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = createQueryClient();

    renderWorkspace(queryClient);

    const row = await screen.findByTestId('scene-row-scene-1');
    const gatedGenerate = within(row).getByRole('button', {
      name: '生成分镜',
    });
    expect(gatedGenerate).toBeDisabled();
    expect(gatedGenerate.parentElement).toHaveAttribute(
      'title',
      '先确认剧本场次',
    );

    fireEvent.click(
      within(row).getByRole('button', { name: '确认场次' }),
    );

    await waitFor(() => {
      expect(confirmKey).toBeTruthy();
      expect(
        within(screen.getByTestId('scene-row-scene-1')).getByText('已确认'),
      ).toBeInTheDocument();
    });

    const enabledGenerate = within(
      screen.getByTestId('scene-row-scene-1'),
    ).getByRole('button', { name: '生成分镜' });
    expect(enabledGenerate).not.toBeDisabled();
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          url === '/api/scenes/scene-1/confirm?revision=1' &&
          init?.method === 'POST',
      ),
    ).toBe(true);
  });

  it('新增、移动和删除场次都通过现有接口回写列表', async () => {
    let project = makeProject({ originalText: '', revision: 2 });
    let scenes = [
      makeScene({ id: 'scene-1', number: 1, sortOrder: 0, title: '第一场' }),
      makeScene({ id: 'scene-2', number: 2, sortOrder: 1, title: '第二场' }),
    ];
    let createBody: unknown = null;
    let reorderBody: unknown = null;
    let deletedUrl: string | null = null;

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        const method = init?.method ?? 'GET';
        if (url === '/api/projects/project-1' && method === 'GET') {
          return jsonResponse(200, envelope(project));
        }
        if (url === '/api/projects/project-1/scenes' && method === 'GET') {
          return jsonResponse(200, envelope(scenes));
        }
        if (url === '/api/projects/project-1/scenes' && method === 'POST') {
          createBody = JSON.parse(String(init?.body));
          const created = makeScene({
            id: 'scene-3',
            number: 3,
            sortOrder: 2,
            title: '',
            location: null,
            characters: [],
            conflict: '',
            summary: '',
          });
          scenes = [...scenes, created];
          return jsonResponse(200, envelope(created));
        }
        if (
          url === '/api/projects/project-1/scenes/reorder' &&
          method === 'POST'
        ) {
          reorderBody = JSON.parse(String(init?.body));
          const order = (reorderBody as { sceneIds: string[] }).sceneIds;
          scenes = order.map((sceneId, index) => {
            const found = scenes.find((scene) => scene.id === sceneId);
            if (!found) {
              throw new Error(`排序包含未知场次 ${sceneId}`);
            }
            return {
              ...found,
              sortOrder: index,
              revision: found.revision + 1,
            };
          });
          project = { ...project, revision: 3 };
          return jsonResponse(200, envelope(scenes));
        }
        if (url.startsWith('/api/scenes/scene-2?revision=') && method === 'DELETE') {
          deletedUrl = url;
          scenes = scenes.filter((scene) => scene.id !== 'scene-2');
          return jsonResponse(
            200,
            envelope({ id: 'scene-2', deleted: true }),
          );
        }
        throw new Error(`未模拟请求：${method} ${url}`);
      },
    );
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = createQueryClient();

    renderWorkspace(queryClient);

    await screen.findByTestId('scene-row-scene-1');
    fireEvent.click(screen.getByRole('button', { name: '新增场次' }));
    await screen.findByTestId('scene-row-scene-3');
    expect(createBody).toEqual({
      title: '',
      location: null,
      characters: [],
      conflict: '',
      summary: '',
    });

    fireEvent.click(
      within(screen.getByTestId('scene-row-scene-1')).getByRole('button', {
        name: '下移场次',
      }),
    );

    await waitFor(() => {
      expect(reorderBody).toEqual({
        revision: 2,
        sceneIds: ['scene-2', 'scene-1', 'scene-3'],
      });
    });

    const rowToDelete = screen.getByTestId('scene-row-scene-2');
    fireEvent.click(
      within(rowToDelete).getByRole('button', { name: '删除' }),
    );
    const dialog = screen.getByRole('dialog', { name: '删除场次' });
    fireEvent.click(
      within(dialog).getByRole('button', { name: '确认删除' }),
    );

    await waitFor(() => {
      expect(screen.queryByTestId('scene-row-scene-2')).not.toBeInTheDocument();
    });
    expect(deletedUrl).toMatch(/^\/api\/scenes\/scene-2\?revision=\d+$/);
  });
});
