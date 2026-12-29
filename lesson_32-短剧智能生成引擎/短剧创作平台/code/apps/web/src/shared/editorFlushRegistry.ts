type Flusher = () => Promise<boolean>;

const flushers = new Map<string, Flusher>();

export function registerEditorFlusher(
  key: string,
  flusher: Flusher,
): () => void {
  flushers.set(key, flusher);
  return () => {
    if (flushers.get(key) === flusher) {
      flushers.delete(key);
    }
  };
}

export async function flushRegisteredEditors(keys: string[]): Promise<boolean> {
  const results = await Promise.all(
    keys.map(async (key) => {
      const flusher = flushers.get(key);
      if (!flusher) {
        return true;
      }
      try {
        return await flusher();
      } catch {
        return false;
      }
    }),
  );
  return results.every(Boolean);
}
