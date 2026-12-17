# Stamp Desk 기술 스택

지금 실제로 도는 것만 적었다. 안 만든 기술은 맨 아래 확장 후보로만 남긴다.

| 기술 | 맡는 기능 |
| --- | --- |
| Python FastAPI | 문의 접수, 처리안 생성, 승인 상태 머신, 가드레일 판정, 칸반·지표 조회, 상품·재고 관리, 감사 로그, 어댑터 API |
| SQLite | 문의·처리안·승인·실행·감사 로그·상품·재고·주문·정책·RAG 문서 저장 |
| 로컬 Qwen3.5-4B (Kapitsa, 8011) | 문의 분류(category·urgency·secondary), 처리안(답변+actions) 생성 |
| 스키마 강제 JSON (structured output) | `llm.chat_json`이 OpenAI 호환 `response_format.json_schema`로 분류·처리안·운영자 도구 추출. enum·required로 허용 밖 행동 차단 |
| 키워드 RAG | 상품·정책 근거 검색. 근거가 없으면 가드레일이 빨강으로 넘김 |
| 규칙 폴백 | LLM이 죽었을 때 분류·기본 액션으로 파이프라인 유지 |
| React + Vite + TypeScript | 운영 콘솔(`/`), 쇼핑몰(`/shop`), 고객 상담(`/chat`). 개발은 Vite 프록시, 배포는 `frontend/dist`를 FastAPI가 서빙 |
| 에이전트 전용 분기 (`operator_agent`) | 고객 문의 파이프라인과 분리. 조회(list/inventory)는 즉시, 변경(등록·재고 등)은 승인 카드 |
| GitHub Pages | 더미 데이터 정적 데모. 실제 LLM 처리는 로컬 실행 |

확장 후보 (현재 스택 아님): 임베딩 RAG(문서·정책이 늘고 키워드 오탐이 쌓이면 — 로컬면 `sqlite-vec` 또는 sentence-transformers, 클라우드면 임베딩 API),
PostgreSQL(멀티테넌트 실데이터가 생기면), Redis 큐(문의 폭주 처리량이
문제가 되면), WebSocket(운영자 동시 접속·실시간 인박스 갱신이 필요할 때),
외부 LLM API(품질·비용·지연 비교 시점).
