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
renderer.image = (href, title, text) => (SAFE_IMAGE.test(href || "") ? baseImage(href, title, text) : esc(text || ""));
// 표는 휴대폰에서 옆으로 밀어 볼 수 있게 감싼다
renderer.table = (header, body) => `<div class="table-wrap">${baseTable(header, body)}</div>`;

const marked = new Marked({ gfm: true, renderer });

export function renderMarkdown(text) {
  const source = String(text || "")
    .replaceAll(BOLD_OPEN, "").replaceAll(BOLD_CLOSE, "")
    // marked 는 굵은 글씨가 따옴표·괄호·% 로 끝나고 바로 한글이 붙으면(**“…”**입니다) 별표를 그대로 내보낸다.
    // 그래서 굵은 글씨는 먼저 자리 표시로 바꿔 두고, 변환이 끝난 뒤 <strong> 으로 바꾼다.
    .replace(/\*\*([^*\n]+?)\*\*/g, `${BOLD_OPEN}$1${BOLD_CLOSE}`);
  return marked.parse(source).replaceAll(BOLD_OPEN, "<strong>").replaceAll(BOLD_CLOSE, "</strong>");
}
