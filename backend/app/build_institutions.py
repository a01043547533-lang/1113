"""여성새로일하기센터·한국폴리텍대학 목록 → data/institutions.json (미리 만들어 둠).

두 기관 모두 공개 API가 없어 공식 누리집 화면을 읽는다. 목록은 1년에 몇 번 바뀌는 정도라
요청마다 읽지 않고 파일로 저장해 두고, 바뀌면 다시 실행한다:

    cd backend && python -m app.build_institutions

- 새일센터: saeil.mogef.go.kr '새일센터찾기' 표(센터명·연락처·주소·제공서비스·홈페이지), 10곳씩 여러 쪽
- 폴리텍: www.kopo.ac.kr 전국 캠퍼스 목록 + 각 캠퍼스 첫 화면 바닥의 주소·전화,
  ipsi.kopo.ac.kr 모집요강의 중장년특화(장기)·중장년특화(집중)·여성재취업 과정 캠퍼스별 안내 링크
"""
from __future__ import annotations

import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

from app.codes import SIDO_ALIASES

OUT = Path(__file__).resolve().parent / "data" / "institutions.json"
UA = {"User-Agent": "Mozilla/5.0 (jobmatch50 data build)"}
SAEIL = "https://saeil.mogef.go.kr/hom/info/search.do"
KOPO = "https://www.kopo.ac.kr"
IPSI = "https://ipsi.kopo.ac.kr/poly/m_{}/content.do"
# 센터 표의 서비스 표시(색 동그라미 글자) → 이름. 표 위 범례에서 확인(2026-11-30, 2026-12-15 '새일여성인턴'이 '여성인턴'으로 바뀜)
SAEIL_MARK = {"1": "여성인턴", "2": "경력이음", "3": "집단상담", "4": "경력단절예방", "5": "직업교육훈련", "6": "창업"}
# 모집요강 탭: 메뉴 번호 → 과정
COURSES = {"118": "long", "134": "intensive", "119": "women"}
# 교육생을 받지 않는 기관(교직원 연수·연구·고등학교)
KOPO_SKIP = {"piver", "hrd", "dasom"}
# 공식 화면 주소에 시·군이 빠진 곳(같은 화면의 캠퍼스 이름으로 확인)
ADDR_FIX = {"suncheon": ("전남광주통합특별시 기적의도서관1길", "전남광주통합특별시 순천시 기적의도서관1길")}


def _text(fragment: str) -> str:
    fragment = re.sub(r"<!--.*?-->|<[^>]+>", " ", fragment, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(fragment)).strip()


def sido_of(address: str) -> str | None:
    """주소 첫 낱말 → 시·도. 2026년 광주·전남 통합 주소는 구(區)면 광주, 시·군이면 전남."""
    parts = address.split()
    if not parts:
        return None
    if parts[0] == "전남광주통합특별시" and len(parts) > 1:
        return "광주" if parts[1].endswith("구") else "전남"
    return SIDO_ALIASES.get(parts[0])


def sigungu_of(address: str) -> str | None:
    parts = address.split()
    return parts[1] if len(parts) > 1 and re.search(r"(시|군|구)$", parts[1]) else None


# ------------------------------------------------------------------ 새일센터
def parse_saeil_page(page_html: str) -> list[dict]:
    body = page_html[page_html.find("<tbody"):page_html.find("</tbody>")]
    out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", body, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 6:
            continue
        address = _text(tds[3])
        home = re.findall(r'<a href="([^"]+)"[^>]*class="iconHome"', re.sub(r"<!--.*?-->", "", tds[5], flags=re.S))
        out.append({
            "name": _text(tds[1]), "phone": _text(tds[2]), "address": address,
            "sido": sido_of(address), "sigungu": sigungu_of(address),
            "services": [SAEIL_MARK[m] for m in re.findall(r'class="mark(\d)"', tds[4]) if m in SAEIL_MARK],
            "url": home[0].strip() if home else None,     # 공식 표에 공백이 붙은 주소가 있다
        })
    return out


# 파이썬 TLS로는 접속이 안 돼(서버가 옛 암호 방식) 자동 확인이 안 되지만 브라우저·curl로 404를 확인한 주소(2026-11-30).
# 공식 표의 주소가 바뀌면 자연히 적용되지 않는다.
DEAD_HOMES_CHECKED = {"https://www.yongin.go.kr/job/womenJobCenter"}


def home_is_dead(client: httpx.Client, url: str) -> bool:
    """확실히 죽은 홈페이지만 True: 404·410, 또는 이동 응답인데 이동할 주소가 없음.
    접속 실패·5xx·차단(999 등)은 사람 브라우저로는 열릴 수 있어 살려 둔다."""
    if url in DEAD_HOMES_CHECKED:
        return True
    try:
        r = client.get(url, follow_redirects=True, timeout=20)
    except httpx.HTTPError:
        return False
    return r.status_code in (404, 410) or (300 <= r.status_code < 400 and not r.headers.get("location"))


def drop_dead_homes(client: httpx.Client, centers: list[dict]) -> list[str]:
    with ThreadPoolExecutor(12) as ex:
        dead = list(ex.map(lambda c: bool(c["url"]) and home_is_dead(client, c["url"]), centers))
    names = []
    for c, d in zip(centers, dead):
        if d:
            names.append(f"{c['name']} {c['url']}")
            c["url"] = None
    return names


def fetch_saeil(client: httpx.Client) -> list[dict]:
    first = client.post(SAEIL, data={"page": 1}).text
    last = max(map(int, re.findall(r"pageMove\((\d+)\)", first) or ["1"]))
    pages = [first] + [client.post(SAEIL, data={"page": p}).text for p in range(2, last + 1)]
    rows = {(r["name"], r["phone"]): r for p in pages for r in parse_saeil_page(p)}
    return sorted(rows.values(), key=lambda r: (r["sido"] or "", r["sigungu"] or "", r["name"]))


def parse_edu_page(page_html: str) -> list[dict]:
    """직업교육훈련 신청 표: 번호, 교육직종, 과정명, 인원, 신청기간, 교육기간, 새일센터명, 마감여부."""
    t = page_html[page_html.find('class="tableList"'):]
    body = t[t.find("<tbody"):t.find("</tbody>")]
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        tds = [_text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(tds) == 8:
            m = re.match(r"(\d\d)/(\d\d)/\d\d", tds[4])
            out.append({"field": tds[1], "title": tds[2], "apply_year": 2000 + int(m.group(1)) if m else None,
                        "apply_month": int(m.group(2)) if m else None, "center": tds[6], "status": tds[7]})
    return out


def edu_stats(client: httpx.Client, centers: list[dict]) -> dict:
    """올해 열린 새일센터 직업교육: 신청 시작 달, 시·도 × 교육직종 개수.

    실시간 목록을 화면에 붙이지 않는 이유: 연말·연초엔 '신청 가능' 과정이 0개인 때가 길다
    (2026-11-30 전국 0개). 대신 '언제, 어떤 분야가 열리는지'를 지난 1년 자료로 보여 준다.
    """
    url = "https://saeil.mogef.go.kr/hom/edu/edulist.do"
    first = client.post(url, data={"page": 1, "firstCall": "false"}).text
    last = max(map(int, re.findall(r"pageMove\((\d+)\)", first) or ["1"]))

    def one(p: int):
        return client.post(url, data={"page": p, "firstCall": "false"}).text
    with ThreadPoolExecutor(6) as ex:
        pages = [first] + list(ex.map(one, range(2, last + 1)))
    rows = [r for p in pages for r in parse_edu_page(p)]
    year = max((r["apply_year"] for r in rows if r["apply_year"]), default=None)
    rows = [r for r in rows if r["apply_year"] == year]
    where = {c["name"]: c["sido"] for c in centers}
    by_month: dict[int, int] = {}
    by_sido: dict[str, dict[str, int]] = {}
    for r in rows:
        by_month[r["apply_month"]] = by_month.get(r["apply_month"], 0) + 1
        s = where.get(r["center"])
        if s:
            d = by_sido.setdefault(s, {})
            d[r["field"]] = d.get(r["field"], 0) + 1
    return {"year": year, "courses": len(rows), "by_month": dict(sorted(by_month.items())),
            "by_sido": by_sido, "unmatched_centers": sorted({r["center"] for r in rows} - set(where))}


# ------------------------------------------------------------------ 폴리텍
def parse_campus_list(intro_html: str) -> dict[str, str]:
    """전국 캠퍼스 팝업: slug → 이름."""
    pairs = re.findall(r'<li><a href="/([a-z]+)/index.do" target="_blank" title="새창">([^<]+)</a></li>', intro_html)
    return {slug: name.strip() for slug, name in pairs if slug not in KOPO_SKIP}


def parse_campus_footer(page_html: str) -> tuple[str, str] | None:
    """캠퍼스 첫 화면 바닥: '[우편번호] 주소 TEL 전화'."""
    m = re.search(r"\[\d{5}\]\s*(.+?)\s*TEL\s*([\d-]+)", _text(re.sub(r"<script.*?</script>|<style.*?</style>", "", page_html, flags=re.S)))
    return (m.group(1).strip(), m.group(2)) if m else None


def parse_course_campuses(page_html: str) -> dict[str, str]:
    """모집요강 탭의 캠퍼스별 안내 링크(주석으로 숨긴 지난 항목 제외): 이름 → 주소."""
    a = page_html.find("모집요강 리스트 하드코딩영역")
    b = page_html.find("//모집요강 리스트 하드코딩영역")
    block = re.sub(r"<!--.*?-->", "", page_html[a + 20:b], flags=re.S)
    return {name.strip(): html.unescape(url) for url, name in re.findall(r'<a href="([^"]+)"[^>]*>\s*<p>([^<]+)</p>', block)}


def fetch_polytech(client: httpx.Client) -> list[dict]:
    names = parse_campus_list(client.get(f"{KOPO}/intro.do").text)
    courses = {kind: parse_course_campuses(client.get(IPSI.format(menu)).text) for menu, kind in COURSES.items()}

    def one(slug: str):
        return slug, client.get(f"{KOPO}/{slug}/index.do").text
    with ThreadPoolExecutor(8) as ex:
        pages = dict(ex.map(one, names))
    out = []
    for slug, name in names.items():
        foot = parse_campus_footer(pages[slug])
        if not foot:
            print(f"  ! {name}: 주소를 찾지 못해 뺌")
            continue
        address, phone = foot
        if slug in ADDR_FIX and address.startswith(ADDR_FIX[slug][0]):
            address = address.replace(*ADDR_FIX[slug], 1)
        item = {"name": name, "sido": sido_of(address), "sigungu": sigungu_of(address), "address": address,
                "phone": phone, "url": f"{KOPO}/{slug}/index.do"}
        for kind, by_name in courses.items():
            if name in by_name:
                item[kind] = by_name[name]
        out.append(item)
    return sorted(out, key=lambda r: (r["sido"] or "", r["name"]))


def main():
    with httpx.Client(headers=UA, timeout=30, follow_redirects=True) as client:
        saeil = fetch_saeil(client)
        print("  열리지 않는 새일센터 홈페이지(링크 숨김):", drop_dead_homes(client, saeil))
        edu = edu_stats(client, saeil)
        poly = fetch_polytech(client)
    for label, rows in (("새일센터", saeil), ("폴리텍", poly)):
        unknown = [r["name"] for r in rows if not r["sido"]]
        if unknown:
            raise SystemExit(f"{label}: 시·도를 알 수 없는 곳 {unknown} — sido_of() 확인")
    data = {"built": date.today().isoformat(), "saeil": saeil, "saeil_edu": edu, "polytech": poly}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"새일센터 직업교육 {edu['year']}년 {edu['courses']}개, 신청 시작 달 {edu['by_month']}, "
          f"센터 이름이 목록에 없는 과정의 센터 {edu['unmatched_centers']}")
    print(f"새일센터 {len(saeil)}곳, 폴리텍 {len(poly)}곳 "
          f"(중장년 장기 {sum('long' in p for p in poly)} · 집중 {sum('intensive' in p for p in poly)} · "
          f"여성재취업 {sum('women' in p for p in poly)}) → {OUT}")


if __name__ == "__main__":
    main()
