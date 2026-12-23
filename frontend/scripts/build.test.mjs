// 빌드 스크립트 시험: 임시 폴더에 만들어 보고 결과 파일을 읽는다.  실행: npm test
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { ADS_WAIT_SCRIPT, build, loadGuidesFromFiles } from "./build-guides.mjs";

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

test("sitemap 에 필수 페이지가 들어가고 robots 가 관리자·예약 작업·방문 기록만 막는다", async () => {
  const out = await built();
  const sitemap = read(out, "sitemap.xml");
  for (const name of ["privacy", "about", "contact"]) assert.ok(sitemap.includes(`<loc>${SITE}/${name}/</loc>`), name);
  const robots = read(out, "robots.txt");
  assert.ok(robots.includes("Disallow: /admin/"));
  for (const rule of ["Disallow: /api/admin/", "Disallow: /api/cron/", "Disallow: /api/hit"]) assert.ok(robots.includes(rule), rule);
  // 첫 화면이 자료(/api/meta·status·highlights)를 받아야 구글이 숫자가 채워진 화면을 본다: /api/ 전체는 막지 않는다
  assert.ok(!robots.split("\n").some((line) => line.trim() === "Disallow: /api/"));
  // 대신 API 응답은 검색 결과에 뜨지 않게 색인 금지 헤더를 붙인다(vercel.json)
  const vercel = JSON.parse(fs.readFileSync(new URL("../../vercel.json", import.meta.url), "utf8"));
  const apiHeaders = vercel.headers.find((h) => h.source === "/api/(.*)");
  assert.ok(apiHeaders?.headers.some((h) => h.key === "X-Robots-Tag" && h.value.includes("noindex")));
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

// 게시판: 20편을 만들어 한 쪽에 15개씩 나뉘는지 본다
const many = (n) => Array.from({ length: n }, (_, i) => guide({
  meta: { slug: `post-${String(i + 1).padStart(2, "0")}`, title: `글 ${i + 1}`, published: `2026-11-${String(i + 1).padStart(2, "0")}`, updated: `2026-11-${String(i + 1).padStart(2, "0")}`, order: 99 },
}));
const rows = (html) => (html.match(/<tr class="g-row/g) || []).length;

test("가이드 목록은 게시판 모양이고 한 쪽에 15개씩, 새 글이 위에 온다", async () => {
  const out = makeOut();
  await build({ outDir: out, site: SITE, guides: many(20), today: "2026-12-03" });
  const p1 = read(out, "guide/index.html");
  const p2 = read(out, "guide/page/2/index.html");
  assert.equal(rows(p1), 15);
  assert.equal(rows(p2), 5);
  assert.ok(p1.indexOf("/guide/post-20/") < p1.indexOf("/guide/post-19/"), "최신 글이 맨 위");
  assert.ok(p1.includes("<th") && p1.includes("번호") && p1.includes("제목") && p1.includes("작성일"));
  assert.match(p1, /<td class="g-num">20<\/td>/);
  assert.match(p2, /<td class="g-num">1<\/td>/);
  assert.ok(p1.includes('href="/guide/page/2/"'), "1쪽에 2쪽 링크");
  assert.ok(p2.includes('href="/guide/"'), "2쪽에 1쪽 링크");
  assert.match(p1, /aria-current="page"[^>]*>1</);
  assert.match(p2, new RegExp(`<link rel="canonical" href="${SITE}/guide/page/2/"`));
  assert.ok(!fs.existsSync(path.join(out, "guide/page/3")), "없는 쪽은 만들지 않는다");
});

test("글이 15개 이하면 쪽 번호 줄과 2쪽을 만들지 않는다", async () => {
  const out = makeOut();
  await build({ outDir: out, site: SITE, guides: many(15), today: "2026-12-03" });
  assert.equal(rows(read(out, "guide/index.html")), 15);
  assert.ok(!read(out, "guide/index.html").includes("g-pager"));
  assert.ok(!fs.existsSync(path.join(out, "guide/page")));
});

test("오늘과 어제 올린 글에 새 글 표시가 붙고, 그제 글과 예전 글에는 붙지 않는다", async () => {
  const out = makeOut();
  const fresh = guide({ meta: { slug: "fresh-post", title: "어제 쓴 글", published: "2026-12-02", updated: "2026-12-02" } });
  const yesterday = guide({ meta: { slug: "yesterday-post", title: "그제 글", published: "2026-12-01", updated: "2026-12-01" } });
  const old = guide({ meta: { slug: "old-post", title: "예전 글", published: "2026-11-01", updated: "2026-11-30" } });
  await build({ outDir: out, site: SITE, guides: [old, yesterday, fresh], today: "2026-12-03" });
  const html = read(out, "guide/index.html");
  const rowOf = (slug) => html.split('<tr class="g-row').find((r) => r.includes(`/guide/${slug}/`));
  assert.match(rowOf("fresh-post"), /class="g-new"[^>]*data-date="2026-12-02"[^>]*aria-label="새 글"[^>]*>N</);
  assert.ok(!rowOf("yesterday-post").includes("g-new"), "그제 글은 새 글 아님");
  assert.ok(!rowOf("old-post").includes("g-new"), "고친 날짜가 최근이어도 처음 올린 지 오래면 새 글 아님");
  assert.ok(html.includes('src="/guide/board.js"'), "날짜가 지나면 표시를 지우는 스크립트");
});

test("첫 화면 가이드 자료는 최신 글이 먼저이고 처음 올린 날짜가 있다", async () => {
  const out = makeOut();
  await build({ outDir: out, site: SITE, guides: many(3), today: "2026-12-03" });
  const data = JSON.parse(read(out, "index.html").match(/<script id="guides-data" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  assert.deepEqual(data.map((g) => g.slug), ["post-03", "post-02", "post-01"]);
  assert.equal(data[0].published, "2026-11-03");
});

test("메뉴와 글 위 길잡이 이름이 '재취업 가이드'다", async () => {
  const out = await built();
  for (const p of ["guide/index.html", "guide/sample-guide/index.html"]) {
    assert.ok(read(out, p).includes('<a href="/guide/">재취업 가이드</a>'), p);
  }
});

// ── 제목 구조(h1 하나, h2 → h3 순서) ───────────────────────────────────────────
const headings = (html) => [...html.matchAll(/<h([1-6])[^>]*>([\s\S]*?)<\/h\1>/g)].map((m) => [Number(m[1]), m[2].replace(/<[^>]+>/g, "").trim()]);

test("만들어진 모든 페이지에 h1 이 하나뿐이고 제목 단계를 건너뛰지 않는다", async () => {
  const out = makeOut();
  const body = "# 본문에 잘못 쓴 큰 제목\n\n글입니다.\n\n## 둘째\n\n### 셋째\n\n글입니다.";
  await build({ outDir: out, site: SITE, guides: [guide({ body }), ...many(20)], today: "2026-12-03" });
  const pages = ["guide/index.html", "guide/page/2/index.html", "guide/sample-guide/index.html", "privacy/index.html", "about/index.html", "contact/index.html", "404.html"];
  for (const p of pages) {
    const hs = headings(read(out, p));
    assert.equal(hs.filter(([l]) => l === 1).length, 1, `${p}: h1 은 하나`);
    assert.equal(hs[0][0], 1, `${p}: 첫 제목이 h1`);
    let prev = 1;
    for (const [l, t] of hs.slice(1)) { assert.ok(l <= prev + 1, `${p}: h${prev} 다음에 h${l} (${t})`); prev = l; }
  }
});

test("게시판 2쪽부터는 h1 에 쪽 번호가 붙어 쪽마다 제목이 다르다", async () => {
  const out = makeOut();
  await build({ outDir: out, site: SITE, guides: many(20), today: "2026-12-03" });
  assert.equal(headings(read(out, "guide/index.html"))[0][1], "재취업 가이드");
  assert.equal(headings(read(out, "guide/page/2/index.html"))[0][1], "재취업 가이드 2쪽");
});

test("광고 요청은 방문자가 화면을 처음 건드린 뒤에 시작하고, 애드센스 코드는 그대로 남는다", async () => {
  const out = await built();
  const home = fs.readFileSync(path.resolve(import.meta.dirname, "..", "index.html"), "utf8");
  const AD = 'src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-3024973723497527"';
  const pages = [["index.html(첫 화면)", home]];
  for (const p of ["guide/index.html", "guide/sample-guide/index.html", "privacy/index.html", "about/index.html", "contact/index.html"]) pages.push([p, read(out, p)]);
  for (const [name, html] of pages) {
    const wait = html.indexOf(`<script>${ADS_WAIT_SCRIPT}</script>`), ad = html.indexOf(AD);
    assert.ok(ad > 0, `${name}: 애드센스 코드가 있어야 한다`);
    assert.ok(wait > 0 && wait < ad, `${name}: 광고 요청을 멈춰 두는 코드가 애드센스 코드보다 앞에 있어야 한다`);
    assert.ok(html.includes('<meta name="google-adsense-account" content="ca-pub-3024973723497527" />'), `${name}: 사이트 확인 태그`);
  }
  // 구글 공식 설정: 1이면 광고 요청을 멈추고 0이면 다시 보낸다. 0으로 돌리는 코드가 없으면 광고가 영영 나오지 않는다.
  assert.match(ADS_WAIT_SCRIPT, /pauseAdRequests/);
  assert.match(ADS_WAIT_SCRIPT, /\[k\]=1/);
  assert.match(ADS_WAIT_SCRIPT, /\[k\]=0/);
  for (const ev of ["scroll", "touchstart", "pointerdown", "keydown"]) assert.ok(ADS_WAIT_SCRIPT.includes(`"${ev}"`), ev);
  assert.ok(!read(out, "404.html").includes("adsbygoogle"), "오류 화면에는 광고 코드가 없어야 한다");
});
