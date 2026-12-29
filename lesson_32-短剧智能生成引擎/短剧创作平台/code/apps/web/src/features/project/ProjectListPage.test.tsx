import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { AspectRatio } from '@contracts/types';

import { ProjectListPage } from '@/features/project/ProjectListPage';

import type { Project } from '@/shared/contracts';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

function renderProjectList(queryClient: QueryClient) {
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter
        initialEntries={['/projects']}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Routes>
          <Route path="/projects" element={<ProjectListPage />} />
          <Route
            path="/p/:projectId/script"
            element={<LocationDisplay />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('项目列表页', () => {
  it('接口返回空列表时显示空态与新建入口', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, {
        data: [],
        message: 'ok',
        requestId: 'req-empty',
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = createQueryClient();

    renderProjectList(queryClient);

    expect(
      await screen.findByRole('heading', { name: '还没有项目' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: '新建项目' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/projects');

    queryClient.clear();
  });

  it('新建项目成功后提交契约字段并进入剧本页', async () => {
    const now = '2026-12-21T08:00:00Z';
    const createdProject: Project = {
      id: 'project-new',
      name: '雨夜',
      genre: '悬疑',
      aspectRatio: AspectRatio.Value9_16,
      stylePreset: '写实',
      originalText: '',
      revision: 1,
      sceneCount: 0,
      scriptCount: 0,
      scriptDoneCount: 0,
      pointsSpent: 0,
      createdAt: now,
      updatedAt: now,
    };

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit): Promise<Response> => {
        if (url === '/api/projects' && init?.method === 'POST') {
          return jsonResponse(200, {
            data: createdProject,
            message: '项目已创建',
            requestId: 'req-create',
          });
        }
        return jsonResponse(200, {
          data: [],
          message: 'ok',
          requestId: 'req-list',
        });
      },
    );
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = createQueryClient();

    renderProjectList(queryClient);

    fireEvent.click(
      await screen.findByRole('button', { name: '新建项目' }),
    );
    fireEvent.click(screen.getByRole('button', { name: '创建项目' }));
    expect(await screen.findByText('请输入项目名称')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('项目名称'), {
      target: { value: '  雨夜  ' },
    });
    fireEvent.change(screen.getByLabelText('题材'), {
      target: { value: '悬疑' },
    });
    fireEvent.change(screen.getByLabelText('画幅'), {
      target: { value: AspectRatio.Value9_16 },
    });
    fireEvent.click(screen.getByRole('button', { name: '写实' }));
    fireEvent.click(screen.getByRole('button', { name: '创建项目' }));

    expect(await screen.findByTestId('location')).toHaveTextContent(
      '/p/project-new/script',
    );

    const createCall = fetchMock.mock.calls.find(
      ([url, init]) => url === '/api/projects' && init?.method === 'POST',
    );
    expect(createCall).toBeDefined();
    const body = createCall?.[1]?.body;
    expect(typeof body).toBe('string');
    expect(JSON.parse(String(body))).toEqual({
      name: '雨夜',
      genre: '悬疑',
      aspectRatio: AspectRatio.Value9_16,
      stylePreset: '写实',
      originalText: '',
    });

    queryClient.clear();
  });
});
