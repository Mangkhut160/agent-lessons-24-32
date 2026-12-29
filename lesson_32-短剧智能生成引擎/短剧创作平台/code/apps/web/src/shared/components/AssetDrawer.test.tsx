import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AspectRatio, AssetKind } from '@/shared/contracts';

import { AssetDrawer } from './AssetDrawer';
import { useWorkspaceStore } from '@/shared/store/workspace';

import type { Asset, Project } from '@/shared/contracts';

const NOW = '2026-12-22T08:00:00Z';

function envelope(data: unknown) {
  return {
    data,
    message: 'ok',
    requestId: 'req-assets',
  };
}

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('全局素材库抽屉', () => {
  afterEach(() => {
    useWorkspaceStore.setState({ assetDrawerOpen: false });
    vi.unstubAllGlobals();
  });

  it('在项目列表页自动选择当前项目并展示流浪地球素材', async () => {
    const project: Project = {
      id: 'project-1',
      name: '流浪地球·逃逸时代',
      genre: '科幻',
      aspectRatio: AspectRatio.Value9_16,
      stylePreset: '写实',
      originalText: '',
      revision: 1,
      sceneCount: 3,
      scriptCount: 14,
      scriptDoneCount: 0,
      pointsSpent: 0,
      createdAt: NOW,
      updatedAt: NOW,
    };
    const asset: Asset = {
      id: 'asset-1',
      projectId: project.id,
      kind: AssetKind.image,
      source: 'fixture',
      originalName: '入口关键帧.png',
      description: '地下城入口关键帧',
      tags: ['demo', 'keyframe'],
      revision: 1,
      group: 'keyframe',
      referenceCount: 1,
      versionCount: 1,
      currentVersionId: 'avr-1',
      thumbnailVersionId: 'avr-1',
      thumbnailUrl: '/asset-versions/avr-1/thumbnail',
      versions: [],
      references: [],
      createdAt: NOW,
      updatedAt: NOW,
    };
    const fetchMock = vi.fn(async (url: string) => {
      if (url === '/api/projects') {
        return jsonResponse(envelope([project]));
      }
      if (url === '/api/projects/project-1/assets') {
        return jsonResponse(envelope([asset]));
      }
      throw new Error(`未处理的测试请求：${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    useWorkspaceStore.setState({ assetDrawerOpen: true });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/projects']}>
          <AssetDrawer />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('流浪地球·逃逸时代')).toBeInTheDocument();
    expect(await screen.findByText('入口关键帧.png')).toBeInTheDocument();
    expect(screen.queryByText('请先进入项目')).not.toBeInTheDocument();

    queryClient.clear();
  });
});
