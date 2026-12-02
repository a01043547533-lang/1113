// IndexNow: 글이 새로 생기거나 바뀌었다고 검색엔진에 바로 알리는 약속.
// 빙·네이버·얀덱스 등이 받으며(https://www.indexnow.org), 빙의 색인은 챗GPT 검색·코파일럿 같은 AI 에이전트도 쓴다.
// 구글과 다음은 IndexNow 를 받지 않는다(구글은 서치 콘솔의 sitemap, 다음은 웹마스터도구로 따로 등록).
//
// 열쇠: public/<32자리>.txt 파일(내용 = 파일 이름). 사이트 주인임을 보이는 용도라 공개돼도 된다.
import fs from "node:fs";
import path from "node:path";

const ENDPOINT = "https://api.indexnow.org/indexnow";

// dir(public 또는 dist)에서 열쇠 파일을 찾아 열쇠를 돌려준다. 없으면 null.
export function findIndexNowKey(dir) {
  if (!fs.existsSync(dir)) return null;
  for (const name of fs.readdirSync(dir)) {
    const m = name.match(/^([a-f0-9]{32})\.txt$/);
    if (m && fs.readFileSync(path.join(dir, name), "utf8").trim() === m[1]) return m[1];
  }
  return null;
}

// 주소 목록을 알린다. 무슨 일이 있어도 예외를 내지 않는다(알림 실패가 배포를 막으면 안 된다).
export async function pingIndexNow({ site, key, urls, fetch = globalThis.fetch }) {
  if (!key) return "no_key";
  try {
    const res = await fetch(ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json; charset=utf-8" },
      body: JSON.stringify({ host: new URL(site).host, key, keyLocation: `${site}/${key}.txt`, urlList: urls }),
      signal: AbortSignal.timeout(10000),
    });
    return res.ok ? "sent" : "failed";
  } catch {
    return "failed";
  }
}
