# 키워드 아이디어 + 월 검색량 + 상단 입찰가(원)를 뽑아 CSV 와 keyword_queue(Neon DB)에 저장한다. 내 PC 에서 손으로 돌릴 때 쓴다.
#
# 실행:   backend/.venv/Scripts/python.exe tools/keyword-api/keyword_ideas.py 시드1 시드2
#         시드를 안 주면 DB 의 keyword_seeds 표(켜진 것)를 쓴다.
#         --force     '대기'가 20개 이상이어도 수집한다
#         --csv-only  DB 에 넣지 않고 CSV 만 만든다(DATABASE_URL 이 없어도 된다)
#
# 자동 실행은 Vercel Cron(/api/cron/keywords, 매주 월요일 09시 KST)이 한다. 이 파일은 같은 수집 코드(backend/app/keywords.py)를 쓴다.
#
# 인증값(이 값들은 깃허브에 올리지 않는다: .gitignore):
#   GOOGLE_ADS_CLIENT_ID / GOOGLE_ADS_CLIENT_SECRET / GOOGLE_ADS_REFRESH_TOKEN 환경 변수, 없으면 같은 폴더의 google-ads.yaml
#   DATABASE_URL(Neon) 환경 변수, 없으면 backend/.env 또는 저장소 맨 위 .env
#   개발자 토큰은 2026-09-09 에 폐지되어 쓰지 않는다(google-ads.yaml 에 있어도 보내지 않음).

import asyncio
import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def load_dotenv(path: Path) -> None:
    """KEY=값 줄을 읽어 아직 없는 환경 변수만 채운다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_yaml_keys(path: Path) -> None:
    """google-ads.yaml 의 client_id·client_secret·refresh_token 만 읽는다(값을 화면에 내지 않는다)."""
    if not path.exists():
        return
    names = {"client_id": "GOOGLE_ADS_CLIENT_ID", "client_secret": "GOOGLE_ADS_CLIENT_SECRET", "refresh_token": "GOOGLE_ADS_REFRESH_TOKEN"}
    for line in path.read_text(encoding="utf-8").splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            key, value = line.split(":", 1)
            if key.strip() in names:
                os.environ.setdefault(names[key.strip()], value.strip().strip('"').strip("'"))


def main() -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT / "backend" / ".env")
    load_yaml_keys(HERE / "google-ads.yaml")

    from app.config import Settings
    from app import keywords
    from app.store import MemoryStore, PgStore

    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    seeds = [a for a in sys.argv[1:] if not a.startswith("--")] or None
    settings = Settings(_env_file=None)
    csv_only = "--csv-only" in flags
    if not csv_only and not settings.DATABASE_URL:
        sys.exit("DATABASE_URL 이 없습니다. backend/.env 에 Neon 주소를 넣거나 --csv-only 로 돌리세요.")
    store = MemoryStore() if csv_only else PgStore(settings.DATABASE_URL)
    if csv_only and seeds is None:
        sys.exit("--csv-only 로 돌릴 때는 시드를 명령 뒤에 적어 주세요.")

    try:
        result = asyncio.run(keywords.collect(store, settings, force="--force" in flags, seeds=seeds))
    except keywords.NotConfigured as e:
        sys.exit(str(e) + " (google-ads.yaml 또는 환경 변수를 확인하세요)")
    if result.get("skipped"):
        print(result["reason"], "(--force 로 무시할 수 있습니다)")
        return

    rows = store.list_keywords(settings.KEYWORD_SITE)
    out = HERE / "keyword_ideas.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["keyword", "avg_monthly_searches", "competition", "bid_low", "bid_high", "score", "status", "seed"])
        for r in rows:
            w.writerow([r["keyword"], r["avg_monthly_searches"], r["competition"], r["bid_low"], r["bid_high"], r["score"], r["status"], r["seed"]])

    print(f"시드 {result['seeds']}개 → 키워드 {result['found']}개 (새로 {result['new']} · 숫자 갱신 {result['updated']} · 검색 50 미만 {result['excluded_under_50']})")
    print(f"'대기' 키워드: {result['waiting_now']}개 · CSV: {out}" + (" (DB 에는 넣지 않음)" if csv_only else ""))
    for s in result["failed_seeds"]:
        print(f"  실패한 시드: {s['seed']} — {s['error']}")
    print("점수 상위 10개:")
    for r in result["top"]:
        print(f"  {r['keyword']} · 검색 {r['avg_monthly_searches']} · 상한 {r['bid_high']}원 · 점수 {r['score']}")


if __name__ == "__main__":
    main()
