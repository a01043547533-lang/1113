// 빌드 스크립트 시험: 임시 폴더에 만들어 보고 결과 파일을 읽는다.  실행: npm test
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { build, loadGuidesFromFiles } from "./build-guides.mjs";

const SITE = "https://jobmatch50.biz";

function makeOut() {
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "jm-build-"));
  fs.writeFileSync(path.join(out, "index.html"), "<!doctype html><html><head></head><body></body></html>");
  return out;
}
const read = (out, p) => fs.readFileSync(path.join(out, p), "utf8");
const guide = (over = {}) => ({
  meta: { slug: "sample-guide", title: "시험 글", description: "시험용 설명입니다.", published: "2026-12-01", updated: "2026-12-01", order: 1, ...over.meta },
  body: over.body ?? "첫 문단입니다.\n\n**“따옴표”**입니다. 그리고 **50대가 12.9%**였습니다.",
});

async function built(guides = [guide()]) {
  const out = makeOut();
  await build({ outDir: out, site: SITE, guides });
  return out;
}

test("필수 페이지 세 개가 정해진 주소(canonical)로 만들어진다", async () => {
  const out = await built();
  for (const name of ["privacy", "about", "contact"]) {
    assert.match(read(out, `${name}/index.html`), new RegExp(`<link rel="canonical" href="${SITE}/${name}/"`));
  }
});

test("개인정보처리방침에 광고 쿠키 안내와 끄는 방법, 문의처가 있다", async () => {
  const html = read(await built(), "privacy/index.html");
  for (const word of ["쿠키", "adssettings.google.com", "aboutads.info", "cdhlove2@naver.com"]) assert.ok(html.includes(word), word);
});

test("sitemap 에 필수 페이지가 들어가고 robots 가 관리자·API 를 막는다", async () => {
  const out = await built();
  const sitemap = read(out, "sitemap.xml");
  for (const name of ["privacy", "about", "contact"]) assert.ok(sitemap.includes(`<loc>${SITE}/${name}/</loc>`), name);
  const robots = read(out, "robots.txt");
  assert.ok(robots.includes("Disallow: /admin/"));
  assert.ok(robots.includes("Disallow: /api/"));
});

test("만들어진 모든 페이지 바닥글에 필수 페이지 링크가 있다", async () => {
  const out = await built();
  for (const p of ["guide/index.html", "guide/sample-guide/index.html", "privacy/index.html", "about/index.html", "contact/index.html"]) {
    const html = read(out, p);
    for (const name of ["privacy", "about", "contact"]) assert.ok(html.includes(`href="/${name}/"`), `${p} → /${name}/`);
  }
});

test("따옴표·퍼센트로 끝나는 굵은 글씨도 별표가 남지 않는다", async () => {
  const html = read(await built(), "guide/sample-guide/index.html");
  assert.ok(html.includes("<strong>“따옴표”</strong>입니다"));
  assert.ok(html.includes("<strong>50대가 12.9%</strong>였습니다"));
  assert.ok(!html.includes("**"));
});

test("글이 없으면 안내 글 목록을 만들지 않지만 필수 페이지는 만든다", async () => {
  const out = await built([]);
  assert.ok(!fs.existsSync(path.join(out, "guide", "index.html")));
  assert.ok(fs.existsSync(path.join(out, "privacy", "index.html")));
  assert.ok(!fs.existsSync(path.join(out, "rss.xml")));
});

test("글 파일을 읽으면 주소·제목·순서가 채워진다", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "jm-src-"));
  fs.writeFileSync(path.join(dir, "my-post.md"), "---\ntitle: 제목\ndescription: 설명\npublished: 2026-12-02\norder: 2\n---\n\n본문");
  const [g] = loadGuidesFromFiles(dir);
  assert.equal(g.meta.slug, "my-post");
  assert.equal(g.meta.updated, "2026-12-02");
  assert.equal(g.meta.order, 2);
  assert.equal(g.body.trim(), "본문");
});

test("AI 에이전트용 llms.txt 에 사이트 설명과 글·필수 페이지의 전체 주소가 있다", async () => {
  const out = await built();
  const txt = read(out, "llms.txt");
  assert.match(txt, /^# 50\+ 재취업 길잡이\n/);
  assert.ok(txt.includes(`[시험 글](${SITE}/guide/sample-guide/index.md): 시험용 설명입니다.`));
  for (const name of ["privacy", "about", "contact"]) assert.ok(txt.includes(`${SITE}/${name}/`), name);
});

test("글마다 에이전트가 읽기 쉬운 마크다운 사본이 있다", async () => {
  const mdText = read(await built(), "guide/sample-guide/index.md");
  assert.match(mdText, /^# 시험 글\n/);
  assert.ok(mdText.includes("첫 문단입니다."));
  assert.ok(mdText.includes(`${SITE}/guide/sample-guide/`));
});
