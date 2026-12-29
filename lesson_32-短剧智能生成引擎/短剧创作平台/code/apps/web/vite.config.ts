import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { loadEnv, searchForWorkspaceRoot } from 'vite';
import { configDefaults, defineConfig } from 'vitest/config';

const srcRoot = fileURLToPath(new URL('./src', import.meta.url));
const contractsRoot = fileURLToPath(
  new URL('../../packages/contracts/src', import.meta.url),
);
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const apiTarget =
    process.env.VITE_API_TARGET ||
    env.VITE_API_TARGET ||
    'http://127.0.0.1:8000';

  return {
    plugins: [react()],
    resolve: {
      alias: [
        { find: '@contracts', replacement: contractsRoot },
        { find: '@', replacement: srcRoot },
      ],
    },
    server: {
      port: 5173,
      fs: {
        // 契约类型位于 apps/web 之外，开发服务器需要读取仓库内的 packages 目录。
        allow: [searchForWorkspaceRoot(process.cwd()), repoRoot],
      },
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
          // 后端路由不带 /api 前缀，浏览器统一使用 /api 避免跨域与环境差异。
          rewrite: (path) => path.replace(/^\/api/, ''),
        },
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      clearMocks: true,
      restoreMocks: true,
      // e2e 由 Playwright 运行，不能交给 Vitest 的 jsdom 环境重复收集。
      exclude: [...configDefaults.exclude, 'e2e/**'],
    },
  };
});
