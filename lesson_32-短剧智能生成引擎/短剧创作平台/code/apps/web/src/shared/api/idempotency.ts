import { useRef } from 'react';

import { createIdempotencyKey } from './client';

interface StoredKey {
  signature: string;
  key: string;
}

/**
 * 同一次逻辑提交在请求体未变时复用幂等键；仅成功后或明确业务拒绝时清除。
 * 网络中断或 5xx 可能代表服务端已接收请求，因此保留键供用户重试。
 */
export function useStableIdempotencyKey(prefix: string) {
  const storeRef = useRef<Map<string, StoredKey>>(new Map());

  function getKey(scope: string, signature: string): string {
    const existing = storeRef.current.get(scope);
    if (existing?.signature === signature) {
      return existing.key;
    }
    const key = createIdempotencyKey(`${prefix}-${scope}`);
    storeRef.current.set(scope, { signature, key });
    return key;
  }

  function clear(scope?: string): void {
    if (scope) {
      storeRef.current.delete(scope);
    } else {
      storeRef.current.clear();
    }
  }

  return { getKey, clear };
}

export function shouldDiscardIdempotencyKey(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    'status' in error &&
    typeof error.status === 'number' &&
    error.status >= 400 &&
    error.status < 500
  );
}
