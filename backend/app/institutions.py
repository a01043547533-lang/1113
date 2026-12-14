"""여성경력온센터(옛 여성새로일하기센터·새일센터)·한국폴리텍대학: 시·도와 관심 분야에 맞춰 골라 준다.

목록은 data/institutions.json (python -m app.build_institutions 로 공식 누리집에서 받아 둠).
안내 문구의 사실(대상·지원 내용·대표 전화)은 2026-11-30 각 공식 누리집에서 확인했다.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

DATA = Path(__file__).resolve().parent / "data" / "institutions.json"

# 시·도에 중장년 과정을 운영하는 캠퍼스가 없을 때 보여 줄 가까운 시·도(기숙사가 있어 다른 시·도도 다닐 수 있다)
POLY_NEAR = {"세종": ["대전", "충남", "충북"], "경남": ["부산", "울산"]}

# 관심 분야 → 새일센터 교육직종(직업교육훈련 신청 화면의 분류 이름 그대로)
SAEIL_FIELDS = {
    "조리·제과제빵": ["이미용,숙박,음식"],
    "미용": ["이미용,숙박,음식"],
    "요양·돌봄": ["사회,복지", "보건의료"],
    "경비·청소": ["경비,청소,가사도우미"],
    "사무·부동산·상담": ["사무,회계,관리"],
    "용접·기계·자동차": ["제조,생산", "건설,기계,화학,운송"],
    "건축·인테리어": ["건설,기계,화학,운송"],
    "운전·중장비": ["건설,기계,화학,운송"],
}
# 폴리텍 중장년 과정 학과는 전기·설비·자동차·용접처럼 기술 분야가 중심 → 이 분야면 폴리텍을 먼저 보여 준다
POLY_FIRST = {"전기·설비·시설관리", "용접·기계·자동차", "건축·인테리어", "운전·중장비", "조경·농업·산림"}

SAEIL_HOME = "https://saeil.mogef.go.kr"
SAEIL_EDU = "https://saeil.mogef.go.kr/hom/edu/edulist.do"
SAEIL_FIND = "https://saeil.mogef.go.kr/hom/info/search.do"
POLY_LONG = "https://www.kopo.ac.kr/content.do?menu=8771"


@lru_cache
def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _map(name: str) -> str:
    return f"https://map.naver.com/p/search/{quote(name)}"


def saeil_centers(sido: str) -> dict:
    d = load()
    # 2026-12-01 새일센터 → 여성경력온센터로 이름이 바뀌었다. 지도 검색이 새 이름을 아직 모를 수 있어 옛 이름(former_name)이 있으면 그것으로 찾는다.
    items = [{**c, "map_url": _map(c.get("former_name") or c["name"])} for c in d["saeil"] if c["sido"] == sido]
    return {"count": len(items), "items": items, "built": d["built"],
            "links": {"home": SAEIL_HOME, "find": SAEIL_FIND, "edu": SAEIL_EDU}, "phone": "1544-1199"}


def _poly_item(c: dict) -> dict:
    courses = [k for k in ("long", "intensive", "women") if k in c]
    return {"name": c["name"], "sido": c["sido"], "address": c["address"], "phone": c["phone"], "url": c["url"],
            "courses": {k: c[k] for k in courses}, "map_url": _map(f"한국폴리텍대학 {c['name']}")}


def polytech(sido: str) -> dict:
    """중장년특화(장기)·중장년특화(집중)·여성재취업 과정이 있는 캠퍼스. 시·도에 없으면 가까운 시·도."""
    d = load()
    has_course = lambda c: any(k in c for k in ("long", "intensive", "women"))  # noqa: E731
    local = [c for c in d["polytech"] if c["sido"] == sido and has_course(c)]
    near: list[str] = []
    rows = local
    if not local:
        near = POLY_NEAR.get(sido, [])
        rows = [c for s in near for c in d["polytech"] if c["sido"] == s and has_course(c)]
    other = [c["name"] for c in d["polytech"] if c["sido"] == sido and not has_course(c)]
    return {"items": [_poly_item(c) for c in rows], "near": near, "local_other": other,
            "built": d["built"], "guide_url": POLY_LONG, "phone": "1588-2282"}


def saeil_edu(sido: str, preset: str) -> dict:
    """올해 이 시·도 새일센터에서 열린 직업교육 수(전체·고른 분야와 가까운 직종)와 신청 시작 달."""
    e = load()["saeil_edu"]
    local = e["by_sido"].get(sido, {})
    fields = SAEIL_FIELDS.get(preset, [])
    by_month = {int(k): v for k, v in e["by_month"].items()}
    peak = sorted(by_month, key=lambda m: -by_month[m])[:2]
    early = sum(v for m, v in by_month.items() if m <= 3)
    return {
        "year": e["year"], "national": e["courses"], "local": sum(local.values()),
        "fields": [{"name": f, "count": local.get(f, 0)} for f in fields],
        "peak_months": sorted(peak), "early_share": round(early / e["courses"] * 100) if e["courses"] else None,
        "url": SAEIL_EDU,
    }


def free_training(sido: str, preset: str) -> dict:
    return {"polytech": polytech(sido), "saeil": saeil_edu(sido, preset),
            "lead": "polytech" if preset in POLY_FIRST else "saeil"}
