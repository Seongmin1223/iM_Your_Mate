# 07. 사전 입력(Pre-fill) & 은행 시스템 경계

## 지원 도구 10종 (`backend/app/prefill/engine.py`)

| 도구 ID | 용도 |
|---|---|
| `quick_transfer` | 원탭 퀵이체 · 월세 · 가족/친구 송금 초안 |
| `money_request` | N빵 등 나에게 송금 요청 (`674ea5b`) |
| `moim_account` | 모임통장 · 정기 회비 정산 |
| `emergency_box_save` | 비상금박스 · 참았음 저축 |
| `balance_fill` | 잔액 부족분 채우기 |
| `set_goal` | 목표 적금 · 자동이체 설정 |
| `oneshot_limit_check` | 공식 원샷한도조회 준비 초안 |
| `jeonse_loan_apply` | 무방문전세대출 사전 입력 초안 |
| `deposit_collateral_loan` | 예적금담보대출 사전 입력 초안 |
| `fx_exchange` | 비대면 외화 환전 초안 |

## 우선순위 결합 & 출처 표시

`알림 조건(trigger_slot)` → `기억 노트(memory_note)` / `이번 대화(chat_context, 소득 등 저장 안 함)` → `목 계좌 스냅샷(mock_bank)` 순으로 채우고 각 필드에 출처 배지를 표시합니다.

## 부정 발화 오부착 방지 & 2단계 확인

- `"전세대출 신청 안 하면 겁줘"` 같은 부정 가정문에는 대출 Pre-fill 카드를 붙이지 않습니다 (`fb4d172`, `136acc3`).
- AI는 초안 채움까지만 수행하고, 고객이 `#prefill-sheet`에서 값을 직접 수정·확인한 뒤 공식 코어·심사 목업 화면으로 넘어갑니다.
