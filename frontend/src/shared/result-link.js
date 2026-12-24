// 결과 화면의 주소와 공유 글자를 만든다.
// 재료는 '마지막으로 성공한 검색 조건' 하나뿐이다. API(/api/hub) 응답의 query = { sido, preset } 를 그대로 받는다.
//
// 입력 칸에 골라 둔 값으로 만들면 안 되는 이유: 결과를 본 뒤 사는 곳이나 관심 분야만 바꾸고 아직 찾지 않은 상태에서
// 탭을 누르거나 공유하면, 화면의 결과는 대구인데 주소와 공유 글자는 부산을 가리키게 된다(2026-12-24 고침).

export const SITE_NAME = "50+ 재취업 길잡이";

/** 결과를 다시 여는 주소의 물음표 뒤쪽. 예: "?sido=대구&preset=운전·중장비&tab=jobs". 찾은 결과가 없으면 "". */
export function resultSearch(query, tab) {
  if (!query?.sido || !query?.preset) return "";
  const p = new URLSearchParams({ sido: query.sido, preset: query.preset });
  if (tab) p.set("tab", tab);
  return "?" + p.toString();
}

/** 다른 사람에게 보낼 전체 주소. here = window.location. 화면 안 이동 표시(#apply 등)와 다른 꼬리표는 넣지 않는다. */
export function resultUrl(query, tab, here) {
  return here.origin + here.pathname + resultSearch(query, tab);
}

/** 공유 창에 뜨는 제목. */
export function shareTitle(query) {
  return query?.sido && query?.preset ? `${query.sido} ${query.preset} 재취업 정보 | ${SITE_NAME}` : SITE_NAME;
}
