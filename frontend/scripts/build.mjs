// vite build 다음에 도는 입구:  node scripts/build.mjs
// 안내 글을 읽어(DB 가 있으면 DB, 없으면 글 파일) dist 에 완성된 HTML·sitemap·rss 등을 만든다.
// 실패하면 0 이 아닌 값으로 끝나 Vercel 빌드가 멈춘다(이전 배포가 그대로 남는다).
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "./build-guides.mjs";
import { loadGuidesForBuild } from "./guide-source.mjs";
import { findIndexNowKey, pingIndexNow } from "./indexnow.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outDir = path.resolve(ROOT, process.env.OUT_DIR || "dist");

try {
  const { guides, from } = await loadGuidesForBuild({ databaseUrl: process.env.DATABASE_URL, filesDir: path.join(ROOT, "content", "guides") });
  const done = await build({ outDir, ...(process.env.SITE_URL ? { site: process.env.SITE_URL } : {}), guides });
  console.log(`안내 글 ${done.guides}편(${from}), 필수 페이지 ${done.pages}개 → ${outDir}`);
  // 운영 배포일 때만 검색엔진에 알린다(IndexNow: 빙·네이버 등). 실패해도 배포는 계속한다.
  if (process.env.VERCEL_ENV === "production") {
    const site = new URL(done.urls[0]).origin;
    console.log(`IndexNow 알림: ${await pingIndexNow({ site, key: findIndexNowKey(outDir), urls: done.urls })} (${done.urls.length}개 주소)`);
  }
} catch (err) {
  console.error(`안내 글 빌드 실패: ${err.message}`);
  process.exit(1);
}
