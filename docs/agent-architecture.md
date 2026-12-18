# Stamp Desk — 운영 에이전트 현재 구조 (2026-12-18)

> 고객 문의 파이프라인과 분리된 **에이전트 탭(`/operator/chat`)** 기준.

## 한 줄 요약

자연어 → **LLM이 CRUD/intent 판단** → R이면 **filters/columns 스펙** → 검증 → 어댑터 GET → (샵이 무시하면 Desk 보정) → 응답.  
C/U/D는 **승인 카드** 후에만 샵 반영.

## 레이어

| 층 | 역할 | 비고 |
|---|---|---|
| 프론트 `AgentView` | 채팅, think, 승인 UI | `POST /operator/chat` |
| Stamp Desk `stamp_desk.db` | inquiry/plan/approval/execution/감사 | 상품 진실 원본 아님 |
| `adapter.py` | 샵 HTTP 클라이언트 | `SHOP_ADAPTER_URL` |
| 샵 `shop.hyeheaglab.com` | 상품 CRUD·재고 | 어댑터 API |
| Kapitsa LLM | intent + read 스펙 | `qwen3.5-9b` @ 8011 |

## 채팅 처리 순서 (함수)

1. `main.operator_chat` → `operator_agent.handle`
2. `_extract` — **LLM 우선** CRUD/intent (`_rule_intent` 우선 경로는 비활성, 실패 시만 폴백)
3. 슬롯 보조: `_rule_slots` (숫자·rename 보완)
4. 분기
   - **R** → `_do_read` → LLM `filters`/`columns` → 화이트리스트 → `adapter.list_products`
   - **슬롯 부족** → `_ask_payload` (pending)
   - **C/U/D** → `_do_write` → `service.create_plan` → 승인 대기
5. 승인 시 `service.decide` → `execute_plan` → `adapter.execute_tool`

## R (조회) 목표 흐름

```
자연어
  → LLM: intent = list_products | inventory | check_stock
  → LLM: filters + columns (+ sql_preview 참고용)
  → normalize_filters / normalize_columns (화이트리스트)
  → GET /adapter/products?name_eq=…&columns=…
  → [목표] 샵이 SQL 조립·실행 후 걸러진 행 반환
  → [현재 폴백] 샵이 무시하면 Desk가 동일 스펙으로 보정
```

### 허용 filters

`min_price`, `max_price`, `min_stock`, `max_stock`, `stock_lt`, `stock_gt`, `category`, `name_eq`, `name_like`  
(숫자 `0` = 미설정으로 제거)

### 허용 columns

`id`, `name`, `price`, `stock`, `category`, `visible`

기본 목록 SQL도 `visible`을 SELECT에 포함. 필터: `1` 공개, `0` 비공개, `-1` 전체.
샵 `/adapter/products`가 공개만 주면 비공개·전체는 `/api/admin/products` 폴백.

### SQL

- `sql_preview` / `어댑터 기준 SQL`은 **think 참고용**
- Desk가 샵에 raw SQL을 보내지 않음

## C/U/D (변경)

| CRUD | intent | 실행 |
|---|---|---|
| C | `register_product` | 승인 후 `POST /adapter/products` |
| U | `update_product`, `adjust_stock` | 승인 후 PATCH / stock adjust |
| D | `delete_product` | 승인 후 `DELETE /adapter/products/{id}` (샵이 405면 `DELETE /api/admin/products/{id}` 폴백) |
| D(숨김) | `hide_product` | 승인 후 hide (영구 삭제 아님) |

사람이 승인하기 전에는 샵 DB가 바뀌지 않음.

## 미완 / 전제

- **샵 어댑터가 쿼리 파라미터를 SQL WHERE/SELECT로 매핑**해야 서버 측 필터가 완성됨
- 샵을 제어할 수 없으면 Desk 클라이언트 보정(또는 로컬 동기화/프록시 어댑터)이 현실적 대안

## 관련 커밋

- `28c0848` LLM intent 우선 + read SQL 초안
- `70abd9b` LLM filters/columns → 어댑터 GET, SQL은 참고용
