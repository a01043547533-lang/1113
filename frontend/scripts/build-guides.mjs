// 안내 글과 필수 페이지를 완성된 HTML 로 만든다.  (vite build 다음에 실행)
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
import { fileURLToPath, pathToFileURL } from "node:url";
import { marked } from "marked";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const GUIDES_DIR = path.join(ROOT, "content", "guides");
const PAGES_DIR = path.join(ROOT, "content", "pages");
const DEFAULT_SITE = "https://jobmatch50.biz";
const NAME = "50+ 재취업 길잡이";
const OPERATOR = { team: "재취업 길잡이 운영팀", email: "cdhlove2@naver.com" };
// 필수 페이지: 바닥글과 sitemap 에 이 순서로 들어간다
const PAGES = [["privacy", "개인정보처리방침"], ["about", "소개"], ["contact", "문의"]];

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const ymd = (s) => { const [y, m, d] = s.split("-").map(Number); return `${y}년 ${m}월 ${d}일`; };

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

// 바깥 링크는 새 창, 표는 휴대폰에서 옆으로 밀어 볼 수 있게 감싼다
const renderer = new marked.Renderer();
const baseLink = renderer.link.bind(renderer);
renderer.link = (href, title, text) => {
  const html = baseLink(href, title, text);
  return /^https?:\/\//.test(href) ? html.replace("<a ", '<a target="_blank" rel="noopener" ') : html;
};
const baseTable = renderer.table.bind(renderer);
renderer.table = (header, body) => `<div class="table-wrap">${baseTable(header, body)}</div>`;
marked.use({ renderer, gfm: true });
// marked 는 굵은 글씨가 따옴표·괄호·% 로 끝나고 바로 한글이 붙으면(**“…”**입니다) 별표를 그대로 내보낸다. 그래서 굵은 글씨는 먼저 바꿔 둔다.
export const md = (text) => marked.parse(text.replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>"));

function page(site, { title, description, urlPath, body, jsonld, type = "article" }) {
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
<link rel="icon" href="/favicon.svg?v=4" type="image/svg+xml" />
<link rel="icon" href="/favicon.ico?v=4" sizes="any" />
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=4" />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css" />
<link rel="stylesheet" href="/guide/guide.css" />
<link rel="alternate" type="application/rss+xml" title="${NAME} 안내 글" href="${site}/rss.xml" />
<script src="/hit.js" defer></script>
${jsonld ? `<script type="application/ld+json">${JSON.stringify(jsonld).replace(/</g, "\\u003c")}</script>\n` : ""}</head>
<body>
<header class="g-nav">
  <div class="g-wrap g-nav-in">
    <a class="g-logo" href="/"><span class="g-bars" aria-hidden="true"><i></i><i></i><i></i></span>재취업 길잡이<sup>50+</sup></a>
    <nav aria-label="주요 메뉴"><a href="/guide/">안내 글</a><a class="g-btn" href="/#search">내 조건으로 찾기</a></nav>
  </div>
</header>
<main class="g-wrap">
${body}
</main>
<footer class="g-foot">
  <div class="g-wrap">
    <p><strong>${NAME}</strong> · 50세 이상을 위한 무료 재취업 정보. 회원가입이 없고 이름·연락처 같은 개인정보를 모으지 않습니다.</p>
    <p>운영: ${OPERATOR.team} · 문의 <a href="mailto:${OPERATOR.email}">${OPERATOR.email}</a> · <a href="/guide/">안내 글 전체</a> · <a href="/rss.xml">RSS 구독</a> · <a href="/">처음 화면</a></p>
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
  <p class="g-crumb"><a href="/guide/">안내 글</a></p>
  <h1>${esc(meta.title)}</h1>
  <p class="g-meta">${OPERATOR.team} · ${meta.updated !== meta.published ? `${ymd(meta.updated)} 고침 (처음 ${ymd(meta.published)})` : `${ymd(meta.published)}`}</p>
  <div class="g-body">
${md(g.body)}
  </div>
  ${cta}
</article>
${related.length ? `<section class="g-related" aria-labelledby="rel"><h2 id="rel">함께 읽으면 좋은 글</h2><ul>${related.map((r) => `<li><a href="/guide/${r.meta.slug}/"><strong>${esc(r.meta.title)}</strong><span>${esc(r.meta.description)}</span></a></li>`).join("")}</ul></section>` : ""}`;
}

function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}

// outDir(vite 가 만든 dist)에 안내 글·필수 페이지·robots·sitemap·rss 를 만든다
export async function build({ outDir, site = DEFAULT_SITE, guides, pagesDir = PAGES_DIR }) {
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
  if (guides.length) {
    const list = guides.map((g) => `<li><a href="/guide/${g.meta.slug}/"><strong>${esc(g.meta.title)}</strong><span>${esc(g.meta.description)}</span><em>${ymd(g.meta.updated)}</em></a></li>`).join("");
    write(path.join(outDir, "guide", "index.html"), page(site, {
      title: `안내 글 | ${NAME}`, type: "website", urlPath: "/guide/",
      description: "50세 이상 재취업에 필요한 자격증·국비 교육·취업 지원 기관 정보를 공공 데이터로 분석하고 정리한 글입니다.",
      body: `<section class="g-list"><h1>안내 글</h1><p class="g-lead">공공 데이터를 직접 모아 분석하고, 공식 누리집에서 확인한 내용만 씁니다. 글마다 출처와 확인한 날짜를 적어 둡니다. 새 글은 <a href="/rss.xml">RSS</a>로 받아 볼 수 있습니다.</p><ul>${list}</ul></section>`,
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

  const urls = ["/", ...(guides.length ? ["/guide/", ...guides.map((g) => `/guide/${g.meta.slug}/`)] : []), ...pageUrls];
  fs.writeFileSync(path.join(outDir, "robots.txt"), `User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /admin/\n\nSitemap: ${site}/sitemap.xml\n`);
  fs.writeFileSync(path.join(outDir, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `  <url><loc>${site}${u}</loc>${lastmod[u] ? `<lastmod>${lastmod[u]}</lastmod>` : ""}</url>`).join("\n")}\n</urlset>\n`);

  // AI 에이전트(챗GPT·클로드·퍼플렉시티 등)가 사이트를 빨리 파악하도록: 사이트 요약(llms.txt)과 글의 마크다운 사본
  for (const g of guides) {
    write(path.join(outDir, "guide", g.meta.slug, "index.md"),
      `# ${g.meta.title}\n\n> ${g.meta.description}\n\n- 펴낸 곳: ${NAME} (${OPERATOR.team})\n- 처음 쓴 날: ${g.meta.published} · 고친 날: ${g.meta.updated}\n- 원문: ${site}/guide/${g.meta.slug}/\n\n${g.body.trim()}\n`);
  }
  fs.writeFileSync(path.join(outDir, "llms.txt"), `# ${NAME}

> 50세 이상이 다시 일을 시작할 때 필요한 국비 교육, 국가기술자격 시험 일정, 채용 행사·일자리, 지역 지원 기관 정보를 한곳에서 찾는 무료 한국어 사이트입니다. 회원가입이 없습니다. 자료는 한국산업인력공단(큐넷), 고용24, 한국노인인력개발원의 공공 데이터(OPEN-API)에서 받아 옵니다.

- 첫 화면(${site}/)은 지역과 관심 분야를 골라 검색하는 화면이며 자바스크립트로 그려집니다. 글로 된 정보는 아래 안내 글에 있습니다.
- 안내 글은 공공 데이터를 직접 모아 분석한 글로, 글마다 출처와 확인한 날짜를 적습니다.
- 접수 기간·정원처럼 자주 바뀌는 내용은 해당 기관 누리집에서 다시 확인해야 합니다.
${guides.length ? `
## 안내 글

${guides.map((g) => `- [${g.meta.title}](${site}/guide/${g.meta.slug}/index.md): ${g.meta.description}`).join("\n")}
` : ""}
## 사이트 정보

- [소개](${site}/about/): 누가 왜 운영하는지, 자료 출처
- [문의](${site}/contact/): 틀린 정보 신고와 문의 방법
- [개인정보처리방침](${site}/privacy/)
${guides.length ? `- [안내 글 목록](${site}/guide/) · [RSS](${site}/rss.xml) · [사이트맵](${site}/sitemap.xml)\n` : `- [사이트맵](${site}/sitemap.xml)\n`}`);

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
    <title>${NAME} 안내 글</title>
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
    const index = fs.readFileSync(indexPath, "utf8");
    if (!index.includes("application/rss+xml")) {
      fs.writeFileSync(indexPath, index.replace("</head>", `  <link rel="alternate" type="application/rss+xml" title="${NAME} 안내 글" href="${site}/rss.xml" />
  </head>`));
    }
  }
  return { guides: guides.length, pages: pageUrls.length };
}

// `node scripts/build-guides.mjs` 로 직접 돌렸을 때만 실행(시험에서 import 할 때는 실행하지 않음)
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const outDir = path.resolve(ROOT, process.env.OUT_DIR || "dist");
  const site = process.env.SITE_URL || DEFAULT_SITE;
  const guides = loadGuidesFromFiles();
  const done = await build({ outDir, site, guides });
  console.log(`안내 글 ${done.guides}편, 필수 페이지 ${done.pages}개 → ${outDir} (sitemap·rss: ${site})`);
}
