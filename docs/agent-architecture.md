# Stamp Desk — 운영 에이전트 구조 (2026-12-18)

> 고객 문의 파이프라인과 분리된 **에이전트 탭(`/operator/chat`)** 기준.

## 한 줄 요약

자연어 → **도메인 + intent** → R이면 조회 스펙 → 어댑터/관리자 API → 응답.  
C/U/D(쓰기)는 **승인 카드** 후에만 샵 반영.

## 도메인 (샵 진실 원본)

| 도메인 | 조회 | 쓰기(승인 후) | 샵 API (현재) |
|---|---|---|---|
| **product** | 목록·재고·단건 재고 | 등록·수정·재고·숨김·삭제 | `/adapter/products*`, 삭제는 admin 폴백 |
| **member** | 회원 목록 | (미연결) | `GET /api/admin/members` |
| **order** | 주문 목록·단건 | 상태 변경 | `GET /api/admin/orders`, `GET /adapter/orders/{id}`, `POST /api/admin/orders/{id}/status` |
| **inquiry** | 고객 문의 목록·단건 | 답변·상태 | `GET /adapter/inquiries` (+ admin 목록 폴백), `POST /adapter/inquiries/{id}/answer`, `POST /api/admin/inquiries/{id}/status` |

Desk `stamp_desk.db`의 inquiry/plan/approval은 **승인 워크플로 전용**이고, 샵 고객 문의·주문·회원과 별개다.

## 레이어

| 층 | 역할 |
|---|---|
| 프론트 `AgentView` | 채팅, think, 도메인 표, 승인 UI |
| Stamp Desk DB | plan / approval / execution / 감사 |
| `adapter/` | 도메인 어댑터 facade (`products`·`members`·`orders`·`inquiries`) |
| `operator_agent/` | 채팅 라우터 + `domains/` (product·member·order·inquiry) |
| 샵 `shop.hyeheaglab.com` | 상품·회원·주문·문의 |
| Kapitsa LLM | mode / intent / 슬롯 / 조회 스펙 |

### 패키지 구조

```
adapter/
  __init__.py      # execute_tool 디스패치 + 레거시 re-export
  common.py        # HTTP call, AdapterError
  products.py
  members.py
  orders.py
  inquiries.py

operator_agent/
  __init__.py      # handle / create_write_plan facade
  agent.py         # 분류·상품 R/W·승인 흐름 (점진 분리 중)
  domains/
    product.py | member.py | order.py | inquiry.py
```

## Intent 맵

### R (즉시)

| intent | 도메인 |
|---|---|
| `list_products`, `inventory`, `check_stock` | product |
| `list_members` | member |
| `list_orders`, `get_order` | order |
| `list_inquiries`, `get_inquiry` | inquiry |

### C/U/D (승인)

| intent | 도메인 |
|---|---|
| `register_product`, `update_product`, `adjust_stock`, `hide_product`, `delete_product` | product |
| `answer_inquiry` | inquiry |
| `update_order_status` | order |
| `update_inquiry_status` | inquiry |

## 처리 순서

1. `operator_agent.handle` → `_extract` (LLM 우선, 규칙 폴백)
2. **R** → 도메인 조회 (`_do_read` / `_do_domain_read`) → 표 응답
3. **슬롯 부족** → ask / draft
4. **쓰기** → `create_plan` → 승인 → `execute_tool`

## 전제 / 폴백

- 어댑터에 없는 목록(회원·전체 주문·숨김 상품 등)은 **admin API 폴백**
- Desk는 샵에 raw SQL을 보내지 않음 (참고 SQL은 think용)
