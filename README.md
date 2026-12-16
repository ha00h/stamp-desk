# Stamp Desk

Approval-first AI agent for commerce support operations.
AI does the work, humans just stamp.

쇼핑몰 상담 운영 플랫폼 안에 승인형 처리 에이전트를 넣은 포트폴리오 프로젝트입니다.
밤사이 쌓인 문의가 처리안 카드로 정리되고, 상담원은 신호등(초록 자동·노랑 승인·빨강 사람 넘김)을 보고 승인만 하면 됩니다.

## 핵심 파이프라인

문의 분류 → RAG → 처리안 → 가드레일 → 승인/실행 → 평가 반복

## 문서

- [개념](docs/concept.md)
- [구현 계획](docs/implementation-plan.md)

## 상태

설계 단계. 코어 파이프라인부터 구현 예정입니다.

## 백엔드 골격 (1단계)

- `backend/app/db.py` — SQLite 스키마 (문의·처리안·승인·실행·정책·감사 로그·상품·주문·문서)
- `backend/app/seed.py` — 보드게임 쇼핑몰 시드 (상품 5종, 정책, 데모 문의 12건)
- `backend/app/service.py` — 승인 상태 머신, 가드레일 신호등 판정, 멱등 승인, 지표
- `backend/app/main.py` — FastAPI API 뼈대

실행: `cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload`
테스트: `python3 -m unittest discover -s backend/tests`
