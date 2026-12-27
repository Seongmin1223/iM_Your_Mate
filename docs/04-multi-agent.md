# 04. 멀티에이전트 오케스트레이션

## 전환·제안 상태 머신 (`backend/app/orchestration/orchestrator.py`)

- **직접 전환 (`switch`):** 제안 수락(`accept_offer`), 모아보기 직행(`target_character`), 직접 호명(`"우디 불러줘"`), 바톤터치 복귀(`return_stack`), 일상 복귀, 사기 피해 긴급 전환(`fraud_damage`).
- **Opt-in 제안 (`offer`):** 일상/타 영역 대화 중 전문 영역 신호가 일정 신뢰도(`HANDOFF_THRESHOLD=0.6`) 이상이면 **자동 전환하지 않고 먼저 제안**합니다.
- **거절 쿨다운:** 제안 거절·무시 시 해당 영역은 `OFFER_COOLDOWN_TURNS=10`턴 동안 재권유하지 않습니다. 단, 서명·클릭·계약 직전 긴급 위험 신호(`imminent` — `계약해도`·`계약할까` 포함 / `fraud_signal`)는 쿨다운 중에도 긴급 제안(⚠)으로 띄웁니다.
- **바톤터치 복귀 스택:** 전문 A → 전문 D처럼 이동하면 `return_stack`에 A를 쌓아 복귀 칩을 노출합니다.
- **체크리스트 진행 중 이탈 보호 & 우선순위 (`iM꺽정`):** `security_checklist`가 활성일 때 `"확인했어"`·`"아직 안 봤어"`·`"잘 몰라"` 같은 짧은 답변, `"체크리스트 이어서 하기"`, `"처음부터 다시 점검"`, 직접 판정 질문은 `_end_specialist()`에서 일상 메이트로 튕기지 않습니다. 우선순위는 **`fraud_damage`(112/1332) > 직접 판정 질문 안내(단계 보존) > 3문항 진행**이며, 명시적 일상 복귀·`DAILY_MONEY`·무관한 잡담·타 캐릭터 전환·`reset-context` 시 상태를 초기화합니다.
- **비교 실험 분기 (`experiment_mode`):** `unified`(Mode A)는 동일 LLM·지식·분류·Pre-fill 도구를 유지한 채 역할 전환·제안과 `iM꺽정` 체크리스트 개입만 생략해 `specialist`(Mode B)와 공정 비교합니다.

## 인수인계 요약 & 일시 맥락 분리

- 제안 카드(`HandoffOffer`)는 `reason`과 `context_items`를 함께 반환합니다.
- `memory_notes` 기반 항목은 `ephemeral=False`, 소득 등 현재 턴 추출 항목은 `ephemeral=True`(`이번 대화 · 저장 안 함`)로 구분됩니다.
- 수락 시 고객이 수정·제외한 `handoff_context`는 PII 재마스킹 후 해당 전환 턴의 `ctx.handoff_summary`로만 1회성 전달됩니다.

## 역할 질문 오인 방지

- `"그거 우디 담당 아니야?"`처럼 역할 자체를 묻는 발화에서는 캐릭터를 강제 소환하지 않도록 라우터를 보정했습니다 (`82ab025`).

## SSE 스트리밍 순서 (`POST /api/chat/stream`)

```text
전환 시: session → typing(나가는 메이트) → bridge → typing(받는 메이트) → turn → done
일반 턴: session → typing → turn → done
```
