"""데이터 출처별 '마지막으로 원본 API에서 받아 온 시각'을 기억한다.

각 클라이언트가 캐시를 거치지 않고 실제로 받아 왔을 때 mark(이름)을 부른다(메모리에만 적는다).
GET /api/status 가 sync(저장소)로 DB 의 기록과 합친 뒤 보여 준다.
Vercel 에서는 서버가 여러 대로 나뉘어 켜졌다 꺼지므로, 메모리만 보면 '이 서버가 받은 적 없는 자료'가
'아직 안 받음'으로 보인다. 그래서 합친 기록을 settings 표(key='freshness')에 둔다.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

SETTING_KEY = "freshness"

# 이름 → (화면 이름, 제공 기관, 다시 받는 주기 설명)
SOURCES = {
    "training": ("국비 교육 과정", "고용24", "30분마다"),
    "qnet_schedule": ("자격증 시험 일정·응시료", "한국산업인력공단 Q-Net", "6시간마다"),
    "qnet_venues": ("시험장", "한국산업인력공단 Q-Net", "6시간마다"),
    "qnet_list": ("자격증 종목 목록", "한국산업인력공단 Q-Net", "6시간마다"),
    "events": ("채용행사·현장면접", "고용24", "30분마다"),
    "senior_jobs": ("중장년 채용공고", "한국노인인력개발원", "1시간마다"),
    "agencies": ("노인일자리 기관", "한국노인인력개발원", "하루마다"),
}

# 다시 받는 주기(분). 캐시 시간과 같다. 이보다 오래되면 화면에 '오래됨'으로 표시.
TTL_MIN = {"training": 30, "qnet_schedule": 360, "qnet_venues": 360, "qnet_list": 360,
           "events": 30, "senior_jobs": 60, "agencies": 1440}

_last: dict[str, datetime] = {}
_note: dict[str, str] = {}


def mark(name: str) -> None:
    _last[name] = datetime.now(timezone.utc)


def last(name: str) -> datetime | None:
    return _last.get(name)


def set_note(name: str, text: str | None) -> None:
    """받아 온 데이터 자체에 대한 짧은 설명(예: 가장 최근 공고 등록일)."""
    if text:
        _note[name] = text
    else:
        _note.pop(name, None)


def note(name: str) -> str | None:
    return _note.get(name)


def sync(store) -> None:
    """저장소의 기록과 메모리의 기록을 합친다: 시각은 더 새로운 쪽, 설명은 이 서버가 아는 것이 먼저.

    이 서버가 더 새로운 것을 알고 있을 때만 저장소에 다시 적는다. 저장소가 없으면 아무것도 하지 않는다.
    """
    if store is None:
        return
    raw = store.get_setting(SETTING_KEY)
    saved = json.loads(raw) if raw else {}
    saved_last = {k: datetime.fromisoformat(v) for k, v in (saved.get("last") or {}).items() if k in SOURCES}
    saved_note = {k: v for k, v in (saved.get("note") or {}).items() if k in SOURCES and v}

    changed = False
    for name, t in list(_last.items()):
        if name not in saved_last or t > saved_last[name]:
            changed = True
    for name, t in saved_last.items():
        if name not in _last or t > _last[name]:
            _last[name] = t
    for name, text in _note.items():
        if saved_note.get(name) != text:
            changed = True
    for name, text in saved_note.items():
        _note.setdefault(name, text)

    if changed:
        store.set_setting(SETTING_KEY, json.dumps({
            "last": {k: v.isoformat(timespec="seconds") for k, v in _last.items()},
            "note": dict(_note),
        }, ensure_ascii=False))


def reset() -> None:   # 테스트용
    _last.clear()
    _note.clear()
