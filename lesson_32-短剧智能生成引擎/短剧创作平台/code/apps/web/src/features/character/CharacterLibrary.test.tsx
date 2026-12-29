import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { CharacterLibrary } from './CharacterLibrary';
import {
  CharacterStatus,
  JobState,
} from './types';

import type {
  CharacterJob,
  CharacterPortraitVersion,
  CharacterView,
} from './types';

const NOW = '2026-12-21T08:00:00Z';
const CHARACTER_PATH = '/api/projects/project-1/characters';
const CHARACTER_API = '/api/characters/char-1';

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(
    JSON.stringify({
      data,
      message: status >= 400 ? '请求失败' : 'ok',
      requestId: 'req-test',
    }),
    {
      status,
      headers: { 'Content-Type': 'application/json' },
    },
  );
}

function errorResponse(
  status: number,
  code: string,
  message: string,
  current?: unknown,
): Response {
  return new Response(
    JSON.stringify({
      data: {
        code,
        details: {},
        ...(current !== undefined ? { current } : {}),
      },
      message,
      requestId: 'req-error',
    }),
    {
      status,
      headers: { 'Content-Type': 'application/json' },
    },
  );
}

function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

function renderLibrary(queryClient = createQueryClient()) {
  const result = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter
        initialEntries={['/p/project-1/characters']}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <CharacterLibrary projectId="project-1" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...result, queryClient };
}

function makeVersion(
  id: string,
  versionNo: number,
): CharacterPortraitVersion {
  return {
    id,
    assetId: 'asset-portrait-1',
    versionNo,
    storageKey: `portraits/${id}.jpg`,
    thumbnailKey: `thumbnails/${id}.webp`,
    mimeType: 'image/jpeg',
    width: 1024,
    height: 1536,
    duration: null,
    sizeBytes: 2048,
    checksum: 'checksum',
    providerMetadata: {},
    generationRecordId: null,
    revision: 1,
    createdAt: NOW,
    updatedAt: NOW,
  };
}

function makeCharacter(
  overrides: Partial<CharacterView> = {},
): CharacterView {
  return {
    id: 'char-1',
    projectId: 'project-1',
    name: '加代子',
    aliases: ['山彬加代子'],
    description: '黑色短发，神情冷静。',
    appearanceOrder: 1,
    status: CharacterStatus.active,
    currentVersionId: 'av-v2',
    revision: 3,
    sceneCount: 2,
    subshotCount: 4,
    videoCount: 1,
    portraitAssetId: 'asset-portrait-1',
    thumbnailVersionId: 'av-v2',
    thumbnailUrl: '/asset-versions/av-v2/thumbnail',
    portraitVersions: [makeVersion('av-v2', 2), makeVersion('av-v1', 1)],
    variants: [],
    appearances: [
      {
        sceneId: 'scene-1',
        sceneNumber: 1,
        sceneTitle: '地下城',
        subshotCount: 2,
      },
    ],
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

function makeJob(
  id: string,
  state: JobState,
  overrides: Partial<CharacterJob> = {},
): CharacterJob {
  return {
    id,
    jobId: id,
    projectId: 'project-1',
    jobType: 'portrait.generate',
    state,
    progress: 0,
    estimatedPoints: 4,
    releasedPoints: 0,
    attempt: 1,
    maxAttempts: 3,
    cancelRequested: false,
    errorCode: null,
    errorMessage: null,
    result: {},
    warnings: [],
    voidedSubshotCount: null,
    impact: null,
    createdAt: NOW,
    updatedAt: NOW,
    startedAt: null,
    finishedAt: null,
    ...overrides,
  };
}

function readJsonBody(init?: RequestInit): Record<string, unknown> {
  const body = init?.body;
  if (typeof body !== 'string') {
    return {};
  }
  return JSON.parse(body) as Record<string, unknown>;
}

describe('角色库', () => {
  it('没有角色时展示空态并保留前往剧本入口', async () => {
    const fetchMock = vi.fn(async () => jsonResponse([]));
    vi.stubGlobal('fetch', fetchMock);

    renderLibrary();

    expect(
      await screen.findByRole('heading', { name: '还没有角色' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '前往剧本' })).toHaveAttribute(
      'href',
      '/p/project-1/script',
    );
    expect(fetchMock).toHaveBeenCalledWith(
      CHARACTER_PATH,
      expect.any(Object),
    );
  });

  it('展示角色与定妆版本栈，保存编辑并携带 revision 切换启用状态', async () => {
    let current = makeCharacter({
      status: CharacterStatus.disabled,
      revision: 3,
    });
    const patchBodies: Record<string, unknown>[] = [];

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        if (url === CHARACTER_PATH && !init?.method) {
          return jsonResponse([current]);
        }
        if (url === CHARACTER_API && init?.method === 'PATCH') {
          const body = readJsonBody(init);
          patchBodies.push(body);
          const next: CharacterView = {
            ...current,
            ...(typeof body.name === 'string' ? { name: body.name } : {}),
            ...(Array.isArray(body.aliases)
              ? {
                  aliases: body.aliases.filter(
                    (item): item is string => typeof item === 'string',
                  ),
                }
              : {}),
            ...(typeof body.description === 'string'
              ? { description: body.description }
              : {}),
            ...(body.status === CharacterStatus.active ||
            body.status === CharacterStatus.disabled
              ? { status: body.status }
              : {}),
            revision: current.revision + 1,
            updatedAt: NOW,
          };
          current = next;
          return jsonResponse(next);
        }
        return jsonResponse({});
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    renderLibrary();

    expect(
      await screen.findByRole('heading', { name: '加代子' }),
    ).toBeInTheDocument();
    expect(screen.getAllByText('山彬加代子').length).toBeGreaterThan(0);
    expect(screen.getByAltText('加代子 当前定妆图')).toHaveAttribute(
      'src',
      '/api/asset-versions/av-v2/content',
    );
    expect(screen.getByAltText('版本 v2 缩略图')).toHaveAttribute(
      'src',
      '/api/asset-versions/av-v2/thumbnail',
    );
    expect(screen.getByAltText('版本 v1 缩略图')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: '版本 v2，当前定妆图' }),
    ).toBeDisabled();

    const stats = screen.getByLabelText('角色统计');
    expect(within(stats).getByText('出场场次')).toBeInTheDocument();
    expect(within(stats).getByText('2')).toBeInTheDocument();
    expect(within(stats).getByText('4')).toBeInTheDocument();
    expect(within(stats).getByText('1')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('角色描述'), {
      target: { value: '新的角色描述' },
    });
    fireEvent.change(screen.getByLabelText('添加别名'), {
      target: { value: '加代子酱、山彬' },
    });
    fireEvent.click(screen.getByRole('button', { name: '添加' }));
    fireEvent.click(screen.getByRole('button', { name: '保存修改' }));

    expect(await screen.findByText('角色信息已保存')).toBeInTheDocument();
    expect(patchBodies[0]).toEqual({
      revision: 3,
      name: '加代子',
      aliases: ['山彬加代子', '加代子酱', '山彬'],
      description: '新的角色描述',
    });

    fireEvent.click(screen.getByRole('button', { name: '激活角色' }));
    expect(
      await screen.findByRole('button', { name: '停用角色' }),
    ).toBeInTheDocument();
    expect(patchBodies[1]).toEqual({
      revision: 4,
      status: CharacterStatus.active,
    });
  });

  it('更换当前版本前读取影响范围，并分别提交 newOnly 与 markStale', async () => {
    let current = makeCharacter({
      revision: 3,
      currentVersionId: 'av-v2',
      portraitVersions: [
        makeVersion('av-v3', 3),
        makeVersion('av-v2', 2),
        makeVersion('av-v1', 1),
      ],
    });
    const selectionBodies: Record<string, unknown>[] = [];
    let impactCalls = 0;

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        if (url === CHARACTER_PATH && !init?.method) {
          return jsonResponse([current]);
        }
        if (
          url === `${CHARACTER_API}/portrait-impact` &&
          !init?.method
        ) {
          impactCalls += 1;
          return jsonResponse({
            characterId: 'char-1',
            subshotCount: 3,
            videoScriptCount: 1,
            affectedSubshots: [
              {
                subshotId: 'sub-1',
                scriptId: 'script-12',
                sceneId: 'scene-4',
                number: 2,
                start: 1,
                end: 2.5,
              },
            ],
            affectedScripts: [
              {
                scriptId: 'script-12',
                sceneId: 'scene-4',
                number: 12,
                hasVideo: true,
                currentVideoVersionId: 'video-1',
              },
            ],
          });
        }
        if (
          url === `${CHARACTER_API}/current-portrait` &&
          init?.method === 'POST'
        ) {
          const body = readJsonBody(init);
          selectionBodies.push(body);
          current = {
            ...current,
            currentVersionId:
              typeof body.assetVersionId === 'string'
                ? body.assetVersionId
                : current.currentVersionId,
            revision: current.revision + 1,
            updatedAt: NOW,
          };
          return jsonResponse(current);
        }
        return jsonResponse({});
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    renderLibrary();
    await screen.findByRole('heading', { name: '加代子' });

    fireEvent.click(
      screen.getByRole('button', { name: '将版本 v3 设为当前定妆图' }),
    );
    const firstDialog = await screen.findByRole('dialog', {
      name: '更换当前定妆图',
    });
    const firstStats = within(firstDialog).getByLabelText('替换影响范围');
    await waitFor(() => {
      expect(within(firstStats).getByText('3')).toBeInTheDocument();
    });
    expect(within(firstStats).getByText('1')).toBeInTheDocument();
    expect(
      within(firstDialog).getByRole('link', { name: '定位子分镜 #2' }),
    ).toHaveAttribute(
      'href',
      '/p/project-1/storyboard?scene=scene-4&script=script-12&subshot=sub-1',
    );
    expect(
      within(firstDialog).getByRole('link', { name: '定位脚本 #12' }),
    ).toBeInTheDocument();
    expect(
      within(firstDialog).getByRole('button', { name: '仅新生成使用' }),
    ).toBeEnabled();
    expect(
      within(firstDialog).getByRole('button', {
        name: '切换并标记需重抽',
      }),
    ).toBeEnabled();

    fireEvent.click(
      within(firstDialog).getByRole('button', { name: '仅新生成使用' }),
    );
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(selectionBodies[0]).toEqual({
      revision: 3,
      assetVersionId: 'av-v3',
      replacementMode: 'newOnly',
    });

    fireEvent.click(
      screen.getByRole('button', { name: '将版本 v1 设为当前定妆图' }),
    );
    const secondDialog = await screen.findByRole('dialog', {
      name: '更换当前定妆图',
    });
    await waitFor(() => {
      expect(
        within(secondDialog).getByRole('button', {
          name: '切换并标记需重抽',
        }),
      ).toBeEnabled();
    });
    fireEvent.click(
      within(secondDialog).getByRole('button', {
        name: '切换并标记需重抽',
      }),
    );
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(selectionBodies[1]).toEqual({
      revision: 4,
      assetVersionId: 'av-v1',
      replacementMode: 'markStale',
    });
    expect(impactCalls).toBeGreaterThanOrEqual(1);
  });

  it('生成定妆传递幂等键，展示生成进度并支持取消', async () => {
    const current = makeCharacter({
      revision: 2,
      description: '角色描述',
      currentVersionId: 'av-v2',
      portraitVersions: [makeVersion('av-v2', 2)],
    });
    const postHeaders: Headers[] = [];
    const postBodies: Record<string, unknown>[] = [];
    let cancelCalled = false;

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        if (url === CHARACTER_PATH && !init?.method) {
          return jsonResponse([current]);
        }
        if (url === `${CHARACTER_API}/portraits` && init?.method === 'POST') {
          postHeaders.push(new Headers(init.headers));
          postBodies.push(readJsonBody(init));
          return jsonResponse(
            {
              ...makeJob('job-1', JobState.queued),
              candidateCount: 4,
            },
            200,
          );
        }
        if (url === '/api/jobs/job-1' && !init?.method) {
          return jsonResponse(
            makeJob('job-1', JobState.running, {
              progress: 45,
              startedAt: NOW,
            }),
          );
        }
        if (url === '/api/jobs/job-1' && init?.method === 'DELETE') {
          cancelCalled = true;
          return jsonResponse(
            makeJob('job-1', JobState.canceled, {
              progress: 45,
              finishedAt: NOW,
            }),
          );
        }
        return jsonResponse({});
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    renderLibrary();
    await screen.findByRole('heading', { name: '加代子' });

    fireEvent.click(screen.getByRole('button', { name: '生成定妆照' }));

    const progressbar = await screen.findByRole('progressbar', {
      name: '生成定妆进度',
    });
    expect(progressbar).toHaveAttribute('aria-valuenow', '45');
    expect(screen.getByText('生成中 45%')).toBeInTheDocument();
    expect(postBodies[0]).toEqual({
      revision: 2,
      prompt: '角色描述',
    });
    expect(postHeaders[0]?.get('Idempotency-Key')).toMatch(
      /^portrait-char-1-/,
    );
    expect(
      screen.getByRole('button', { name: '取消生成' }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '取消生成' }));
    expect(await screen.findByText('已取消')).toBeInTheDocument();
    expect(
      await screen.findByRole('button', { name: '重新生成' }),
    ).toBeInTheDocument();
    expect(cancelCalled).toBe(true);
  });

  it('保存遇到 409 时保留草稿并使用后端最新 revision 再次保存', async () => {
    let current = makeCharacter({
      revision: 3,
      description: '原描述',
    });
    const patchBodies: Record<string, unknown>[] = [];

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        if (url === CHARACTER_PATH && !init?.method) {
          return jsonResponse([current]);
        }
        if (url === CHARACTER_API && init?.method === 'PATCH') {
          const body = readJsonBody(init);
          patchBodies.push(body);
          if (patchBodies.length === 1) {
            current = {
              ...current,
              description: '他处更新',
              revision: 4,
              updatedAt: NOW,
            };
            return errorResponse(
              409,
              'REVISION_CONFLICT',
              '角色已被其他操作更新',
              current,
            );
          }
          current = {
            ...current,
            description:
              typeof body.description === 'string'
                ? body.description
                : current.description,
            revision: current.revision + 1,
            updatedAt: NOW,
          };
          return jsonResponse(current);
        }
        return jsonResponse({});
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    renderLibrary();
    await screen.findByRole('heading', { name: '加代子' });

    fireEvent.change(screen.getByLabelText('角色描述'), {
      target: { value: '我的草稿' },
    });
    fireEvent.click(screen.getByRole('button', { name: '保存修改' }));

    expect(
      await screen.findByText(/已载入最新版本/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('角色描述')).toHaveValue('我的草稿');

    fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
    expect(await screen.findByText('角色信息已保存')).toBeInTheDocument();
    expect(patchBodies[0]?.revision).toBe(3);
    expect(patchBodies[1]?.revision).toBe(4);
    expect(patchBodies[1]?.description).toBe('我的草稿');
  });
});
