// 안내 글과 필수 페이지를 완성된 HTML 로 만든다.  (실행 입구는 scripts/build.mjs)
//   안내 글: dist/guide/<글주소>/index.html      필수 페이지(content/pages/*.md): dist/<이름>/index.html
//
// 사이트 본체는 자바스크립트로 그리는 한 장짜리 화면이라 검색엔진·애드센스 심사 로봇이 내용을 잘 읽지 못한다.
// 그래서 글은 자바스크립트 없이 완성된 HTML 페이지로 만든다.
//
// 글 맨 위(--- 사이)에 적는 항목:
//   title, description(검색 결과 설명, 80~160자), published, updated(YYYY-MM-DD),
//   cta_label·cta_url(글 끝 '사이트에서 바로 찾기' 버튼), order(목록 순서, 작은 수가 위)
//
// canonical 주소, sitemap.xml, rss.xml 은 전체 주소(https://도메인/...)가 필요해서 운영 도메인(SITE)으로 만든다.
// 다른 주소로 시험 배포할 때만 SITE_URL 환경 변수로 바꾼다.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { renderMarkdown } from "../src/shared/markdown.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const GUIDES_DIR = path.join(ROOT, "content", "guides");
const PAGES_DIR = path.join(ROOT, "content", "pages");
const DEFAULT_SITE = "https://jobmatch50.biz";
const NAME = "50+ 재취업 길잡이";
const OPERATOR = { team: "재취업 길잡이 운영팀", email: "cdhlove2@naver.com" };
// robots.txt 에 이름으로 적어 허용하는 로봇: 검색엔진과 AI 에이전트(학습용·검색용·사용자 요청용).
// '*' 로도 이미 허용되지만, 이름을 적어 두면 "이 사이트는 AI 가 읽어도 된다"는 뜻이 분명해진다.
const NAMED_BOTS = [
  "Googlebot", "Google-Extended", "bingbot", "Yeti", "Daumoa", "DuckDuckBot", "Applebot", "Applebot-Extended",
  "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User",
  "PerplexityBot", "Perplexity-User", "Amazonbot", "meta-externalagent", "CCBot",
];
// /api/ 전체를 막으면 첫 화면이 자료(/api/meta·status·highlights·hub·cert)를 받지 못해, 구글이 숫자가 비어 있는
// 화면을 본다(서치 콘솔 '크롤링된 페이지'에 "robots.txt에서 Googlebot이 차단됨"으로 나왔다). 그래서 관리자·예약 작업·
// 방문 기록 주소만 막는다. API 응답(JSON)이 검색 결과에 뜨지 않게 하는 일은 vercel.json 의 X-Robots-Tag: noindex 가 맡는다.
const ROBOTS_RULES = "Allow: /\nDisallow: /admin/\nDisallow: /api/admin/\nDisallow: /api/cron/\nDisallow: /api/hit";
// 검색엔진 소유 확인처럼 robots.txt 에 그대로 덧붙일 줄(예: 다음 웹마스터도구 인증 줄). 없어도 된다.
const ROBOTS_EXTRA_FILE = path.join(ROOT, "content", "robots-extra.txt");
// 필수 페이지: 바닥글과 sitemap 에 이 순서로 들어간다
const PAGES = [["privacy", "개인정보처리방침"], ["about", "소개"], ["contact", "문의"]];

// 가이드 게시판: 한 쪽에 들어가는 글 수, '새 글' 표시를 붙이는 기간(처음 올린 날부터 며칠. 1 = 올린 당일만)
const PER_PAGE = 15;
const NEW_DAYS = 2;   // 올린 날과 다음 날

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const ymd = (s) => { const [y, m, d] = s.split("-").map(Number); return `${y}년 ${m}월 ${d}일`; };
const dotDate = (s) => s.replaceAll("-", ".");
// 한국 시간 기준 오늘(YYYY-MM-DD)
const kstToday = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
const daysSince = (from, to) => Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 864e5);
const isNew = (g, today) => { const d = daysSince(g.meta.published, today); return d >= 0 && d < NEW_DAYS; };

// --- 로 둘러싼 맨 위 정보와 본문을 나눈다
function splitFront(file) {
  const raw = fs.readFileSync(file, "utf8").replace(/\r\n/g, "\n");
  const m = raw.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/);
  if (!m) throw new Error(`${file}: 맨 위에 --- 로 둘러싼 정보가 없습니다`);
  const meta = {};
  for (const line of m[1].split("\n")) {
    const i = line.indexOf(":");
    if (i > 0) meta[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return { meta, body: m[2] };
}

function sortGuides(guides) {
  return [...guides].sort((a, b) => a.meta.order - b.meta.order || b.meta.published.localeCompare(a.meta.published));
}

// 게시판 순서: 처음 올린 날이 최근인 글이 위. 같은 날이면 관리자가 정한 순서, 그다음 주소.
function newestFirst(guides) {
  return [...guides].sort((a, b) => b.meta.published.localeCompare(a.meta.published) || a.meta.order - b.meta.order || a.meta.slug.localeCompare(b.meta.slug));
}

const pageUrl = (n) => (n === 1 ? "/guide/" : `/guide/page/${n}/`);

// 쪽 번호 줄: 이전 · 1 2 3 … · 다음 (한 번에 최대 10쪽까지 보인다)
function pager(cur, total) {
  if (total <= 1) return "";
  const start = Math.max(1, Math.min(cur - 4, total - 9));
  const end = Math.min(total, start + 9);
  const nums = [];
  for (let n = start; n <= end; n++) {
    nums.push(n === cur
      ? `<a href="${pageUrl(n)}" aria-current="page">${n}</a>`
      : `<a href="${pageUrl(n)}" aria-label="${n} 쪽">${n}</a>`);
  }
  const prev = cur > 1 ? `<a class="g-pg-step" href="${pageUrl(cur - 1)}">‹ 이전</a>` : "";
  const next = cur < total ? `<a class="g-pg-step" href="${pageUrl(cur + 1)}">다음 ›</a>` : "";
  return `<nav class="g-pager" aria-label="쪽 번호">${prev}${nums.join("")}${next}</nav>`;
}

// 게시판 한 쪽: 번호 · 제목(새 글 표시) · 작성일
function boardHtml(slice, { cur, total, count, startNo, today }) {
  const tr = slice.map((g, i) => `<tr class="g-row"><td class="g-num">${startNo - i}</td><td class="g-title"><a href="/guide/${g.meta.slug}/"><strong>${esc(g.meta.title)}</strong>${isNew(g, today) ? `<span class="g-new" data-date="${g.meta.published}" role="img" aria-label="새 글" title="새 글">N</span>` : ""}<span class="g-desc">${esc(g.meta.description)}</span></a></td><td class="g-date"><time datetime="${g.meta.published}">${dotDate(g.meta.published)}</time></td></tr>`).join("\n");
  return `<section class="g-list g-board-wrap"><h1>재취업 가이드${cur > 1 ? ` ${cur}쪽` : ""}</h1><p class="g-lead">공공 데이터를 직접 모아 분석하고, 공식 누리집에서 확인한 내용만 씁니다. 글마다 출처와 확인한 날짜를 적어 둡니다.</p>
<p class="g-count">전체 <strong>${count}</strong>편${total > 1 ? ` · ${cur}/${total}쪽` : ""}</p>
<table class="g-board"><caption class="g-sr">재취업 가이드 글 목록${total > 1 ? ` ${cur}쪽` : ""}</caption>
<thead><tr><th scope="col" class="g-num">번호</th><th scope="col">제목</th><th scope="col" class="g-date">작성일</th></tr></thead>
<tbody>
${tr}
</tbody></table>
${pager(cur, total)}</section>`;
}

// 글 파일(content/guides/*.md)에서 안내 글을 읽는다
export function loadGuidesFromFiles(dir = GUIDES_DIR) {
  const files = fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => f.endsWith(".md")) : [];
  return sortGuides(files.map((f) => {
    const file = path.join(dir, f);
    const { meta, body } = splitFront(file);
    for (const k of ["title", "description", "published"]) if (!meta[k]) throw new Error(`${file}: ${k} 가 없습니다`);
    meta.updated ||= meta.published;
    meta.order = Number(meta.order || 99);
    meta.slug = path.basename(f, ".md");
    return { meta, body };
  }));
}

// 본문 변환(HTML 은 실행하지 않고 글자로, 위험한 주소는 링크로 만들지 않음)은 관리자 미리보기와 같은 함수를 쓴다
export const md = renderMarkdown;

// 애드센스 사이트 확인·광고 코드(게시자 pub-3024973723497527). 오류(404) 화면에는 넣지 않는다(광고 정책).
const ADSENSE_CLIENT = "ca-pub-3024973723497527";
// 광고 요청을 방문자가 화면을 처음 건드릴 때(스크롤·터치·클릭·키)까지 멈춰 둔다. 애드센스 코드는 그대로 두고, 구글이 안내하는
// 공식 설정(pauseAdRequests: 1이면 멈춤, 0이면 다시 보냄)만 쓴다. 화면을 열자마자 광고 요청이 나가면 다른 회사 쿠키가 먼저
// 심어져 Lighthouse 권장사항(Best Practices) 두 항목이 감점됐다(2026-12-23 확인).
// 첫 화면(frontend/index.html)에도 같은 글자가 그대로 들어 있어야 한다(build.test.mjs 가 확인).
export const ADS_WAIT_SCRIPT = `(function(){var w=window,k="pauseAdRequests",ev=["scroll","wheel","touchstart","pointerdown","keydown"];(w.adsbygoogle=w.adsbygoogle||[])[k]=1;function go(){(w.adsbygoogle=w.adsbygoogle||[])[k]=0;ev.forEach(function(e){w.removeEventListener(e,go,true)})}ev.forEach(function(e){w.addEventListener(e,go,{capture:true,passive:true})})})();`;
const ADSENSE_HEAD = `<meta name="google-adsense-account" content="${ADSENSE_CLIENT}" />
<script>${ADS_WAIT_SCRIPT}</script>
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${ADSENSE_CLIENT}" crossorigin="anonymous"></script>
`;

function page(site, { title, description, urlPath, body, jsonld, type = "article", scripts = [], ads = true }) {
  return `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>${esc(title)}</title>
<meta name="description" content="${esc(description)}" />
<link rel="canonical" href="${site}${urlPath}" />
<meta property="og:type" content="${type}" />
<meta property="og:title" content="${esc(title)}" />
<meta property="og:description" content="${esc(description)}" />
<meta property="og:site_name" content="${NAME}" />
<meta property="og:url" content="${site}${urlPath}" />
<meta property="og:image" content="${site}/og.png" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
<meta name="twitter:card" content="summary_large_image" />
<link rel="icon" href="/favicon.svg?v=4" type="image/svg+xml" />
<link rel="icon" href="/favicon.ico?v=4" sizes="any" />
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=4" />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css" />
<link rel="stylesheet" href="/guide/guide.css" />
<link rel="alternate" type="application/rss+xml" title="${NAME} 가이드" href="${site}/rss.xml" />
${ads ? ADSENSE_HEAD : ""}<script src="/hit.js" defer></script>
<script src="/guide/share.js" defer></script>
${scripts.map((s) => `<script src="${s}" defer></script>\n`).join("")}${jsonld ? `<script type="application/ld+json">${JSON.stringify(jsonld).replace(/</g, "\\u003c")}</script>\n` : ""}</head>
<body>
<header class="g-nav">
  <div class="g-wrap g-nav-in">
    <a class="g-logo" href="/"><span class="g-bars" aria-hidden="true"><i></i><i></i><i></i></span>재취업 길잡이<sup>50+</sup></a>
    <nav aria-label="주요 메뉴"><a href="/guide/">재취업 가이드</a><a class="g-btn" href="/#search">내 조건으로 찾기</a></nav>
  </div>
</header>
<main class="g-wrap">
${body}
</main>
<footer class="g-foot">
  <div class="g-wrap">
    <p><strong>${NAME}</strong> · 50세 이상을 위한 무료 재취업 정보. 회원가입이 없고 이름·연락처 같은 개인정보를 모으지 않습니다.</p>
    <p>운영: ${OPERATOR.team} · 문의 <a href="mailto:${OPERATOR.email}">${OPERATOR.email}</a> · <a href="/guide/">재취업 가이드</a> · <a href="/">처음 화면</a></p>
    <p>${PAGES.map(([slug, label]) => `<a href="/${slug}/">${label}</a>`).join(" · ")}</p>
  </div>
</footer>
</body>
</html>
`;
}

function articleHtml(g, all) {
  const { meta } = g;
  const related = all.filter((x) => x.meta.slug !== meta.slug).slice(0, 4);
  const cta = meta.cta_url
    ? `<aside class="g-cta"><p>이 글의 내용을 내 지역·관심 분야로 바로 확인해 보세요.</p><a class="g-btn lg" href="${esc(meta.cta_url)}">${esc(meta.cta_label || "내 조건으로 찾기")} →</a></aside>`
    : "";
  return `<article class="g-article">
  <p class="g-crumb"><a href="/guide/">재취업 가이드</a></p>
  <h1>${esc(meta.title)}</h1>
  <p class="g-meta">${OPERATOR.team} · ${meta.updated !== meta.published ? `${ymd(meta.updated)} 고침 (처음 ${ymd(meta.published)})` : `${ymd(meta.published)}`}</p>
  <div class="g-body">
${md(g.body)}
  </div>
  ${cta}
  <p class="g-share-row"><button type="button" class="g-share" data-share>이 글 공유하기</button></p>
</article>
${related.length ? `<section class="g-related" aria-labelledby="rel"><h2 id="rel">함께 읽으면 좋은 글</h2><ul>${related.map((r) => `<li><a href="/guide/${r.meta.slug}/"><strong>${esc(r.meta.title)}</strong><span>${esc(r.meta.description)}</span></a></li>`).join("")}</ul></section>` : ""}`;
}

function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}

// outDir(vite 가 만든 dist)에 안내 글·필수 페이지·robots·sitemap·rss 를 만든다
export async function build({ outDir, site = DEFAULT_SITE, guides, pagesDir = PAGES_DIR, today = kstToday() }) {
  if (!fs.existsSync(outDir)) throw new Error(`${outDir} 가 없습니다. vite build 를 먼저 하세요`);
  site = site.replace(/\/$/, "");
  guides = sortGuides(guides);
  const lastmod = {};

  for (const g of guides) {
    const urlPath = `/guide/${g.meta.slug}/`;
    lastmod[urlPath] = g.meta.updated;
    const jsonld = {
      "@context": "https://schema.org", "@type": "Article", headline: g.meta.title, description: g.meta.description,
      datePublished: g.meta.published, dateModified: g.meta.updated, inLanguage: "ko",
      author: { "@type": "Organization", name: OPERATOR.team }, publisher: { "@type": "Organization", name: NAME },
      mainEntityOfPage: `${site}${urlPath}`,
    };
    write(path.join(outDir, "guide", g.meta.slug, "index.html"),
      page(site, { title: `${g.meta.title} | ${NAME}`, description: g.meta.description, urlPath, body: articleHtml(g, guides), jsonld }));
  }

  // 글이 하나도 없으면 빈 목록 페이지를 만들지 않는다(애드센스 심사에서 '빈 페이지'로 보일 수 있음)
  // 게시판 모양: 한 쪽에 PER_PAGE 개씩. 1쪽은 /guide/, 2쪽부터 /guide/page/2/
  const board = newestFirst(guides);
  const totalPages = Math.ceil(board.length / PER_PAGE);
  for (let cur = 1; cur <= totalPages; cur++) {
    const slice = board.slice((cur - 1) * PER_PAGE, cur * PER_PAGE);
    const urlPath = pageUrl(cur);
    write(path.join(outDir, ...urlPath.split("/").filter(Boolean), "index.html"), page(site, {
      title: `재취업 가이드${cur > 1 ? ` ${cur}쪽` : ""} | ${NAME}`, type: "website", urlPath, scripts: ["/guide/board.js"],
      description: "50세 이상 재취업에 필요한 자격증·국비 교육·취업 지원 기관 정보를 공공 데이터로 분석하고 정리한 글입니다.",
      body: boardHtml(slice, { cur, total: totalPages, count: board.length, startNo: board.length - (cur - 1) * PER_PAGE, today }),
    }));
  }

  // 필수 페이지(개인정보처리방침·소개·문의)
  const pageUrls = [];
  for (const [slug] of PAGES) {
    const file = path.join(pagesDir, `${slug}.md`);
    if (!fs.existsSync(file)) throw new Error(`${file} 가 없습니다(필수 페이지)`);
    const { meta, body } = splitFront(file);
    for (const k of ["title", "description", "updated"]) if (!meta[k]) throw new Error(`${file}: ${k} 가 없습니다`);
    const urlPath = `/${slug}/`;
    pageUrls.push(urlPath);
    lastmod[urlPath] = meta.updated;
    write(path.join(outDir, slug, "index.html"), page(site, {
      title: `${meta.title} | ${NAME}`, description: meta.description, urlPath, type: "website",
      body: `<article class="g-article">
  <h1>${esc(meta.title)}</h1>
  <p class="g-meta">${OPERATOR.team} · ${ymd(meta.updated)} 고침</p>
  <div class="g-body">
${md(body)}
  </div>
</article>`,
    }));
  }

  // 없는 주소로 들어온 방문자에게 보여 줄 화면. 이 파일이 없으면 호스팅의 영어 오류 글자만 나온다.
  // 검색에는 잡히지 않게 하고(noindex), 정해진 주소(canonical)는 두지 않는다.
  write(path.join(outDir, "404.html"), page(site, {
    title: `페이지를 찾을 수 없습니다 | ${NAME}`, description: "주소가 바뀌었거나 없는 페이지입니다.", urlPath: "/", type: "website", ads: false,
    body: `<section class="g-list"><h1>페이지를 찾을 수 없습니다</h1><p class="g-lead">주소가 바뀌었거나 없는 페이지입니다. 아래에서 다시 찾아보세요.</p>
<ul><li><a href="/"><strong>처음 화면</strong><span>사는 곳과 관심 분야로 교육·자격증·채용공고 찾기</span></a></li>${guides.length ? `<li><a href="/guide/"><strong>가이드</strong><span>자격증·국비 교육·재취업 정보 글 모음</span></a></li>` : ""}</ul></section>`,
  }).replace(/<link rel="canonical"[^>]*>/, '<meta name="robots" content="noindex" />'));

  const urls = ["/", ...(guides.length ? ["/guide/", ...guides.map((g) => `/guide/${g.meta.slug}/`)] : []), ...pageUrls];
  // 이름으로 적힌 로봇은 '*' 묶음을 읽지 않으므로, 막는 줄(/api/, /admin/)을 두 묶음 모두에 적는다
  const extra = fs.existsSync(ROBOTS_EXTRA_FILE) ? fs.readFileSync(ROBOTS_EXTRA_FILE, "utf8").trim() : "";
  fs.writeFileSync(path.join(outDir, "robots.txt"),
    `User-agent: *\n${ROBOTS_RULES}\n\n${NAMED_BOTS.map((b) => `User-agent: ${b}`).join("\n")}\n${ROBOTS_RULES}\n\nSitemap: ${site}/sitemap.xml\n${extra ? `\n${extra}\n` : ""}`);
  fs.writeFileSync(path.join(outDir, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `  <url><loc>${site}${u}</loc>${lastmod[u] ? `<lastmod>${lastmod[u]}</lastmod>` : ""}</url>`).join("\n")}\n</urlset>\n`);

  // AI 에이전트(챗GPT·클로드·퍼플렉시티 등)가 사이트를 빨리 파악하도록: 사이트 요약(llms.txt)과 글의 마크다운 사본
  for (const g of guides) {
    write(path.join(outDir, "guide", g.meta.slug, "index.md"),
      `# ${g.meta.title}\n\n> ${g.meta.description}\n\n- 펴낸 곳: ${NAME} (${OPERATOR.team})\n- 처음 쓴 날: ${g.meta.published} · 고친 날: ${g.meta.updated}\n- 원문: ${site}/guide/${g.meta.slug}/\n\n${g.body.trim()}\n`);
  }
  fs.writeFileSync(path.join(outDir, "llms.txt"), `# ${NAME}

> 50세 이상이 다시 일을 시작할 때 필요한 국비 교육, 국가기술자격 시험 일정, 채용 행사·일자리, 지역 지원 기관 정보를 한곳에서 찾는 무료 한국어 사이트입니다. 회원가입이 없습니다. 자료는 한국산업인력공단(큐넷), 고용24, 한국노인인력개발원의 공공 데이터(OPEN-API)에서 받아 옵니다.

- 첫 화면(${site}/)은 지역과 관심 분야를 골라 검색하는 화면이며 자바스크립트로 그려집니다. 글로 된 정보는 아래 가이드에 있습니다.
- 가이드는 공공 데이터를 직접 모아 분석한 글로, 글마다 출처와 확인한 날짜를 적습니다.
- 접수 기간·정원처럼 자주 바뀌는 내용은 해당 기관 누리집에서 다시 확인해야 합니다.
${guides.length ? `
## 가이드

${guides.map((g) => `- [${g.meta.title}](${site}/guide/${g.meta.slug}/index.md): ${g.meta.description}`).join("\n")}
` : ""}
## 사이트 정보

- [소개](${site}/about/): 누가 왜 운영하는지, 자료 출처
- [문의](${site}/contact/): 틀린 정보 신고와 문의 방법
- [개인정보처리방침](${site}/privacy/)
${guides.length ? `- [가이드 목록](${site}/guide/) · [RSS](${site}/rss.xml) · [사이트맵](${site}/sitemap.xml)\n` : `- [사이트맵](${site}/sitemap.xml)\n`}`);

  if (guides.length) {
    const rfc =(d) => new Date(`${d}T09:00:00+09:00`).toUTCString();
    const cdata = (h) => `<![CDATA[${h.replaceAll("]]>", "]]]]><![CDATA[>")}]]>`;
    const items = [...guides].sort((x, y) => y.meta.published.localeCompare(x.meta.published)).map((g) => {
      const url = `${site}/guide/${g.meta.slug}/`;
      // 본문 안의 /로 시작하는 링크는 전체 주소로(RSS 리더에서도 눌리게)
      const html = md(g.body).replace(/(href|src)="\/(?!\/)/g, `$1="${site}/`);
      return `    <item>
      <title>${esc(g.meta.title)}</title>
      <link>${url}</link>
      <guid isPermaLink="true">${url}</guid>
      <pubDate>${rfc(g.meta.published)}</pubDate>
      <description>${esc(g.meta.description)}</description>
      <content:encoded>${cdata(html)}</content:encoded>
    </item>`;
    }).join("\n");
    const newest = guides.reduce((m, g) => (g.meta.updated > m ? g.meta.updated : m), "1970-01-01");
    fs.writeFileSync(path.join(outDir, "rss.xml"), `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>${NAME} 가이드</title>
    <link>${site}/guide/</link>
    <description>50세 이상 재취업에 필요한 자격증·국비 교육·취업 지원 기관 정보를 공공 데이터로 분석하고 정리한 글</description>
    <language>ko</language>
    <lastBuildDate>${rfc(newest)}</lastBuildDate>
    <atom:link href="${site}/rss.xml" rel="self" type="application/rss+xml" />
${items}
  </channel>
</rss>
`);
    const indexPath = path.join(outDir, "index.html");
    let index = fs.readFileSync(indexPath, "utf8");
    if (!index.includes("application/rss+xml")) {
      index = index.replace("</head>", () => `  <link rel="alternate" type="application/rss+xml" title="${NAME} 가이드" href="${site}/rss.xml" />
  </head>`);
    }
    // 첫 화면에 가이드 목록을 심는다: 화면(React)이 이 자료로 '재취업 가이드' 묶음을 그리고,
    // 자바스크립트를 돌리지 않는 로봇이 읽는 요약(noscript)에도 글마다 링크를 넣는다.
    if (!index.includes('id="guides-data"')) {
      const data = JSON.stringify(board.map((g) => ({ slug: g.meta.slug, title: g.meta.title, description: g.meta.description, published: g.meta.published, updated: g.meta.updated }))).replace(/</g, "\\u003c");
      index = index.replace("</body>", () => `<script id="guides-data" type="application/json">${data}</script>
</body>`);
      const links = guides.map((g) => `<li><a href="/guide/${g.meta.slug}/">${esc(g.meta.title)}</a></li>`).join("\n");
      index = index.replace(/(<noscript>[\s\S]*?<li><a href="\/guide\/">[^<]*<\/a><\/li>)/, (m) => `${m}
${links}`);
    }
    fs.writeFileSync(indexPath, index);
  }
  return { guides: guides.length, pages: pageUrls.length, urls: urls.map((u) => `${site}${u}`) };
}
