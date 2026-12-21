# Stamp Desk

Approval-first AI agent for commerce support operations.
**AI does the work, humans just stamp.**

쇼핑몰 운영자를 위한 승인형 처리 에이전트 포트폴리오 프로젝트입니다.

- 방향 2개
  - 고객 상담 문의 처리
  - 운영자 쇼핑몰 관리
- 공통 구조
  - 에이전트 처리안 생성
  - 운영자 승인
  - 어댑터 API 실행

> **공개 데모:** https://ha00h.github.io/stamp-desk/
> GitHub Pages에 React 콘솔을 올리고, API는 Tailscale Funnel(`https://macbook-pro.tail4b5a54.ts.net`)로 로컬 백엔드에 연결합니다. Funnel·백엔드가 켜져 있어야 인박스·에이전트가 동작합니다.

![Stamp Desk 구조](https://shop.hyeheaglab.com/images/4d12f5e4-b3bf-4716-82ff-288b5e079f5f.png)

## 왜 만들었나

상담 자동화는 지금까지 "답변"에서 멈춰 있습니다. 챗봇이 추천 답변을 만들어줘도 환불·교환 같은 실제 처리는 사람이 주문 시스템을 열어 손으로 합니다. 반대로 AI에게 처리를 통째로 맡기면 정책 밖 약속과 잘못된 환불로 사고가 납니다.

Stamp Desk는 자동화와 사람 개입의 경계를 설계한 구조입니다. 가벼운 일은 AI가 끝내고, 무거운 일은 AI가 처리안을 만들어 사람이 승인만 하고, 위험한 일은 사람에게 넘깁니다. 모든 과정은 감사 로그로 남습니다.

## 핵심 장면

- 장면 1: 고객 문의 (Desk 인박스)
  - 밤사이 문의 → 처리안 카드
  - 신호등: 초록 자동·노랑 승인·빨강 사람 넘김
- 장면 2: 운영자 요청 (에이전트 탭)
  - 자연어로 상품·회원·주문·샵 문의 조회/변경
  - 예: "윙스팬 55000원 재고 7개로 등록해줘", "답변이 필요한 문의 보여줘"
  - 조회는 승인 없이 즉시, 쓰기는 오른쪽 초안 카드 → 승인 카드
  - 사진 첨부 가능 (상품 등록 등)
  - 도장 승인 후 실제 쇼핑몰 반영, 반려 시 반영 없음
- 장면 3: 샵 고객 문의 답글
  - 대기(open)·무답변 목록에 **답변 달기**
  - 오른쪽 열에 문의 카드(제목·이름·시간·본문 + 스크롤 답변란)
  - **답변달기** → 채팅에 승인 카드(요약). 현재값이 없으면 항목·내용만 표시

## 구조

```
채널(톡톡·카카오톡·쿠팡) → 문의 분류 → RAG 근거 검색 → 처리안 생성
→ 가드레일 신호등 판정 → 자동 실행 / 승인 후 실행 / 사람 넘김
→ 평가 지표 (자동 처리율·승인율·수정율·넘김율·차단율)
```

운영자 에이전트(도메인 분리):

```
자연어 → LLM/규칙 분류 → 상품|회원|주문|문의 도메인
→ R: 어댑터 즉시 조회 (도메인별 필터·컬럼)
→ C/U/D: 오른쪽 초안 카드 → /operator/write-drafts → 승인 카드 → 어댑터 실행
```

- 분류: delivery / exchange / refund / product / other. 복합 문의는 주 분류 + 보조 분류.
- LLM: 로컬 Qwen3.5-9B (Kapitsa), **structured output**(`response_format.json_schema`)으로 분류·처리안·운영 도구를 스키마 JSON에 고정. 서버가 없으면 규칙 폴백.
- 처리안: 답변 초안 + 실행 계획(허용 도구 안에서만) + 근거 문서 ID.
  - 고객 상담 경로: 배송 조회·재고 확인·상품 추천 / 쿠폰·교환·환불·주소 변경 등
  - 운영자 경로: 상품 CRUD·재고·비공개, 회원·주문·문의 조회, **문의 답글(`answer_inquiry`)**
- 가드레일: 빨강부터 검사. 위험 키워드, 금액 임계값, 교환 기간, 근거 유무.
- 승인 상태 머신: 대기 → 승인/반려/수정 → 실행 → 완료/실패. 멱등 승인.
- 실행 경계
  - 에이전트 DB 직접 접근 금지
  - 한판 즐겨봐 어댑터 API 경유, 승인 후 실제 호출
  - 실제 연동 시 네이버·쿠팡 채널 API 어댑터로 교체

가짜 쇼핑몰은 보드게임 전문점으로 잡았습니다. 상품: 디센트 2판, 글룸헤이븐, 브라스: 버밍엄, 아크 노바, 캐스캐디아.

## 실행

```bash
# 1) 프론트 빌드
cd frontend
npm install
npm run build

# 2) 백엔드 (+ 로컬 LLM)
cd ../backend
pip install -r requirements.txt
kapitsa serve --private --port 8011 --model 9b:4bit
LLM_BASE_URL=http://127.0.0.1:8011/v1 LLM_MODEL=qwen3.5-9b uvicorn app.main:app --port 8010
# 브라우저에서 http://localhost:8010
```

프론트만 핫리로드할 때:

```bash
# 터미널 A — API
cd backend && uvicorn app.main:app --port 8010
# 터미널 B — Vite (API는 /inbox 등을 8010으로 프록시)
cd frontend && npm run dev
# http://localhost:5173
```

테스트: `python3 -m unittest discover -s backend/tests`

## GitHub Pages + Tailscale Funnel

공개 데모는 Pages(UI) + Funnel(API) 조합입니다.

```bash
# 1) 로컬 백엔드 (Funnel이 붙을 포트)
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8010

# 2) Tailscale Funnel (HTTPS 공개)
tailscale funnel --bg 8010
# 확인: curl -sI https://macbook-pro.tail4b5a54.ts.net/metrics/summary

# 3) Pages용 프론트 빌드 → docs/ 동기화 후 커밋·푸시
./scripts/deploy-pages.sh
git add docs frontend backend/app/main.py scripts/deploy-pages.sh
git commit -m "chore: GitHub Pages 데모를 Funnel API에 연결한다"
git push
```

- Pages URL: https://ha00h.github.io/stamp-desk/
- API base: `frontend/.env.pages`의 `VITE_API_BASE` (기본 Funnel 주소)
- Funnel URL이 바뀌면 `.env.pages`를 고친 뒤 `./scripts/deploy-pages.sh`를 다시 실행하세요.
- 맥이 꺼지거나 Funnel이 꺼지면 UI는 보이지만 API 호출은 실패합니다.

## 문서

- [개념](docs/concept.md)
- [구현 계획](docs/implementation-plan.md)
- [1단계 설계](docs/stage1-design.md)
- [어댑터 설계](docs/adapter-design.md)
- [기술 스택](docs/tech-stack.md)

## 상태

- 구현 완료
  - 고객 문의: 분류 → RAG → 처리안 → 가드레일 → 승인 인박스
  - 쇼핑몰 관리: 자연어 → 도메인별 조회/쓰기 → 승인 후 어댑터 실행
  - 어댑터·에이전트 도메인 모듈: 상품 / 회원 / 주문 / 문의
  - 도메인별 목록 필터·컬럼 화이트리스트 (등급·포인트, 주문 상태, 문의 open/답글유무 등)
  - 문의 답글: 목록 **답변 달기** → 오른쪽 문의 카드 → 승인 카드
  - 승인 카드: 현재값이 없는 신규/첫 답글은 항목·내용만 표시
  - 이미지 업로드: 승인 카드·실제 상품 카드 표시
  - 프론트: React + Vite + TypeScript (운영 콘솔·쇼핑몰·상담)
  - LLM structured output: 스키마 강제 JSON
  - 공개 데모: GitHub Pages + Tailscale Funnel API
- 남은 것
  - 데모 영상
  - 외부 API 경로 비교
  - RAG 임베딩 교체 검토 (지금은 키워드 RAG로 충분)
