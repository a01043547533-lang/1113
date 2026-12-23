// 검색엔진·AI 에이전트에 알리기(robots.txt 의 로봇 이름, IndexNow) 시험
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { build } from "./build-guides.mjs";
import { findIndexNowKey, pingIndexNow } from "./indexnow.mjs";

const SITE = "https://jobmatch50.biz";

async function built() {
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "jm-inow-"));
  fs.writeFileSync(path.join(out, "index.html"), "<!doctype html><html><head></head><body></body></html>");
  const done = await build({ outDir: out, site: SITE, guides: [{ meta: { slug: "one-guide", title: "글", description: "설명", published: "2026-12-01", updated: "2026-12-01", order: 1 }, body: "본문" }] });
  return { out, done };
}

test("robots.txt 가 검색·AI 로봇을 이름으로 허용하면서 관리자·API 는 계속 막는다", async () => {
  const { out } = await built();
  const robots = fs.readFileSync(path.join(out, "robots.txt"), "utf8");
  const groups = robots.split(/\n\s*\n/).filter((g) => g.includes("User-agent:"));
  for (const bot of ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User", "PerplexityBot",
    "Google-Extended", "Applebot-Extended", "bingbot", "Yeti", "Daumoa"]) {
    const group = groups.find((g) => g.split("\n").some((line) => line.trim() === `User-agent: ${bot}`));
    assert.ok(group, `${bot} 가 없습니다`);
    // 이름으로 적힌 로봇은 '*' 묶음을 읽지 않으므로, 막는 줄을 그 묶음에도 적어야 한다
    assert.ok(group.includes("Disallow: /admin/") && group.includes("Disallow: /api/admin/") && group.includes("Disallow: /api/cron/")
      && group.includes("Disallow: /api/hit") && group.includes("Allow: /"), bot);
    // 첫 화면이 자료를 받아야 하므로 /api/ 전체는 막지 않는다
    assert.ok(!group.split("\n").some((line) => line.trim() === "Disallow: /api/"), bot);
  }
  assert.ok(groups.some((g) => g.includes("User-agent: *") && g.includes("Disallow: /admin/")));
  assert.ok(robots.includes(`Sitemap: ${SITE}/sitemap.xml`));
});

test("build 가 사이트의 모든 공개 주소를 돌려준다", async () => {
  const { done } = await built();
  assert.deepEqual(done.urls, [`${SITE}/`, `${SITE}/guide/`, `${SITE}/guide/one-guide/`, `${SITE}/privacy/`, `${SITE}/about/`, `${SITE}/contact/`]);
});

test("열쇠 파일(32자리.txt, 내용이 이름과 같음)을 찾는다", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "jm-key-"));
  assert.equal(findIndexNowKey(dir), null);
  fs.writeFileSync(path.join(dir, "robots.txt"), "x");
  fs.writeFileSync(path.join(dir, "0123456789abcdef0123456789abcdef.txt"), "wrong-content");
  assert.equal(findIndexNowKey(dir), null);
  fs.writeFileSync(path.join(dir, "ed44052682f2f692249c228cc8f9d0cf.txt"), "ed44052682f2f692249c228cc8f9d0cf");
  assert.equal(findIndexNowKey(dir), "ed44052682f2f692249c228cc8f9d0cf");
});

test("IndexNow 에 주소 목록을 정해진 꼴로 보낸다", async () => {
  const calls = [];
  const fetch = async (url, init) => { calls.push({ url, init }); return { ok: true, status: 200 }; };
  const result = await pingIndexNow({ site: SITE, key: "abc123", urls: [`${SITE}/`, `${SITE}/guide/`], fetch });
  assert.equal(result, "sent");
  assert.equal(calls[0].url, "https://api.indexnow.org/indexnow");
  assert.equal(calls[0].init.method, "POST");
  assert.deepEqual(JSON.parse(calls[0].init.body), { host: "jobmatch50.biz", key: "abc123", keyLocation: `${SITE}/abc123.txt`, urlList: [`${SITE}/`, `${SITE}/guide/`] });
});

test("IndexNow 가 실패하거나 열쇠가 없어도 빌드를 멈추지 않는다", async () => {
  assert.equal(await pingIndexNow({ site: SITE, key: null, urls: [`${SITE}/`], fetch: async () => { throw new Error("should not be called"); } }), "no_key");
  assert.equal(await pingIndexNow({ site: SITE, key: "abc", urls: [`${SITE}/`], fetch: async () => { throw new Error("network down"); } }), "failed");
  assert.equal(await pingIndexNow({ site: SITE, key: "abc", urls: [`${SITE}/`], fetch: async () => ({ ok: false, status: 403 }) }), "failed");
});
