import { ErrorCode } from '@contracts/types';

import type { ApiEnvelope, ErrorBody } from '@/shared/contracts';

const API_BASE_URL = '/api';
const ERROR_CODES: readonly string[] = Object.values(ErrorCode);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function toErrorCode(value: unknown): ErrorCode | null {
  if (typeof value !== 'string' || !ERROR_CODES.includes(value)) {
    return null;
  }
  return value as ErrorCode;
}

/**
 * 错误体在契约基础上允许 code 为空：网关或网络异常可能没有业务错误码。
 * current 原样保留，409 冲突时调用方可直接使用最新资源。
 */
export type ApiErrorData = Omit<ErrorBody, 'code' | 'current'> & {
  code: ErrorCode | null;
  current?: Record<string, unknown> | null;
};

interface ApiErrorOptions {
  status: number;
  code: ErrorCode | null;
  data: ApiErrorData | null;
  message: string;
  requestId: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: ErrorCode | null;
  readonly data: ApiErrorData | null;
  readonly requestId: string | null;

  constructor(options: ApiErrorOptions) {
    super(options.message);
    this.name = 'ApiError';
    this.status = options.status;
    this.code = options.code;
    this.data = options.data;
    this.requestId = options.requestId;
  }

  /** 冲突等场景的最新资源；不存在时返回 null。 */
  get current(): Record<string, unknown> | null {
    return this.data?.current ?? null;
  }
}

function normalizeErrorData(
  rawData: unknown,
  headerErrorCode: string | null,
): ApiErrorData | null {
  if (!isRecord(rawData)) {
    return null;
  }

  const current = isRecord(rawData.current)
    ? rawData.current
    : rawData.current === null
      ? null
      : undefined;

  return {
    code: toErrorCode(rawData.code) ?? toErrorCode(headerErrorCode),
    details: isRecord(rawData.details) ? rawData.details : {},
    ...(current !== undefined ? { current } : {}),
  };
}

function fallbackErrorMessage(status: number): string {
  if (status >= 500) {
    return `服务暂时不可用（HTTP ${status}），请确认后端服务已启动后重试。`;
  }
  if (status === 404) {
    return '请求的资源不存在或已删除，请返回列表刷新后重试。';
  }
  if (status === 422) {
    return '提交内容未通过校验，请检查填写内容后重试。';
  }
  return `请求未完成（HTTP ${status}），请检查后重试。`;
}

/** 请求并校验统一响应外壳，返回包含 message 与 requestId 的完整响应。 */
export async function apiRequestEnvelope<T>(
  path: string,
  init: RequestInit = {},
): Promise<ApiEnvelope<T>> {
  const headers = new Headers(init.headers);
  if (!headers.has('Accept')) {
    headers.set('Accept', 'application/json');
  }
  // FormData 由浏览器自动补 multipart boundary，不能强行写成 JSON。
  if (
    init.body !== undefined &&
    !(init.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json');
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch (error) {
    // 查询取消属于正常控制流，保持 AbortError 原类型交给 React Query 处理。
    if (error instanceof Error && error.name === 'AbortError') {
      throw error;
    }
    throw new ApiError({
      status: 0,
      code: null,
      data: null,
      message: '无法连接 API 服务，请确认后端已启动后重试。',
      requestId: null,
    });
  }

  const requestIdHeader = response.headers.get('X-Request-ID');
  const responseText = await response.text();
  let payload: unknown = null;
  if (responseText) {
    try {
      payload = JSON.parse(responseText) as unknown;
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const envelope = isRecord(payload) ? payload : null;
    const rawData = envelope?.data;
    const data = normalizeErrorData(
      rawData,
      response.headers.get('X-Error-Code'),
    );
    const message =
      envelope && typeof envelope.message === 'string' && envelope.message
        ? envelope.message
        : fallbackErrorMessage(response.status);
    const requestId =
      envelope && typeof envelope.requestId === 'string'
        ? envelope.requestId
        : requestIdHeader;

    throw new ApiError({
      status: response.status,
      code: data?.code ?? null,
      data,
      message,
      requestId,
    });
  }

  if (
    !isRecord(payload) ||
    !('data' in payload) ||
    typeof payload.message !== 'string' ||
    typeof payload.requestId !== 'string'
  ) {
    throw new ApiError({
      status: response.status,
      code: null,
      data: null,
      message: '接口响应格式不符合约定，请确认前后端版本一致后重试。',
      requestId: requestIdHeader,
    });
  }

  return {
    data: payload.data as T | null,
    message: payload.message,
    requestId: payload.requestId,
  };
}

/** 请求成功时返回 data；当前业务接口成功响应均要求 data 非空。 */
export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const envelope = await apiRequestEnvelope<T>(path, init);
  if (envelope.data === null) {
    throw new ApiError({
      status: 200,
      code: null,
      data: null,
      message: '接口未返回预期数据，请刷新后重试。',
      requestId: envelope.requestId,
    });
  }
  return envelope.data;
}

/** 为一次生成动作创建稳定且足够唯一的幂等键；调用方应在同一次重试中复用。 */
export function createIdempotencyKey(prefix: string): string {
  const random =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${random}`;
}

/** 后端返回的是不带 /api 前缀的资源地址，浏览器侧统一通过 Vite/网关的 /api 转发。 */
export function toApiAssetUrl(path: string | null | undefined): string | null {
  if (!path) {
    return null;
  }
  return path.startsWith('/api/') ? path : `/api${path}`;
}
