"""자동 글 작성 시험. Claude 는 부르지 않고, 응답 모양(글 조각 + 출처)을 흉내 낸다."""
import asyncio

import pytest

from app import autowrite
from app.store import MemoryStore
from tests.conftest import make_settings

MARK = autowrite.UNVERIFIED_MARK
SRC = {"url": "https://www.work24.go.kr/ei/benefit", "title": "고용24 구직급여 안내"}

DRAFT_HEAD = "제목: 실업급여 조건, 50대가 먼저 확인할 세 가지\n설명: 고용24 안내를 바탕으로 실업급여(구직급여) 조건을 정리했습니다.\n주소: unemployment-benefit-conditions\n---\n"


def blocks(*parts):
    """(글, [출처…]) 묶음을 Claude 응답의 text 블록 모양으로."""
    return [{"type": "text", "text": t, "citations": c} for t, c in parts]


def settings(**over):
    return make_settings(ANTHROPIC_API_KEY="k", **over)


def waiting(store, *names):
    store.upsert_keywords("jobmatch", [{"keyword": n, "avg_monthly_searches": 1000 * (i + 1), "competition": "LOW",
                                        "bid_low": 0, "bid_high": 100 * (i + 1), "score": float(i + 1), "seed": "s"}
                                       for i, n in enumerate(names)])


def test_cited_sentences_get_a_source_link_and_uncited_facts_get_marked():
    parts = blocks(
        (DRAFT_HEAD + "## 받을 수 있는 사람\n\n", []),
        ("이직 전 18개월 동안 피보험 단위기간이 180일 이상이어야 합니다.", [SRC]),
        ("\n\n하루 상한액은 6만 6천 원이라는 말이 많습니다.\n\n먼저 내 이력을 확인해 보세요.\n", []),
    )
    draft = autowrite.assemble(parts, today="2026-12-03")
    assert draft["title"] == "실업급여 조건, 50대가 먼저 확인할 세 가지"
    assert draft["slug"] == "unemployment-benefit-conditions"
    body = draft["body_md"]
    assert "180일 이상이어야 합니다. [출처: 고용24 구직급여 안내](https://www.work24.go.kr/ei/benefit)" in body
    assert f"6만 6천 원이라는 말이 많습니다. {MARK}" in body          # 숫자가 있는데 출처가 없으면 표시
    assert "먼저 내 이력을 확인해 보세요.\n" in body and f"확인해 보세요. {MARK}" not in body   # 숫자 없는 문장은 그대로
    assert "## 확인한 자료" in body and "2026-12-03" in body and SRC["url"] in body
    assert draft["unverified"] == 1


def test_sources_outside_official_sites_are_not_used_as_proof():
    parts = blocks((DRAFT_HEAD, []), ("상한액은 하루 6만 6천 원입니다.", [{"url": "https://blog.example.com/a", "title": "개인 블로그"}]))
    body = autowrite.assemble(parts, today="2026-12-03")["body_md"]
    assert "blog.example.com" not in body and MARK in body


def test_write_one_saves_a_review_draft_and_links_the_keyword(monkeypatch):
    store = MemoryStore()
    waiting(store, "중장년 일자리", "실업급여 조건")       # 점수 높은 쪽: 실업급여 조건
    seen = {}

    async def fake_ask(settings, keyword, recent_titles):
        seen["keyword"] = keyword
        seen["status_while_writing"] = {r["keyword"]: r["status"] for r in store.list_keywords("jobmatch")}[keyword]
        return blocks((DRAFT_HEAD, []), ("피보험 단위기간이 180일 이상이어야 합니다.", [SRC]))

    monkeypatch.setattr(autowrite, "ask_claude", fake_ask)
    result = asyncio.run(autowrite.write_one(store, settings()))
    assert seen == {"keyword": "실업급여 조건", "status_while_writing": "작성중"}
    g = store.get_guide("unemployment-benefit-conditions")
    assert g["status"] == "review" and g["published"] is None
    q = {r["keyword"]: r for r in store.list_keywords("jobmatch")}
    assert q["실업급여 조건"]["status"] == "발행됨" and q["실업급여 조건"]["post_id"] == g["slug"]
    assert q["중장년 일자리"]["status"] == "대기"
    assert result["slug"] == g["slug"] and result["status"] == "review"


def test_slug_that_is_taken_gets_a_number():
    store = MemoryStore()
    store.create_guide({"slug": "unemployment-benefit-conditions", "title": "기존 글", "status": "published"})
    waiting(store, "실업급여 조건")

    async def fake_ask(*a):
        return blocks((DRAFT_HEAD, []), ("본문입니다.", []))

    autowrite.ask_claude, old = fake_ask, autowrite.ask_claude
    try:
        result = asyncio.run(autowrite.write_one(store, settings()))
    finally:
        autowrite.ask_claude = old
    assert result["slug"] == "unemployment-benefit-conditions-2"
    assert store.get_guide("unemployment-benefit-conditions")["title"] == "기존 글"   # 기존 글은 그대로


def test_failure_puts_the_keyword_back_and_gives_up_after_two_tries(monkeypatch):
    store = MemoryStore()
    waiting(store, "실업급여 조건")

    async def broken(*a):
        raise RuntimeError("API 오류")

    monkeypatch.setattr(autowrite, "ask_claude", broken)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            asyncio.run(autowrite.write_one(store, settings()))
    assert store.list_keywords("jobmatch")[0]["status"] == "제외"
    assert store.list_guides() == []


def test_nothing_waiting_means_nothing_written(monkeypatch):
    async def never(*a):
        raise AssertionError("부르면 안 됨")

    monkeypatch.setattr(autowrite, "ask_claude", never)
    assert asyncio.run(autowrite.write_one(MemoryStore(), settings())) == {"written": False, "reason": "대기 중인 키워드가 없습니다."}


def test_a_keyword_stuck_in_writing_goes_back_to_waiting():
    store = MemoryStore()
    waiting(store, "실업급여 조건")
    store.claim_keyword("jobmatch")
    store.release_stale_claims("jobmatch", minutes=0)
    assert store.list_keywords("jobmatch")[0]["status"] == "대기"


def test_same_words_in_another_order_are_not_written_twice(monkeypatch):
    store = MemoryStore()
    waiting(store, "국비 지원 교육", "국비지원 ai", "ai 국비 지원")      # 마지막이 점수 1위

    async def fake_ask(*a):
        return blocks((DRAFT_HEAD, []), ("본문입니다.", []))

    monkeypatch.setattr(autowrite, "ask_claude", fake_ask)
    asyncio.run(autowrite.write_one(store, settings()))
    q = {r["keyword"]: r["status"] for r in store.list_keywords("jobmatch")}
    assert q == {"ai 국비 지원": "발행됨", "국비지원 ai": "제외", "국비 지원 교육": "대기"}


def test_fragment_citations_put_links_at_the_paragraph_end_and_marks_on_uncited_sentences():
    q = {"url": "https://www.q-net.or.kr/crf005.do?jmCd=7910", "title": "큐넷 한식조리기능사"}
    parts = blocks(
        (DRAFT_HEAD + "응시료는 ", []),
        ("필기 14,500원, 실기 26,900원", [q]),
        ("입니다. 시행 기관은 ", []),
        ("한국산업인력공단", [q]),
        ("입니다. 합격률은 40% 안팎이라고들 합니다. 학원은 집 가까운 곳이 좋습니다.\n", []),
    )
    body = autowrite.assemble(parts, today="2026-12-03")["body_md"]
    first = body.split("\n\n")[0]
    assert first.startswith("응시료는 필기 14,500원, 실기 26,900원입니다. 시행 기관은 한국산업인력공단입니다.")
    assert f"합격률은 40% 안팎이라고들 합니다. {MARK}" in first
    assert f"좋습니다. {MARK}" not in first
    assert first.endswith(f"[출처: 큐넷 한식조리기능사]({q['url']})")
    assert first.count(q["url"]) == 1


def test_ask_claude_uses_the_search_tools_that_return_citations():
    import inspect
    src = inspect.getsource(autowrite.ask_claude)
    assert "web_search_20250305" in src and "20260209" not in src


def kw_row(name, score, seed):
    return {"keyword": name, "avg_monthly_searches": 1000, "competition": "LOW", "bid_low": 0, "bid_high": 100,
            "score": float(score), "seed": seed}


def test_seed_rotation_skips_seeds_of_the_last_three_posts(monkeypatch):
    store = MemoryStore()
    store.upsert_keywords("jobmatch", [kw_row("조리 기능사", 90, "조리기능사"), kw_row("일식 조리 기능사", 80, "조리기능사"),
                                       kw_row("실업급여 조건", 50, "실업급여"), kw_row("지게차 학원", 40, "지게차"),
                                       kw_row("경비원 채용", 30, "경비원"), kw_row("국비 지원", 20, "국비")])
    written = []

    async def fake_ask(settings, keyword, recent):
        written.append(keyword)
        return blocks((DRAFT_HEAD.replace("unemployment-benefit-conditions", f"post-{len(written)}"), []), ("본문입니다.", []))

    monkeypatch.setattr(autowrite, "ask_claude", fake_ask)
    for _ in range(5):
        asyncio.run(autowrite.write_one(store, settings()))
    # 조리 → 실업급여 → 지게차 → 경비원 → (최근 3편: 실업급여·지게차·경비원) 조리 다시 가능
    assert written == ["조리 기능사", "실업급여 조건", "지게차 학원", "경비원 채용", "일식 조리 기능사"]


def test_rotation_falls_back_to_the_top_keyword_when_only_recent_seeds_are_waiting(monkeypatch):
    store = MemoryStore()
    store.upsert_keywords("jobmatch", [kw_row("조리 기능사", 90, "조리기능사"), kw_row("일식 조리 기능사", 80, "조리기능사")])
    written = []

    async def fake_ask(settings, keyword, recent):
        written.append(keyword)
        return blocks((DRAFT_HEAD.replace("unemployment-benefit-conditions", f"post-{len(written)}"), []), ("본문입니다.", []))

    monkeypatch.setattr(autowrite, "ask_claude", fake_ask)
    asyncio.run(autowrite.write_one(store, settings()))
    asyncio.run(autowrite.write_one(store, settings()))
    assert written == ["조리 기능사", "일식 조리 기능사"]      # 멈추지 않는다


def test_openai_citations_become_parts_that_assemble_with_source_links():
    text = DRAFT_HEAD + "## 받을 수 있는 사람\n\n이직 전 18개월 동안 피보험 단위기간이 180일 이상이어야 합니다. 하루 상한액은 6만 6천 원입니다.\n"
    cited = "이직 전 18개월 동안 피보험 단위기간이 180일 이상이어야 합니다."
    end = text.index(cited) + len(cited)
    data = {"output": [
        {"type": "web_search_call", "status": "completed"},
        {"type": "message", "content": [{"type": "output_text", "text": text, "annotations": [
            {"type": "url_citation", "start_index": text.index(cited), "end_index": end, "url": SRC["url"], "title": SRC["title"]}]}]},
    ]}
    parts = autowrite.openai_parts(data)
    assert "".join(p["text"] for p in parts) == text
    assert parts[0]["citations"] == [SRC] and parts[0]["text"].endswith(cited)
    body = autowrite.assemble(parts, today="2026-12-19")["body_md"]
    assert f"[출처: {SRC['title']}]({SRC['url']})" in body
    assert f"6만 6천 원입니다. {MARK}" in body


def test_write_one_uses_openai_when_its_key_is_set(monkeypatch):
    called = {}

    async def fake_openai(s, keyword, recent):
        called["openai"] = keyword
        return blocks((DRAFT_HEAD + "본문입니다.\n", []))

    async def never(*a):
        raise AssertionError("Claude 를 부르면 안 됩니다")

    monkeypatch.setattr(autowrite, "ask_openai", fake_openai)
    monkeypatch.setattr(autowrite, "ask_claude", never)
    store = MemoryStore()
    waiting(store, "실업급여 조건")
    out = asyncio.run(autowrite.write_one(store, make_settings(OPENAI_API_KEY="o")))
    assert out["written"] and called["openai"] == "실업급여 조건"
