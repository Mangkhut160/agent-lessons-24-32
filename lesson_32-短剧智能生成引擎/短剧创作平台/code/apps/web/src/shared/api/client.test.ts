import { describe, expect, it, vi } from 'vitest';

import { ErrorCode } from '@contracts/types';

import {
  ApiError,
  apiRequest,
  apiRequestEnvelope,
  toApiAssetUrl,
} from '@/shared/api/client';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'X-Request-ID': 'req-header',
    },
  });
}

describe('统一 API 客户端', () => {
  it('解析成功响应的 data、message 与 requestId', async () => {
    const successBody = {
      data: { status: 'ok' },
      message: 'ok',
      requestId: 'req-success',
    };
    const fetchMock = vi
      .fn()
      .mockImplementation(async () => jsonResponse(200, successBody));
    vi.stubGlobal('fetch', fetchMock);

    const envelope = await apiRequestEnvelope<{ status: string }>('/healthz');

    expect(envelope.data).toEqual({ status: 'ok' });
    expect(envelope.message).toBe('ok');
    expect(envelope.requestId).toBe('req-success');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/healthz',
      expect.objectContaining({ headers: expect.any(Headers) }),
    );

    await expect(apiRequest<{ status: string }>('/healthz')).resolves.toEqual({
      status: 'ok',
    });
  });

  it('409 时保留 code、status、data.current 与 requestId', async () => {
    const current = {
      id: 'project-1',
      name: '最新项目名',
      revision: 3,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(409, {
          data: {
            code: ErrorCode.REVISION_CONFLICT,
            details: {},
            current,
          },
          message: '项目已被其他操作更新，请基于最新版本修改',
          requestId: 'req-conflict',
        }),
      ),
    );

    let caught: unknown;
    try {
      await apiRequest('/projects/project-1', { method: 'PATCH' });
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(ApiError);
    if (!(caught instanceof ApiError)) {
      throw new Error('预期抛出 ApiError');
    }
    expect(caught.status).toBe(409);
    expect(caught.code).toBe(ErrorCode.REVISION_CONFLICT);
    expect(caught.requestId).toBe('req-conflict');
    expect(caught.data?.current).toEqual(current);
    expect(caught.current).toEqual(current);
    expect(caught.message).toContain('项目已被其他操作更新');
  });

  it('上传 FormData 时不强制设置 JSON Content-Type', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, {
        data: { id: 'asset-1' },
        message: 'ok',
        requestId: 'req-upload',
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const body = new FormData();
    body.set('projectId', 'project-1');

    await apiRequest('/assets/upload', { method: 'POST', body });

    const headers = fetchMock.mock.calls[0]?.[1]?.headers as Headers;
    expect(headers.has('Content-Type')).toBe(false);
    expect(toApiAssetUrl('/asset-versions/v1/content')).toBe(
      '/api/asset-versions/v1/content',
    );
  });
});
