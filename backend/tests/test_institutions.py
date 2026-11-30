"""새일센터·폴리텍: 공식 화면 파서(실제 화면 조각, 2026-11-30)와 시·도별 선택."""
from app import institutions as inst
from app.build_institutions import (parse_campus_footer, parse_course_campuses, parse_edu_page,
                                    parse_saeil_page, sido_of, sigungu_of)

SAEIL_ROW = """<table><tbody>
<tr>
  <td class="mhide">159</td>
  <td class="alignL">강동새일센터</td>
  <td>02-475-0108</td>
  <td class="alignL">서울특별시 강동구 양재대로 1458 (길동) 길동빌딩 5층, 6층 (길동)</td>
  <td><span class="mark1">인</span> <span class="mark2">사</span> <span class="mark5">직</span></td>
  <td class="alignL">
    <!-- <a href="https://old.example" target="_blank" class="iconHome" title="x"><span class="hd">메뉴열기</span></a> -->
    <a href="https://gd.seoulwomanup.or.kr" target="_blank" class="iconHome" title="강동새일센터 홈페이지가기"><span class="hd">메뉴열기</span></a>
  </td>
</tr>
<tr>
  <td class="mhide">3</td><td class="alignL">광산새일센터</td><td>062-960-3999</td>
  <td class="alignL">전남광주통합특별시 광산구 임방울대로 328 (수완동) 4층</td><td></td><td class="alignL"></td>
</tr>
</tbody></table>"""


def test_parse_saeil_page():
    rows = parse_saeil_page(SAEIL_ROW)
    assert rows[0] == {
        "name": "강동새일센터", "phone": "02-475-0108",
        "address": "서울특별시 강동구 양재대로 1458 (길동) 길동빌딩 5층, 6층 (길동)",
        "sido": "서울", "sigungu": "강동구", "services": ["새일여성인턴", "경력이음", "직업교육훈련"],
        "url": "https://gd.seoulwomanup.or.kr",          # 주석 속 옛 주소가 아니라 살아 있는 링크
    }
    assert rows[1]["sido"] == "광주" and rows[1]["url"] is None


def test_sido_of_merged_gwangju_jeonnam():
    # 2026 통합 주소: 구(區)는 광주, 시·군은 전남
    assert sido_of("전남광주통합특별시 북구 하서로 85") == "광주"
    assert sido_of("전남광주통합특별시 무안군 청계면 영산로 1854-16") == "전남"
    assert sido_of("경남 진주시 모덕로 299") == "경남"
    assert sido_of("강원도 강릉시 남산초교길 121") == "강원"
    assert sigungu_of("세종특별자치시 새롬로 14") is None


def test_parse_campus_footer():
    page = "<footer><p>[04392] 서울특별시 용산구 보광로 73</p> <p>TEL 02-2001-4000 (보이는 ARS 1588-2282)</p></footer>"
    assert parse_campus_footer(page) == ("서울특별시 용산구 보광로 73", "02-2001-4000")
    assert parse_campus_footer("<footer>주소 없음</footer>") is None


def test_parse_course_campuses_skips_commented():
    page = """<!--모집요강 리스트 하드코딩영역-->
    <ul><!--
      <li><a href="https://old/101" class="guide_imgbox"><p>예전캠퍼스</p></a></li>
    -->
      <li><a href="https://www.kopo.ac.kr/jungsu/content.do?menu=8838" class="guide_imgbox" title="바로가기">
        <p>서울정수캠퍼스</p></a></li>
    </ul><!--//모집요강 리스트 하드코딩영역-->"""
    assert parse_course_campuses(page) == {"서울정수캠퍼스": "https://www.kopo.ac.kr/jungsu/content.do?menu=8838"}


def test_parse_edu_page():
    page = """<table class="tableList"><tbody><tr>
      <td>799</td><td>전기,전자</td><td>생성형 AI 기반 디지털 비즈니스 기획자 양성과정</td><td>15</td>
      <td>26/10/01 ~ 10/25</td><td>26/10/26 ~ 12/24</td><td>대구달서새일센터</td><td>신청마감</td>
    </tr></tbody></table>"""
    assert parse_edu_page(page) == [{"field": "전기,전자", "title": "생성형 AI 기반 디지털 비즈니스 기획자 양성과정",
                                     "apply_year": 2026, "apply_month": 10, "center": "대구달서새일센터", "status": "신청마감"}]


# ------------------------------------------------------------------ 선택(저장된 data/institutions.json 사용)
def test_saeil_centers_only_that_sido():
    d = inst.saeil_centers("세종")
    assert d["count"] == len(d["items"]) >= 1
    assert all(c["sido"] == "세종" for c in d["items"])
    assert d["items"][0]["map_url"].startswith("https://map.naver.com/p/search/")
    assert d["phone"] == "1544-1199"


def test_polytech_local_and_near():
    seoul = inst.polytech("서울")
    assert seoul["items"] and seoul["near"] == []
    assert all(i["sido"] == "서울" and i["courses"] for i in seoul["items"])
    # 시·도에 중장년 과정 캠퍼스가 없으면 가까운 시·도
    sejong = inst.polytech("세종")
    assert sejong["near"] == ["대전", "충남", "충북"]
    assert sejong["items"] and all(i["sido"] in sejong["near"] for i in sejong["items"])
    gyeongnam = inst.polytech("경남")
    assert gyeongnam["near"] == ["부산", "울산"] and gyeongnam["local_other"]   # 경남 캠퍼스는 있지만 중장년 과정 없음


def test_every_sido_has_something():
    from app.codes import SIDO
    for s in SIDO:
        assert inst.polytech(s)["items"], s
        assert inst.saeil_centers(s)["count"], s


def test_free_training_lead_and_fields():
    care = inst.free_training("대구", "요양·돌봄")
    assert care["lead"] == "saeil"
    assert [f["name"] for f in care["saeil"]["fields"]] == ["사회,복지", "보건의료"]
    assert inst.free_training("대구", "전기·설비·시설관리")["lead"] == "polytech"
    e = care["saeil"]
    assert e["national"] > 0 and 0 <= e["early_share"] <= 100 and len(e["peak_months"]) == 2
