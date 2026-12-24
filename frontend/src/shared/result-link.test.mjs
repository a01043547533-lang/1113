// 결과 화면의 주소·공유 글자는 '마지막으로 성공한 검색 조건'(API 응답의 query)만으로 만든다.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { resultSearch, resultUrl, shareTitle } from "./result-link.js";

const FOUND = { sido: "대구", preset: "운전·중장비" };

test("결과 주소는 찾은 조건과 탭을 예전과 같은 모양(sido·preset·tab 순서)으로 담는다", () => {
  assert.equal(resultSearch(FOUND, "jobs"), "?" + new URLSearchParams({ sido: "대구", preset: "운전·중장비", tab: "jobs" }).toString());
  const back = new URLSearchParams(resultSearch(FOUND, "exams"));
  assert.deepEqual([back.get("sido"), back.get("preset"), back.get("tab")], ["대구", "운전·중장비", "exams"]);
});

test("찾은 결과가 없으면 주소를 만들지 않는다(찾지도 않은 조건을 주소에 넣지 않는다)", () => {
  for (const q of [null, undefined, {}, { sido: "대구" }, { preset: "미용" }]) assert.equal(resultSearch(q, "jobs"), "");
});

test("공유 주소는 사이트 주소에 결과 조건만 붙인다(화면 안 이동 표시 #… 나 다른 꼬리표는 넣지 않는다)", () => {
  const here = new URL("https://jobmatch50.biz/?sido=부산&preset=미용&tab=alba&utm_source=x#apply");
  const url = new URL(resultUrl(FOUND, "trainings", here));
  assert.equal(url.origin + url.pathname, "https://jobmatch50.biz/");
  assert.deepEqual([...url.searchParams.entries()], [["sido", "대구"], ["preset", "운전·중장비"], ["tab", "trainings"]]);
  assert.equal(url.hash, "");
});

test("공유 제목은 찾은 조건으로 만든다", () => {
  assert.equal(shareTitle(FOUND), "대구 운전·중장비 재취업 정보 | 50+ 재취업 길잡이");
  assert.equal(shareTitle(null), "50+ 재취업 길잡이");
});

test("첫 화면은 주소·공유를 입력 칸의 값이 아니라 찾은 결과(data.query)로 만든다", () => {
  const app = fs.readFileSync(path.resolve(import.meta.dirname, "..", "App.jsx"), "utf8");
  assert.ok(app.includes('from "./shared/result-link.js"'));
  // 입력 칸 상태(sido, preset)를 그대로 주소로 만들던 옛 코드가 돌아오지 않게 한다
  assert.ok(!/URLSearchParams\(\{\s*sido,\s*preset,\s*tab/.test(app), "입력 칸 값으로 주소를 만들면 안 된다");
  assert.ok(!/title:\s*`\$\{sido\} \$\{preset\}/.test(app), "입력 칸 값으로 공유 제목을 만들면 안 된다");
  const share = app.slice(app.indexOf("async function share()"), app.indexOf("function toSearch()"));
  assert.ok(share.includes("data?.query") && share.includes("resultUrl(") && share.includes("shareTitle("));
});
