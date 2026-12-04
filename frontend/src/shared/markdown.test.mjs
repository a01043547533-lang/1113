// 표를 휴대폰에서 읽을 수 있게 내보내는지 시험한다(칸마다 머리글 이름표, 넓은 표 표시)
import test from "node:test";
import assert from "node:assert/strict";
import { renderMarkdown } from "./markdown.js";

const table = (cols, rows = 2) => {
  const head = `| ${cols.join(" | ")} |`;
  const line = `|${cols.map(() => "---").join("|")}|`;
  const body = Array.from({ length: rows }, (_, r) => `| ${cols.map((c, i) => `${c}${r}${i}`).join(" | ")} |`);
  return [head, line, ...body].join("\n");
};

test("표의 칸마다 그 열의 머리글이 이름표(data-label)로 붙는다", () => {
  const html = renderMarkdown(table(["종목", "필기", "실기", "합계"]));
  assert.ok(html.includes('<td data-label="종목">종목00</td>'), html);
  assert.ok(html.includes('<td data-label="합계">합계13</td>'), html);
  assert.ok(html.includes("<table>"));
});

test("열이 4개 이상인 표는 휴대폰에서 카드로 바꿀 수 있게 표시한다", () => {
  assert.ok(renderMarkdown(table(["가", "나", "다", "라"])).includes('<div class="table-wrap table-cards">'));
  assert.ok(renderMarkdown(table(["가", "나", "다"])).includes('<div class="table-wrap">'));
});

test("머리글의 굵은 글씨·따옴표는 이름표에서 글자만 남긴다", () => {
  const html = renderMarkdown('| **굵은** 이름 | "따옴표" |\n|---|---|\n| 1 | 2 |');
  assert.ok(html.includes('<td data-label="굵은 이름">1</td>'), html);
  assert.ok(html.includes('<td data-label="&quot;따옴표&quot;">2</td>'), html);
});

test("가운데·오른쪽 정렬 표에서도 이름표가 붙는다", () => {
  const html = renderMarkdown("| 종목 | 건수 |\n|---|---:|\n| 전기 | 10 |");
  assert.match(html, /<td[^>]*data-label="건수"[^>]*>10<\/td>/);
});

test("본문에 '# 제목'을 쓰면 본문 제목이 한 단계씩 내려가 페이지의 h1 이 하나로 남는다", () => {
  const html = renderMarkdown("# 큰 제목\n\n## 중간\n\n### 작은");
  assert.ok(!html.includes("<h1"), html);
  assert.ok(html.includes("<h2>큰 제목</h2>") && html.includes("<h3>중간</h3>") && html.includes("<h4>작은</h4>"), html);
});
