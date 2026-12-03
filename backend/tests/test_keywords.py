"""키워드 수집(Google Ads 키워드 플래너 REST → keyword_queue) 시험. 실제 구글에는 요청하지 않는다."""
import asyncio
import json
import math

import httpx
import pytest

from app import keywords
from app.store import MemoryStore
from tests.conftest import make_settings


def settings(**over):
    base = dict(GOOGLE_ADS_CLIENT_ID="cid", GOOGLE_ADS_CLIENT_SECRET="csecret", GOOGLE_ADS_REFRESH_TOKEN="rtoken",
                GOOGLE_ADS_API_VERSION="v26", GOOGLE_ADS_CUSTOMER_ID="682-406-9909")
    base.update(over)
    return make_settings(**base)


def idea(text, searches, low=100_000_000, high=900_000_000, comp="LOW"):
    # REST 응답은 int64 를 글자로 준다
    return {"text": text, "keywordIdeaMetrics": {"avgMonthlySearches": str(searches), "competition": comp,
                                                 "lowTopOfPageBidMicros": str(low), "highTopOfPageBidMicros": str(high)}}


class FakeGoogle:
    """토큰 발급과 generateKeywordIdeas 를 흉내 내고, 받은 요청을 적어 둔다."""

    def __init__(self, ideas_by_seed):
        self.ideas_by_seed = ideas_by_seed
        self.requests = []

    def __call__(self, request: httpx.Request):
        self.requests.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "at-123", "expires_in": 3599})
        body = json.loads(request.content)
        seed = body["keywordSeed"]["keywords"][0]
        return httpx.Response(200, json={"results": self.ideas_by_seed.get(seed, [])})


def run(coro):
    return asyncio.run(coro)


def collect(store, fake, **over):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
            return await keywords.collect(store, settings(**over), http=http)
    return run(go())


def test_score_is_top_bid_times_log_of_searches():
    assert keywords.score(1200, 999) == round(1200 * math.log(1000), 2)
    assert keywords.score(0, 5000) == 0


def test_rest_rows_are_parsed_from_micros_and_strings():
    rows = keywords.parse_ideas({"results": [idea("실업급여 조건", 12100, 450_000_000, 1_830_000_000, "HIGH")]}, "실업급여")
    assert rows == [{"keyword": "실업급여 조건", "avg_monthly_searches": 12100, "competition": "HIGH",
                     "bid_low": 450, "bid_high": 1830, "score": keywords.score(1830, 12100), "seed": "실업급여"}]


def test_request_matches_the_pc_script_conditions_and_sends_no_developer_token():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["실업급여"])
    fake = FakeGoogle({"실업급여": [idea("실업급여 조건", 500)]})
    collect(store, fake)
    token_req, ideas_req = fake.requests
    form = dict(x.split("=") for x in token_req.content.decode().split("&"))
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "rtoken"
    assert str(ideas_req.url) == "https://googleads.googleapis.com/v26/customers/6824069909:generateKeywordIdeas"
    assert ideas_req.headers["authorization"] == "Bearer at-123"
    assert "developer-token" not in ideas_req.headers
    body = json.loads(ideas_req.content)
    assert body["language"] == "languageConstants/1012"
    assert body["geoTargetConstants"] == ["geoTargetConstants/2410"]
    assert body["keywordPlanNetwork"] == "GOOGLE_SEARCH"


def test_api_version_comes_from_settings():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["실업급여"])
    fake = FakeGoogle({"실업급여": [idea("실업급여 조건", 500)]})
    collect(store, fake, GOOGLE_ADS_API_VERSION="v27")
    assert "/v27/customers/" in str(fake.requests[1].url)


def test_new_keywords_wait_or_are_excluded_and_existing_ones_only_get_new_numbers():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["실업급여"])
    store.upsert_keywords("jobmatch", [{"keyword": "실업급여 조건", "avg_monthly_searches": 10, "competition": "LOW",
                                        "bid_low": 1, "bid_high": 2, "score": 1.0, "seed": "옛 시드"}])
    store.set_keyword_status("jobmatch", "실업급여 조건", "발행됨", post_id="old-post")
    fake = FakeGoogle({"실업급여": [idea("실업급여 조건", 9000), idea("실업급여 신청", 800), idea("실업급여 드물게", 49)]})
    result = collect(store, fake)
    q = {r["keyword"]: r for r in store.list_keywords("jobmatch")}
    assert q["실업급여 신청"]["status"] == "대기"
    assert q["실업급여 드물게"]["status"] == "제외"
    assert q["실업급여 조건"]["status"] == "발행됨" and q["실업급여 조건"]["post_id"] == "old-post"
    assert q["실업급여 조건"]["avg_monthly_searches"] == 9000
    assert result["new"] == 2 and result["updated"] == 1


def test_seeds_are_read_from_the_table_and_inactive_ones_are_skipped():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["실업급여", "쓰지 않는 시드"])
    store.set_seed_active("jobmatch", "쓰지 않는 시드", False)
    fake = FakeGoogle({"실업급여": [idea("실업급여 조건", 500)]})
    collect(store, fake)
    seeds = [json.loads(r.content)["keywordSeed"]["keywords"][0] for r in fake.requests[1:]]
    assert seeds == ["실업급여"]


def test_default_seeds_are_put_in_only_once():
    store = MemoryStore()
    keywords.ensure_default_seeds(store, "jobmatch")
    assert len(store.list_seeds("jobmatch")) == len(keywords.DEFAULT_SEEDS)
    store.set_seed_active("jobmatch", keywords.DEFAULT_SEEDS[0], False)
    for s in store.list_seeds("jobmatch"):
        store.delete_seed("jobmatch", s["seed"])
    keywords.ensure_default_seeds(store, "jobmatch")      # 사람이 지운 시드가 되살아나지 않는다
    assert store.list_seeds("jobmatch") == []


def test_collection_is_skipped_when_twenty_keywords_are_waiting():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["실업급여"])
    store.upsert_keywords("jobmatch", [{"keyword": f"키워드 {i}", "avg_monthly_searches": 100, "competition": "LOW",
                                        "bid_low": 0, "bid_high": 0, "score": 0, "seed": "s"} for i in range(20)])
    fake = FakeGoogle({})
    result = collect(store, fake)
    assert result["skipped"] is True and result["waiting"] == 20
    assert fake.requests == []


def test_missing_google_settings_is_a_clear_error():
    store = MemoryStore()
    with pytest.raises(keywords.NotConfigured):
        collect(store, FakeGoogle({}), GOOGLE_ADS_REFRESH_TOKEN="")


def test_empty_version_or_customer_env_falls_back_to_defaults():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["실업급여"])
    fake = FakeGoogle({"실업급여": [idea("실업급여 조건", 500)]})
    collect(store, fake, GOOGLE_ADS_API_VERSION="", GOOGLE_ADS_CUSTOMER_ID="")
    assert str(fake.requests[1].url) == "https://googleads.googleapis.com/v26/customers/6824069909:generateKeywordIdeas"


def test_summary_top_list_only_shows_keywords_that_can_be_written():
    store = MemoryStore()
    store.add_seeds("jobmatch", ["국비"])
    fake = FakeGoogle({"국비": [idea("국비 지원 상담", 10, high=29_100_000_000), idea("국비 지원", 5400)]})
    result = collect(store, fake)
    assert [r["keyword"] for r in result["top"]] == ["국비 지원"]
