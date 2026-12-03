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

test("모든 공개 페이지가 방문 기록 스크립트(/hit.js)를 싣는다", async () => {
  const out = await built();
  for (const p of ["guide/index.html", "guide/sample-guide/index.html", "privacy/index.html", "about/index.html", "contact/index.html"]) {
    assert.ok(read(out, p).includes('<script src="/hit.js" defer></script>'), p);
  }
});

test("첫 화면은 방문 기록 스크립트를 싣고 관리자 화면은 싣지 않는다", () => {
  const front = path.resolve(import.meta.dirname, "..");
  assert.ok(fs.readFileSync(path.join(front, "index.html"), "utf8").includes('<script src="/hit.js" defer></script>'));
  const adminHtml = path.join(front, "admin", "index.html");
  if (fs.existsSync(adminHtml)) assert.ok(!fs.readFileSync(adminHtml, "utf8").includes("hit.js"));
});

test("방문 기록 스크립트는 쿠키·저장소를 쓰지 않는다", () => {
  const js = fs.readFileSync(path.resolve(import.meta.dirname, "..", "public", "hit.js"), "utf8");
  const code = js.split("\n").filter((line) => !line.trim().startsWith("//")).join("\n");
  for (const word of ["document.cookie", "localStorage", "sessionStorage", "indexedDB"]) assert.ok(!code.includes(word), word);
  assert.ok(code.includes("/api/hit") && code.includes("/api/hit/leave"));
});

test("개인정보처리방침이 방문 통계 방식을 알린다", async () => {
  const html = read(await built(), "privacy/index.html");
  for (const word of ["방문 통계", "180일", "쿠키를 쓰지 않"]) assert.ok(html.includes(word), word);
});

test("글 본문의 HTML·스크립트·위험한 주소는 공개 페이지와 RSS 에서 실행되지 않는다", async () => {
  const body = [
    "앞 문단 <img src=x onerror=\"alert(1)\"> 뒤",
    "<script>alert(2)</script>",
    "<div onclick=\"alert(3)\">블록</div>",
    "[눌러 보세요](javascript:alert(4)) 와 [바깥](//evil.example/x)",
    "![그림](javascript:alert(5))",
    "[정상 링크](https://www.work24.go.kr/) · [안쪽 링크](/#search) · ![정상 사진](https://store.example/a.png)",
    "| 가 | 나 |\n|---|---|\n| 1 | 2 |",
  ].join("\n\n");
  const out = await built([guide({ body })]);
  for (const file of ["guide/sample-guide/index.html", "rss.xml"]) {
    const html = read(out, file);
    const article = file.endsWith(".xml") ? html : html.slice(html.indexOf('<div class="g-body">'), html.indexOf("</article>"));
    for (const bad of ["<img src=x", "<script>alert", "<div onclick", "javascript:", 'href="//evil']) assert.ok(!article.includes(bad), `${file}: ${bad}`);
    assert.ok(article.includes("&lt;script&gt;"), `${file}: 스크립트는 글자로 보여야 한다`);
    assert.ok(article.includes('href="https://www.work24.go.kr/"'), file);
    assert.ok(article.includes('src="https://store.example/a.png"'), file);
    assert.ok(article.includes("<table>"), file);
  }
  assert.ok(read(out, "guide/sample-guide/index.html").includes('<a target="_blank" rel="noopener" href="https://www.work24.go.kr/"'));
});

test("관리자 미리보기와 공개 페이지가 같은 변환 함수를 쓴다", () => {
  const front = path.resolve(import.meta.dirname, "..");
  assert.ok(fs.readFileSync(path.join(front, "src", "admin", "Admin.jsx"), "utf8").includes('from "../shared/markdown.js"'));
  assert.ok(fs.readFileSync(path.join(front, "scripts", "build-guides.mjs"), "utf8").includes('from "../src/shared/markdown.js"'));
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

test("방문자가 누를 수 있는 링크에 기계용 파일(rss·sitemap·llms·md)이나 관리자·API 주소가 없다", async () => {
  const out = await built();
  for (const p of ["guide/index.html", "guide/sample-guide/index.html", "privacy/index.html", "about/index.html", "contact/index.html", "404.html"]) {
    const links = [...read(out, p).matchAll(/<a\s[^>]*href="([^"]*)"/g)].map((m) => m[1]);
    assert.ok(links.length > 0, p);
    for (const href of links) assert.doesNotMatch(href, /\.(xml|txt|md|json)(\?|#|$)|\/admin|\/api\//, `${p} → ${href}`);
  }
});

test("없는 주소용 안내 화면(404.html)이 있고, 검색에 잡히지 않으며 처음 화면으로 가는 길이 있다", async () => {
  const html = read(await built(), "404.html");
  assert.ok(html.includes('<meta name="robots" content="noindex" />'));
  assert.ok(!html.includes('rel="canonical"'));
  assert.ok(html.includes("찾을 수 없습니다"));
  assert.ok(html.includes('href="/"') && html.includes('href="/guide/"'));
});

test("모든 페이지에 공유용 그림(og:image)과 주소(og:url)가 전체 주소로 들어간다", async () => {
  const out = await built();
  for (const [p, url] of [["guide/index.html", "/guide/"], ["guide/sample-guide/index.html", "/guide/sample-guide/"], ["about/index.html", "/about/"]]) {
    const html = read(out, p);
    assert.ok(html.includes(`<meta property="og:image" content="${SITE}/og.png" />`), p);
    assert.ok(html.includes(`<meta property="og:url" content="${SITE}${url}" />`), p);
    assert.ok(html.includes('<meta name="twitter:card" content="summary_large_image" />'), p);
  }
});

test("첫 화면에 가이드 목록(제목·설명·주소)을 심어 두고, 자바스크립트 없는 요약에도 글 링크를 넣는다", async () => {
  const out = makeOut();
  fs.writeFileSync(path.join(out, "index.html"), '<!doctype html><html><head></head><body><div id="root"></div><noscript><ul>\n<li><a href="/guide/">가이드</a></li></ul></noscript></body></html>');
  await build({ outDir: out, site: SITE, guides: [guide(), guide({ meta: { slug: "second", title: "둘째 </script> 글", order: 2 } })] });
  const html = read(out, "index.html");
  const m = html.match(/<script id="guides-data" type="application\/json">(.*?)<\/script>/s);
  assert.ok(m, "guides-data 없음");
  const list = JSON.parse(m[1]);
  assert.deepEqual(list.map((g) => g.slug), ["sample-guide", "second"]);
  assert.equal(list[1].title, "둘째 </script> 글");
  assert.equal(list[0].description, "시험용 설명입니다.");
  assert.ok(html.includes('<li><a href="/guide/sample-guide/">시험 글</a></li>'));
});

test("가이드 글 끝에 공유 단추가 있다", async () => {
  const html = read(await built(), "guide/sample-guide/index.html");
  assert.ok(html.includes('class="g-share"'));
});
