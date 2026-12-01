"""Vercel 함수 입구: backend/app 의 FastAPI 앱을 그대로 쓴다.

vercel.json 이 /api/* 와 /health 를 이 함수로 보내고, FastAPI 는 원래 주소(/api/hub …)로 경로를 찾는다.
인증키는 Vercel 프로젝트 환경 변수(WORK24_JOB_KEY, WORK24_TRAINING_KEY, DATA_GO_KR_KEY)로 넣는다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.main import app  # noqa: E402,F401
