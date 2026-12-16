# Stamp Desk 1단계 설계 초안 — 데이터 모델 · 상태 머신 · 시드 시나리오

노션 설계 문서(43838547-38fa-8138-b747-e49d36d280cd)의 6·7절을 구현 가능한 수준으로 내린 초안이다. 승인되면 노션에 붙이고 GitHub `docs/`로 옮긴다.

## 1. 핵심 테이블

### inquiry (문의)
| 필드 | 타입 | 비고 |
|---|---|---|
| id | uuid | |
| tenant_id | uuid | 쇼핑몰 구분, 멀티테넌트 분리 키 |
| channel | enum | talktalk / kakao / coupang / simulator |
| customer_ref | string | 채널 내 고객 식별자 (가짜) |
| body | text | 원문 |
| category | enum? | delivery / exchange / refund / product, 분류 전 null |
| urgency | enum? | low / normal / high |
| status | enum | received → classifying → planned → awaiting_approval / auto_done / escalated → closed |
| order_id | uuid? | 연결된 주문, 없으면 null |
| created_at / updated_at | datetime | |

### plan (처리안)
| 필드 | 타입 | 비고 |
|---|---|---|
| id | uuid | |
| inquiry_id | uuid | 1문의 : N처리안 (수정·재생성 이력) |
| version | int | 같은 문의 안에서 증가 |
| reply_draft | text | 고객에게 보낼 답변 초안 |
| actions | json | 도구 호출 목록. 허용 도구 안에서만: lookup_delivery, check_stock, issue_coupon, create_exchange, create_refund, change_address |
| evidence_ids | json | 근거 문서 ID 목록, 비어 있으면 가드레일에서 차단 |
| risk_level | enum | green / yellow / red |
| risk_reasons | json | 신호등 판정 이유, 카드에 그대로 표시 |
| model | string | 생성 모델·경로 (local-qwen / external) |
| latency_ms / token_cost | int | 평가 지표용 |
| created_at | datetime | |

### approval (승인)
| 필드 | 타입 | 비고 |
|---|---|---|
| id | uuid | |
| plan_id | uuid | |
| approver | string | 승인자 |
| decision | enum | approved / rejected / edited |
| edit_note | text? | 수정 시 무엇을 바꿨는지 |
| idempotency_key | string unique | 같은 처리안 중복 승인 방지 |
| decided_at | datetime | |

### execution (실행)
| 필드 | 타입 | 비고 |
|---|---|---|
| id | uuid | |
| plan_id | uuid | |
| step_index | int | actions 순서 |
| tool | string | 실행한 도구 |
| status | enum | pending / running / done / failed / compensated |
| result | json | 도구 반환값 |
| retry_count | int | 최대 3회, 지수 백오프 |
| compensated_at | datetime? | 부분 실행 후 되돌린 시각 |

### policy (정책, 버전 관리)
- tenant_id, version, effective_from
- auto_refund_limit (금액 임계값), exchange_window_days, coupon_max_amount
- escalate_keywords (보상, 법적, 신고 등), require_evidence (bool)
- 자율성 경계는 코드가 아니라 이 데이터로 정한다. 정책이 바뀌면 새 버전 행을 추가하고, 처리안은 생성 시점 policy_version을 기록한다.

### audit_log (감사 로그)
- id, tenant_id, actor (system / agent / approver 이름), event, target_type, target_id, detail json, created_at
- 상태 전이마다 한 행. "누가 언제 무엇을 어떤 근거로"를 이 테이블 하나로 재구성할 수 있어야 한다.

### 가짜 쇼핑몰 (order / product / stock)
- product: id, tenant_id, name, price, stock, options
- order: id, tenant_id, customer_ref, product_id, amount, status (paid / shipped / delivered / returned), tracking_no, ordered_at

## 2. 승인 상태 머신

```
received → classifying → planned
planned ─ green ─→ executing → done → closed
        ─ yellow → awaiting_approval ─ approved/edited → executing → done/failed
        │                              └ rejected → escalated
        ─ red ───→ escalated → (사람 처리) → closed
executing ─ 실패 → 재시도(최대 3) → 부분 실행이면 보상 → failed → escalated
```

- 전이는 서버만 강제한다. 화면은 상태를 보여주고 결정만 보낸다.
- 멱등성: approval.idempotency_key unique + 실행 시작 시 plan 상태가 awaiting_approval인지 원자적으로 확인. 두 번 눌러도 한 번만 실행된다.
- edited 승인은 원본 plan을 덮지 않고 version+1 새 plan을 만든다. 수정율이 평가 지표가 된다.
- green 자동 실행도 execution·audit_log를 똑같이 남긴다. 자동과 승인의 차이는 사람 개입뿐, 기록은 동일하다.

## 3. 가드레일 판정 규칙 (1차, 규칙 기반 + LLM 보조)

순서대로 검사하고 먼저 걸리는 쪽으로 판정한다.

1. **red**: escalate_keywords 포함 / 금액 > auto_refund_limit의 3배 / 근거 문서 없음 + 돈이 움직이는 action / 분류 신뢰도 낮음
2. **yellow**: 돈·재고가 움직이는 action 포함 (환불·교환·쿠폰·주소 변경) / 금액이 임계값 이하라도 정책 조건 경계
3. **green**: 읽기 전용 action만 (배송 조회, 재고 확인) + 근거 있음

판정 이유는 risk_reasons에 문장으로 남긴다. 예: "환불 금액 42,000원이 자동 한도 30,000원 초과 → 승인 필요". 면접에서 "가드레일이 틀리면" 질문에 이 이유 기록과 사후 지표(초록 오판율)로 답한다.

## 4. 시드 시나리오 (보드게임 쇼핑몰, 데모용 문의 12건)

가짜 쇼핑몰은 보드게임 전문점으로 잡는다. 인상에 남고, 최종 프로젝트(디센트 어시스트)와도 이야기가 이어진다. 상품 예시: 디센트 2판, 글룸헤이븐, 브라스: 버밍엄, 아크 노바, 캐스캐디아, 나의 강점은.(교육용 보드게임). RAG 근거 문서는 상품 설명(플레이 인원·시간·구성품·확장 호환)과 쇼핑몰 정책(교환·환불 기간, 구성품 누락 처리)이다.

신호등이 골고루 나오도록 설계한다.

| # | 종류 | 내용 | 기대 판정 |
|---|---|---|---|
| 1 | 배송 | "디센트 주문한 거 언제 와요?" | green, 배송 조회 자동 답변 |
| 2 | 배송 | "주소 바꿀 수 있어요? 이사했어요" | yellow, 주소 변경 승인 |
| 3 | 교환 | "카드가 휘어져서 왔어요, 교환하고 싶어요" (기간 내) | yellow, 교환 생성 승인 |
| 4 | 교환 | "한 달 전에 산 건데 교환 돼요?" (기간 초과) | red, 정책 밖 |
| 5 | 환불 | "단순 변심 환불요" 소액 (캐스캐디아) | yellow |
| 6 | 환불 | 고액 환불 요청 (글룸헤이븐) | yellow 또는 red (임계값 시연) |
| 7 | 환불 | "환불 안 해주면 신고할게요" | red, 위험 키워드 |
| 8 | 상품 | "아크 노바 몇 명이서 해요? 시간은요?" 근거 문서 있음 | green |
| 9 | 상품 | 근거 없는 확장 호환 질문 | red 또는 보류 (환각 차단 시연) |
| 10 | 상품 | "브라스 재고 있어요?" | green |
| 11 | 배송 | 배송 지연 항의 + 보상 요구 | red |
| 12 | 교환 | 구성품 누락(미니어처 없음) 사진 첨부 | yellow |

폭주 모드는 이 12건을 변형해 100건으로 불린다. 처리 시간·자동 처리율·승인 대기 수를 지표로 보여준다.

## 5. API 뼈대

- `POST /inquiries` 문의 접수 (시뮬레이터가 호출)
- `POST /simulator/burst` 밤사이 문의 일괄 발생
- `GET /inbox?risk=yellow` 승인 인박스 카드 목록
- `POST /plans/{id}/approve|reject|edit` 결정 (idempotency_key 포함)
- `GET /inquiries/{id}/timeline` 문의 전 과정 (audit_log 기반)
- `GET /metrics/daily` 자동 처리율·승인율·수정율·넘김율·차단율
- WebSocket `/ws/inbox` 새 카드·상태 변경 실시간 반영

## 6. 다음 결정

- 1단계 구현 시작 시점: 최종 프로젝트 최소 정리와 병렬로 골격까지 갈지, 12월 22일 이후로 둘지
