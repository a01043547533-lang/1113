"""자동 글 작성: keyword_queue 에서 '대기' 중 점수가 가장 높은 키워드로 글 1편을 쓰고 '검토 대기'(review)로 저장한다.

부르는 곳: Vercel Cron(/api/cron/write, 매일 07시 KST).
  상태: 대기 → 작성중 → 발행됨(글이 저장됨, post_id 에 글 주소). 실패하면 대기로 돌리고, 두 번 실패하면 제외.
  저장한 글은 공개되지 않는다. 관리자 화면에서 사람이 읽고 고친 뒤 공개한다.

사실 확인 방식:
  Claude 가 web_search·web_fetch 로 공식 누리집(OFFICIAL_DOMAINS)만 찾아 읽고 쓴다.
  검색 결과를 근거로 쓴 문장에는 응답의 인용(citation)이 붙고, 프로그램이 그 문장 뒤에 [출처: 제목](주소) 링크를 단다.
  숫자(금액·기간·날짜 등)가 있는데 공식 출처 링크가 없는 문단에는 UNVERIFIED_MARK 를 붙인다.
  이 표시가 남아 있으면 관리자 화면에서 공개할 수 없다(app/routers/admin.py).
"""
import re
import time
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from app.config import Settings
from app.store import SLUG_RE, NotFound

UNVERIFIED_MARK = "〔출처 확인 필요〕"
MAX_ATTEMPTS = 2
STALE_MINUTES = 30
ROTATE_LAST = 3           # 최근 글 3편과 같은 시드에서 나온 키워드는 건너뛴다(시드 돌려 쓰기)
TIME_BUDGET = 230          # 초. Vercel 함수 한도(300초) 안에 저장까지 끝내야 한다
KST = ZoneInfo("Asia/Seoul")

# 근거로 인정하는 공식 누리집(하위 주소 포함)
OFFICIAL_DOMAINS = [
    "moel.go.kr",        # 고용노동부
    "work24.go.kr",      # 고용24(실업급여·국민내일배움카드·채용)
    "ei.go.kr",          # 고용보험
    "q-net.or.kr",       # 큐넷(국가기술자격 시험)
    "hrdkorea.or.kr",    # 한국산업인력공단
    "kopo.ac.kr",        # 한국폴리텍대학
    "mogef.go.kr",       # 성평등가족부(여성경력온센터, 옛 새일센터)
    "kordi.or.kr",       # 한국노인인력개발원
    "seniorro.or.kr",    # 노인일자리 여기
    "korea.kr",          # 대한민국 정책브리핑
    "law.go.kr",         # 국가법령정보센터
    "gov.kr",            # 정부24
    "nps.or.kr",         # 국민연금공단
    "kosis.kr",          # 국가통계포털
]


def is_official(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in OFFICIAL_DOMAINS)


def _today() -> str:
    return datetime.now(KST).date().isoformat()


SYSTEM = """당신은 '50+ 재취업 길잡이'(jobmatch50.biz)의 가이드 글을 쓰는 편집자입니다.
독자는 50세 이상이고, 다시 일을 찾으며 국비 교육·자격증·실업급여·일자리 정보를 찾는 사람입니다.

[사실 규칙: 가장 중요]
- 실업급여(구직급여) 금액·조건, 지원금, 국비 교육 제도(국민내일배움카드 등), 자격증 시험 일정·응시료, 채용 정보 같은 사실은
  web_search·web_fetch 로 찾은 공식 누리집(고용노동부, 고용24, 고용보험, 큐넷, 한국산업인력공단, 폴리텍, 여성경력온센터, 한국노인인력개발원,
  대한민국 정책브리핑, 국가법령정보센터 등)의 내용으로만 쓴다. 검색 결과에서 확인한 내용은 그 결과를 근거로 쓴다.
- 공식 자료에서 확인하지 못한 숫자·조건·날짜는 쓰지 않는다. 일반 설명이라 꼭 필요한데 확인하지 못했으면 그 문장 끝에 〔출처 확인 필요〕를 붙인다.
- 기준 연도와 기준일을 분명히 쓴다. 이미 지난 일정을 앞으로 있을 일처럼 쓰지 않는다.
- 사람 이야기, 후기, 경험담, 통계를 지어내지 않는다. 주소(URL)는 본문에 쓰지 않는다(출처 링크는 프로그램이 붙인다).
- 여성새로일하기센터(새일센터)는 2026년 12월 1일부터 이름이 '여성경력온센터'로 바뀌었다(성평등가족부 발표, 2027년 말까지 옛 이름도 함께 씀). 글에서는 새 이름을 쓰고, 처음 한 번만 괄호에 옛 이름을 적는다.

[쓰는 법]
- 쉬운 말로, 한 문장은 짧게. 한 문단은 2~3문장. 문단 사이는 빈 줄.
- 첫 문단 2~3문장에 중심 검색어를 넣고, 독자가 검색한 질문에 바로 답한다.
- ## 소제목 3~4개. 소제목은 독자가 실제로 검색할 낱말로. 질문형 소제목은 1개까지.
- 공식 자료로 확인한 내용을 비교하는 표를 하나 넣어도 된다(열 2~3개).
- 소주제마다 오늘 바로 할 수 있는 행동 하나(어느 누리집의 어느 메뉴에서 무엇을 확인하는지)를 넣는다.
- 본문은 약 2,500~3,500자.
- 쓰지 않는 것: 글 차례 예고("첫째·둘째·셋째", "이번 글에서는"), 진행자 말투, 결론에서 서론 되풀이, 과장("꼭", "무조건", "100%").

[출력]
검색과 읽기를 모두 마친 뒤, 아래 형식의 원고만 출력한다. 검색하는 동안에는 설명 글을 쓰지 않는다.
제목: (중심 검색어가 들어간 제목, 40자 안팎)
설명: (검색 결과에 보일 설명, 80~150자)
주소: (영문 소문자와 붙임표로 된 글 주소, 3~6단어. 예: unemployment-benefit-over-50)
---
(본문 마크다운. '# 제목' 줄은 쓰지 않고 첫 문단부터 시작한다)"""


def _user_prompt(keyword: str, recent_titles: list[str], today: str) -> str:
    recent = " / ".join(recent_titles[:15]) or "없음"
    return (f"중심 검색어: {keyword}\n오늘(한국 시간): {today}\n"
            f"이 사이트의 최근 글 제목: {recent}\n같은 내용을 되풀이하지 말고 다른 질문에 답한다.\n"
            "먼저 공식 누리집을 검색해 사실을 확인한 뒤 원고를 써 주세요.")


async def ask_claude(settings: Settings, keyword: str, recent_titles: list[str]) -> list[dict]:
    """Claude 에게 원고를 받아 [{"type": "text", "text": ..., "citations": [{"url", "title"}]}] 꼴로 돌려준다."""
    import anthropic

    if not settings.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY 환경 변수가 비어 있습니다.")
    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=TIME_BUDGET, max_retries=1)
    # 기본형 검색 도구를 쓴다. 최신형(2026-02-09 판, 동적 필터링)은 검색 결과를 코드로 걸러 읽어서 본문에 인용(citation)이 붙지 않는다
    # (2026-12-03 실제 응답으로 확인). 인용이 있어야 문장마다 공식 출처를 달고, 없는 문장을 표시할 수 있다.
    tools = [
        {"type": "web_search_20250305", "name": "web_search", "max_uses": 6, "allowed_domains": OFFICIAL_DOMAINS,
         "user_location": {"type": "approximate", "country": "KR", "timezone": "Asia/Seoul"}},
        {"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": 3, "allowed_domains": OFFICIAL_DOMAINS,
         "max_content_tokens": 20000},
    ]
    messages = [{"role": "user", "content": _user_prompt(keyword, recent_titles, _today())}]
    parts: list[dict] = []
    started = time.monotonic()
    for _ in range(4):
        async with client.beta.messages.stream(
            model=settings.POST_MODEL or "claude-opus-5-5",
            max_tokens=16000,
            system=SYSTEM,
            messages=messages,
            tools=tools,
            output_config={"effort": "medium"},
            # 안전 분류기가 드물게 거절하면 서버가 다른 모델로 대신 처리한다
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            message = await stream.get_final_message()
        if message.stop_reason == "refusal":
            raise RuntimeError("Claude 가 이 글 요청을 거절했습니다.")
        if message.stop_reason == "max_tokens":
            raise RuntimeError("원고가 출력 한도에서 잘렸습니다.")
        for block in message.content:
            if block.type == "text":
                cites = [{"url": c.url, "title": getattr(c, "title", "") or ""}
                         for c in (block.citations or []) if getattr(c, "url", None)]
                parts.append({"type": "text", "text": block.text, "citations": cites})
        if message.stop_reason != "pause_turn":
            return parts
        if time.monotonic() - started > TIME_BUDGET * 0.6:
            raise RuntimeError("검색이 오래 걸려 시간 안에 원고를 마치지 못했습니다.")
        messages.append({"role": "assistant", "content": message.content})   # 멈춘 곳부터 이어서
    raise RuntimeError("검색이 끝나지 않아 원고를 받지 못했습니다.")


# OpenAI 가격(1백만 토큰당 달러: 입력, 출력, 캐시된 입력). OpenAI 가격 페이지 2026-12-18 기준. 웹 검색은 한 번에 $0.01.
OPENAI_PRICE = {"gpt-6.3-astra": (8, 40, 0.4), "gpt-6.2-sol": (2, 10, 0.1), "gpt-6.1-terra": (1, 5, 0.05), "gpt-6-luna": (0.1, 0.5, 0.01)}


def openai_parts(data: dict) -> list[dict]:
    """Responses API 답을 ask_claude 와 같은 꼴([{"type","text","citations"}])로 바꾼다.
    url_citation 은 인용한 글자가 끝나는 곳에서 조각을 끊어 그 조각에 붙인다."""
    parts: list[dict] = []
    for item in data.get("output") or []:
        if item.get("type") != "message":
            continue
        for c in item.get("content") or []:
            if c.get("type") != "output_text":
                continue
            text = c.get("text") or ""
            notes = sorted((a for a in c.get("annotations") or [] if a.get("type") == "url_citation" and a.get("url")),
                           key=lambda a: a.get("end_index", 0))
            pos = 0
            for a in notes:
                end = max(pos, min(len(text), int(a.get("end_index", 0))))
                cite = {"url": a["url"], "title": a.get("title") or ""}
                if end > pos:
                    parts.append({"type": "text", "text": text[pos:end], "citations": [cite]})
                    pos = end
                elif parts:
                    parts[-1]["citations"].append(cite)
            if pos < len(text):
                parts.append({"type": "text", "text": text[pos:], "citations": []})
    return parts


async def ask_openai(settings: Settings, keyword: str, recent_titles: list[str]) -> list[dict]:
    """OpenAI(Responses API, 공식 누리집으로 좁힌 웹 검색)에게 원고를 받아 ask_claude 와 같은 꼴로 돌려준다."""
    import httpx

    if not settings.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY 환경 변수가 비어 있습니다.")
    body = {
        "model": settings.OPENAI_MODEL or "gpt-6.2-sol",
        "instructions": SYSTEM,
        "input": _user_prompt(keyword, recent_titles, _today()),
        "tools": [{"type": "web_search", "filters": {"allowed_domains": OFFICIAL_DOMAINS},
                   "user_location": {"type": "approximate", "country": "KR", "timezone": "Asia/Seoul"}}],
        "reasoning": {"effort": settings.OPENAI_EFFORT or "medium"},
        "max_output_tokens": 16000,
        "store": False,
    }
    async with httpx.AsyncClient(timeout=TIME_BUDGET) as client:
        res = await client.post("https://api.openai.com/v1/responses", json=body,
                                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"})
    if res.status_code != 200:
        raise RuntimeError(f"OpenAI {res.status_code}: {res.text[:300]}")
    data = res.json()
    if data.get("status") == "incomplete":
        raise RuntimeError(f"원고가 끝나지 않았습니다({(data.get('incomplete_details') or {}).get('reason', '이유 없음')}).")
    u = data.get("usage") or {}
    searches = sum(1 for o in data.get("output") or [] if o.get("type") == "web_search_call")
    price = OPENAI_PRICE.get(body["model"])
    if price:
        cached = (u.get("input_tokens_details") or {}).get("cached_tokens", 0)
        cost = ((u.get("input_tokens", 0) - cached) * price[0] + cached * price[2] + u.get("output_tokens", 0) * price[1]) / 1e6 + searches * 0.01
        print(f"OpenAI {body['model']}: 입력 {u.get('input_tokens', 0)} · 출력 {u.get('output_tokens', 0)} 토큰 · 검색 {searches}번 · 약 ${cost:.3f}")
    parts = openai_parts(data)
    if not parts:
        raise RuntimeError("OpenAI 가 원고를 주지 않았습니다.")
    return parts


async def ask_model(settings: Settings, keyword: str, recent_titles: list[str]) -> list[dict]:
    """OPENAI_API_KEY 가 있으면 OpenAI, 없으면 Claude."""
    if settings.OPENAI_API_KEY:
        return await ask_openai(settings, keyword, recent_titles)
    return await ask_claude(settings, keyword, recent_titles)


# ---------------------------------------------------------------- 원고 정리

def _slug(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)[:80].strip("-")
    return s if len(s) >= 3 and SLUG_RE.match(s) and s != "page" else ""


CITE = re.compile("\x00(\\d+)\x00")          # 인용이 붙은 조각 뒤에 끼워 두는 표시(본문에는 남지 않는다)
SENTENCE_END = re.compile("(?<=[.!?])((?:\x00\\d+\x00)*)(\\s+)")


def _has_number(s: str) -> bool:
    return bool(re.search(r"\d", CITE.sub("", s)))


def _links(chunk: str, sources: list[tuple[str, str]]) -> str:
    seen = []
    for n in CITE.findall(chunk):
        if int(n) not in seen:
            seen.append(int(n))
    return " ".join(f"[출처: {sources[n][1].replace(']', ')')}]({sources[n][0]})" for n in seen)


def _finish(body: str, sources: list[tuple[str, str]]) -> str:
    """문장마다: 숫자가 있는데 공식 출처 인용이 없으면 표시를 붙인다. 출처 링크는 문단(목록은 줄) 끝에 모아 단다."""
    out = []
    for para in body.split("\n\n"):
        p = para.strip()
        if not p or p.startswith("#"):
            out.append(CITE.sub("", para))
            continue
        if p.startswith("|"):                                   # 표: 표 아래에 출처나 확인 안내
            links = _links(para, sources)
            plain = CITE.sub("", para).rstrip()
            if links:
                plain += f"\n\n출처: {links}"
            elif _has_number(para) and UNVERIFIED_MARK not in para:
                plain += f"\n\n{UNVERIFIED_MARK} 표의 숫자를 공식 자료로 확인하세요."
            out.append(plain)
            continue
        lines = para.split("\n")
        if all(re.match(r"\s*(\d+\.|[-*])\s", ln) for ln in lines if ln.strip()):   # 목록: 줄마다
            done = []
            for ln in lines:
                links = _links(ln, sources)
                text = CITE.sub("", ln).rstrip()
                if links:
                    text += f" {links}"
                elif _has_number(re.sub(r"^\s*\d+\.\s", "", ln)) and UNVERIFIED_MARK not in ln:
                    text += f" {UNVERIFIED_MARK}"
                done.append(text)
            out.append("\n".join(done))
            continue
        pieces = SENTENCE_END.split(para)                       # [문장, 표시들, 빈칸, 문장, ...]
        text = ""
        for i in range(0, len(pieces), 3):
            sent = pieces[i] + ((pieces[i + 1] or "") if i + 1 < len(pieces) else "")
            gap = pieces[i + 2] if i + 2 < len(pieces) else ""
            if _has_number(sent) and not CITE.search(sent) and UNVERIFIED_MARK not in sent:
                sent = sent.rstrip() + f" {UNVERIFIED_MARK}"
            text += sent + gap
        links = _links(text, sources)
        text = CITE.sub("", text).rstrip()
        out.append(text + (f" {links}" if links else ""))
    return "\n\n".join(out)


def assemble(parts: list[dict], today: str) -> dict:
    """Claude 응답 조각을 글 한 편(제목·설명·주소·본문)으로 만든다."""
    start = next((i for i, p in enumerate(parts) if "제목:" in p["text"]), None)
    if start is None:
        raise RuntimeError("원고 형식이 맞지 않습니다(제목 줄이 없음).")
    parts = [dict(p) for p in parts[start:]]
    parts[0]["text"] = parts[0]["text"][parts[0]["text"].index("제목:"):]

    sources: list[tuple[str, str]] = []                         # (주소, 제목). 공식 누리집만
    text = ""
    for p in parts:
        text += p["text"].replace("\x00", "")
        for c in p.get("citations") or []:
            if not is_official(c["url"]):
                continue
            urls = [u for u, _ in sources]
            if c["url"] not in urls:
                sources.append((c["url"], c.get("title") or "공식 자료"))
                urls.append(c["url"])
            text += f"\x00{urls.index(c['url'])}\x00"

    head, sep, body = text.partition("\n---")
    if not sep:
        raise RuntimeError("원고 형식이 맞지 않습니다(--- 줄이 없음).")
    meta = {}
    for line in CITE.sub("", head).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    title = meta.get("제목", "")[:200]
    if not title:
        raise RuntimeError("원고에 제목이 없습니다.")
    body = re.sub(r"^\s*#\s[^\n]*\n", "", body.lstrip("\n-").lstrip("\n"))   # 혹시 쓴 '# 제목' 줄은 뺀다
    body = _finish(body.strip(), sources)

    listing = "\n".join(f"- [{t.replace(']', ')')}]({u})" for u, t in sources) or f"- 확인한 공식 자료가 없습니다. {UNVERIFIED_MARK}"
    body += (f"\n\n## 확인한 자료\n\n{listing}\n\n자료 확인일: {today}. 금액·조건·일정은 바뀔 수 있으니 신청 전에 해당 기관 누리집에서 다시 확인하세요.")
    return {"title": title, "description": meta.get("설명", "")[:300], "slug": _slug(meta.get("주소", "")),
            "body_md": body, "unverified": body.count(UNVERIFIED_MARK), "sources": len(sources)}


def _free_slug(store, slug: str) -> str:
    def taken(s):
        try:
            store.get_guide(s)
            return True
        except NotFound:
            return False
    n, cand = 2, slug
    while taken(cand):
        cand = f"{slug}-{n}"
        n += 1
    return cand


async def write_one(store, settings: Settings) -> dict:
    site = settings.KEYWORD_SITE or "jobmatch"
    store.release_stale_claims(site, STALE_MINUTES)
    # 시드 돌려 쓰기: 점수 순으로만 고르면 입찰가 높은 시드(예: 조리기능사)의 비슷한 글이 며칠 연속 나온다
    kw = store.claim_keyword(site, avoid_seeds=store.recent_written_seeds(site, ROTATE_LAST))
    if not kw:
        return {"written": False, "reason": "대기 중인 키워드가 없습니다."}
    keyword = kw["keyword"]
    try:
        recent = [g["title"] for g in store.list_guides()]
        today = _today()
        draft = assemble(await ask_model(settings, keyword, recent), today)
        slug = _free_slug(store, draft["slug"] or f"guide-{today}")
        store.create_guide({
            "slug": slug, "title": draft["title"], "description": draft["description"], "body_md": draft["body_md"],
            "status": "review", "published": None, "updated": None, "sort_order": 99,
            "cta_label": "내 조건으로 찾기", "cta_url": "/#search",
        })
    except Exception as e:
        attempts = int(kw.get("attempts") or 0) + 1
        store.set_keyword_status(site, keyword, "제외" if attempts >= MAX_ATTEMPTS else "대기", attempts=attempts)
        store.set_setting("last_autowrite_error", f"{datetime.now(KST).isoformat(timespec='seconds')} {keyword}: {str(e)[:300]}")
        raise
    store.set_keyword_status(site, keyword, "발행됨", post_id=slug)
    # 띄어쓰기·낱말 순서만 다른 키워드("ai 국비 지원" / "국비지원 ai")로 거의 같은 글을 또 쓰지 않게 뺀다
    same = [k["keyword"] for k in store.list_keywords(site, "대기") if same_words(k["keyword"], keyword)]
    for other in same:
        store.set_keyword_status(site, other, "제외")
    return {"written": True, "keyword": keyword, "slug": slug, "title": draft["title"], "status": "review",
            "unverified": draft["unverified"], "sources": draft["sources"], "dropped_same_words": same}


def same_words(a: str, b: str) -> bool:
    """띄어쓰기와 순서를 무시하면 같은 글자로 된 키워드인가."""
    def key(s: str) -> str:
        return "".join(sorted(s.lower().replace(" ", "")))
    return key(a) == key(b)
