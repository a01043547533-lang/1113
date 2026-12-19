"""환경 설정. .env 파일에서 읽는다 (.env.example 참고)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 고용24 Open API 인증키 (work24.go.kr > 고객센터 > OPEN-API > 서비스 소개 및 신청)
    # WORK24_TRAINING_KEY: 국민내일배움카드 훈련과정(310L01)
    # WORK24_JOB_KEY: 채용행사(210L11)에 쓴다. 일반 채용정보(210L01)는 기업회원 전용이라 개인 키로는 안 된다.
    WORK24_JOB_KEY: str = ""
    WORK24_TRAINING_KEY: str = ""

    # 공공데이터포털 인증키(선택). Q-Net API는 2026-11 현재 키 없이도 응답하지만, 있으면 함께 보낸다.
    DATA_GO_KR_KEY: str = ""

    WORK24_BASE: str = "https://www.work24.go.kr/cm/openApi/call"
    HTTP_TIMEOUT: float = 15.0

    # 간단한 메모리 캐시 TTL(초). 일일 호출량 제한 때문에 반드시 캐시한다.
    CACHE_TTL: int = 60 * 30

    CORS_ORIGINS: str = "http://localhost:5173"

    # --- 관리자 페이지(/admin/). 값은 Vercel 환경 변수에만 넣고 저장소에는 넣지 않는다.
    # 앞의 네 개 중 하나라도 비면 관리자 기능 전체가 닫힌다(기본 비밀번호 없음).
    DATABASE_URL: str = ""           # Neon Postgres 주소(Vercel 에서 DB 를 연결하면 자동으로 들어옴)
    ADMIN_EMAIL: str = ""            # 대표 관리자 로그인 이메일
    ADMIN_PASSWORD: str = ""         # 대표 관리자 비밀번호
    SESSION_SECRET: str = ""         # 로그인 표 서명용 임의의 긴 글자열
    DEPLOY_HOOK_URL: str = ""        # 글을 공개·수정하면 부르는 Vercel 배포 훅(없으면 자동 반영 안 됨)
    BLOB_READ_WRITE_TOKEN: str = ""  # 사진 저장소(Vercel Blob). 없으면 사진 올리기만 꺼짐

    # --- 키워드 수집(Google Ads 키워드 플래너, app/keywords.py)과 자동 글 작성(app/autowrite.py)
    # Vercel Cron 이 /api/cron/* 를 부를 때 'Authorization: Bearer <CRON_SECRET>' 을 붙인다. 비어 있으면 cron 주소 전체가 닫힌다.
    CRON_SECRET: str = ""
    GOOGLE_ADS_CLIENT_ID: str = ""
    GOOGLE_ADS_CLIENT_SECRET: str = ""
    GOOGLE_ADS_REFRESH_TOKEN: str = ""
    GOOGLE_ADS_API_VERSION: str = "v26"      # 2026-12 기준 최신. 구글이 새 버전을 내면 환경 변수만 바꾼다
    GOOGLE_ADS_CUSTOMER_ID: str = "6824069909"
    GOOGLE_ADS_LOGIN_CUSTOMER_ID: str = ""   # 관리자(MCC) 계정을 거칠 때만
    KEYWORD_SITE: str = "jobmatch"           # keyword_queue·keyword_seeds 의 site 값
    ANTHROPIC_API_KEY: str = ""
    POST_MODEL: str = "claude-opus-5-5"
    # 2026-12-19 사용자 지시 "모든 블로그를 오픈ai로 api변경": OPENAI_API_KEY 가 있으면 자동 글 작성을 OpenAI 로 한다.
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-6.2-sol"
    OPENAI_EFFORT: str = "medium"


@lru_cache
def get_settings() -> Settings:
    return Settings()
