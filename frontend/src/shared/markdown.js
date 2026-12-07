// 안내 글 본문(마크다운) → HTML.  공개 페이지를 만드는 빌드 스크립트와 관리자 미리보기가 이 함수 하나를 같이 쓴다.
//
// 안전 장치: 글을 쓰는 관리자가 여러 명일 수 있으므로, 본문에 적힌 HTML 은 실행하지 않고 글자 그대로 보여 준다.
//   - <script>, <img onerror=…> 같은 HTML → 글자로 바꿔 보여 줌
//   - 링크는 https://, http://, mailto:, 사이트 안 주소(/…, #…)만. 사진은 https:// 와 사이트 안 주소만.
//     (javascript: 주소나 //다른사이트 는 링크로 만들지 않고 글자만 남긴다)
import { Marked, Renderer } from "marked";

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const SAFE_LINK = /^(https?:\/\/|mailto:|\/(?!\/)|#)/i;
const SAFE_IMAGE = /^(https:\/\/|\/(?!\/))/i;
// 굵은 글씨 자리 표시(본문에 쓰일 일이 없는 글자). marked 를 거친 뒤 <strong> 으로 바꾼다.
const BOLD_OPEN = "";
const BOLD_CLOSE = "";

const renderer = new Renderer();
const baseLink = renderer.link.bind(renderer);
const baseImage = renderer.image.bind(renderer);
const baseTable = renderer.table.bind(renderer);

renderer.html = (html) => esc(html);
renderer.link = (href, title, text) => {
  if (!SAFE_LINK.test(href || "")) return text;
  const html = baseLink(href, title, text);
  // 바깥 링크는 새 창으로
  return /^https?:\/\//i.test(href) ? html.replace("<a ", '<a target="_blank" rel="noopener" ') : html;
};
// 사이트 안 안내 글 사진(/guide/img/…)은 모두 960×540 으로 맞춰 올린다 → 크기를 적어 두어 글이 밀리지 않게 하고, 화면에 올 때 불러온다.
const GUIDE_PHOTO = /^\/guide\/img\//;
renderer.image = (href, title, text) => {
  if (!SAFE_IMAGE.test(href || "")) return esc(text || "");
  const html = baseImage(href, title, text);
  return GUIDE_PHOTO.test(href) ? html.replace("<img ", '<img width="960" height="540" loading="lazy" decoding="async" ') : html;
};
// 표: 좁은 화면에서도 읽을 수 있게 내보낸다.
//   - 칸(td)마다 그 열의 머리글을 data-label 로 붙인다 → 휴대폰에서는 한 줄을 '머리글: 값' 묶음(카드)으로 보여 줄 수 있다
//   - 열이 4개 이상이면 table-cards 표시를 붙인다(열이 적은 표는 그대로 표로 보여도 화면에 들어간다)
const CARD_COLUMNS = 4;
renderer.table = (header, body) => {
  const labels = [...header.matchAll(/<th[^>]*>([\s\S]*?)<\/th>/g)]
    .map((m) => m[1].replace(/<[^>]*>/g, "").replaceAll(BOLD_OPEN, "").replaceAll(BOLD_CLOSE, "").replace(/\s+/g, " ").trim().replace(/"/g, "&quot;"));
  const labelled = body.replace(/<tr>([\s\S]*?)<\/tr>/g, (row, cells) => {
    let i = 0;
    return `<tr>${cells.replace(/<td/g, () => `<td data-label="${labels[i++] ?? ""}"`)}</tr>`;
  });
  const cls = labels.length >= CARD_COLUMNS ? "table-wrap table-cards" : "table-wrap";
  return `<div class="${cls}">${baseTable(header, labelled)}</div>`;
};

const marked = new Marked({ gfm: true, renderer });

export function renderMarkdown(text) {
  const source = String(text || "")
    .replaceAll(BOLD_OPEN, "").replaceAll(BOLD_CLOSE, "")
    // marked 는 굵은 글씨가 따옴표·괄호·% 로 끝나고 바로 한글이 붙으면(**“…”**입니다) 별표를 그대로 내보낸다.
    // 그래서 굵은 글씨는 먼저 자리 표시로 바꿔 두고, 변환이 끝난 뒤 <strong> 으로 바꾼다.
    .replace(/\*\*([^*\n]+?)\*\*/g, `${BOLD_OPEN}$1${BOLD_CLOSE}`);
  // 제목 단계: 페이지의 h1 은 글 제목 하나뿐이어야 한다. 본문에 '# 제목'을 썼으면 본문 제목을 모두 한 단계씩 내린다(# → h2, ## → h3).
  const tokens = marked.lexer(source);
  const heads = [];
  marked.walkTokens(tokens, (t) => { if (t.type === "heading") heads.push(t); });
  if (heads.some((t) => t.depth === 1)) heads.forEach((t) => { t.depth = Math.min(6, t.depth + 1); });
  return marked.parser(tokens).replaceAll(BOLD_OPEN, "<strong>").replaceAll(BOLD_CLOSE, "</strong>");
}
