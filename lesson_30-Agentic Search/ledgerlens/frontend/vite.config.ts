import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 开发期把 API 请求代理到 FastAPI，生产期由 FastAPI 直接托管 dist/。
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/ask": "http://127.0.0.1:8000",
      "/documents": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
