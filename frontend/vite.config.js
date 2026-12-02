import { resolve } from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 백엔드 주소. 8000번이 이미 쓰이고 있으면 API_URL=http://localhost:8010 npm run dev
const API_URL = process.env.API_URL || "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    // xfwd: 원래 주소(localhost:5173)를 x-forwarded-host 로 넘겨, 관리자 API 의 '같은 사이트에서 온 요청인지' 검사를 통과시킨다
    proxy: { "/api": { target: API_URL, xfwd: true } },
  },
  build: {
    rollupOptions: {
      // 화면이 둘이다: 사이트 본체(/)와 관리자(/admin/). 서로의 코드를 싣지 않는다.
      input: {
        main: resolve(import.meta.dirname, "index.html"),
        admin: resolve(import.meta.dirname, "admin/index.html"),
      },
    },
  },
});
