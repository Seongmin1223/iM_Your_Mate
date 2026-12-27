# 03. 시스템 아키텍처

## 계층 매핑 (L1 ~ L6)

| 계층 | 구현 경로 | 역할 |
|---|---|---|
| L1 채널·UI | `frontend/` | 일상/전문 대화창, 겨울 테마 홈, Pre-fill 시트, Developer Trace, 답변 근거 패널, 여정 보드(`prototype_simulation`), `/setup` 설정, `/simulator` 시뮬레이터 |
| L2 진입 통제·라우팅 | `backend/app/gateway/` | `pii.py` 마스킹, `quota.py` 일일 메이트 에너지, `router.py` 의도·위험 분류(`특이사항` 선점·`계약해도` 긴급 감지), `access.py` 접속 코드 |
| L3 오케스트레이션·지식 | `backend/app/orchestration/`, `llm/`, `knowledge/`, `products/`, `security_checklist.py`, `simulator.py` | 전환·제안·바톤터치(`experiment_mode` 분기), `iM꺽정` 3문항·판정 차단 지시, 멀티 LLM 어댑터, 1-hop 지식팩 검색, 결정론적 금융 계산식 |
| L4 출력 가드레일 | `backend/app/guardrail/filters.py` | 규제 금칙어·`특이사항 없음 · 안전합니다`·단독 `계약해도 돼`·`유효/효력` 단정 차단, 다크패턴 결정론 차단, 부정 발화 가드, 본인 확인·공식 이관 CTA |
| L5 세션·기억 | `backend/app/session.py`, `backend/app/memory/notes.py` | SQLite 세션(30일 TTL, `security_checklist` 활성 상태 포함·하위 호환), 최근 10턴, 보이는 기억 노트(상한 12~20·PII 차단·소득 비저장) |
| L6 Pre-fill (목업 경계) | `backend/app/prefill/engine.py` | 목 계좌 + 기억 노트 + 대화 맥락 기반 10종 초안 생성, 2단계 고객 확인 |

## 요청 처리 흐름

```mermaid
flowchart LR
    U[사용자 입력] --> PII[L2 PII 마스킹]
    PII --> RT[L2 의도·위험 분류]
    RT --> SW{전환·제안 판단}
    SW --> SC[iM꺽정 3문항·<br/>판정 차단 지시]
    SC --> RAG[L3 지식 카드 1~2장 & 1-hop 힌트]
    RAG --> CALC[결정론적 계산식<br/>적금 vs 예담대]
    CALC --> LLM[TurnGenerator<br/>BAZE / Solar / Gemini / Demo]
    LLM --> GR[L4 가드레일 &<br/>숫자 일치 보정]
    GR --> MEM[L5 기억 노트<br/>소득 비저장]
    MEM --> PF[L6 Pre-fill 초안<br/>10종 · 목업]
    PF --> OUT[SSE 응답<br/>+ 근거 패널 + 옵트인 Trace]
```

## 멀티 LLM 런타임 & 로컬 설정

- `TurnGenerator` 인터페이스(`backend/app/llm/base.py`)로 제공사를 분리했습니다.
- `LLM_PROVIDER=auto` 우선순위: `BAZE_API_KEY` → `baze` > `UPSTAGE_API_KEY` → `solar` > `GEMINI_API_KEY` → `gemini` > `demo`(오프라인 목업).
- `backend/app/setup.py`가 로컬(`127.0.0.1`·`::1`·`localhost`, 프록시 헤더 차단)에서만 `/setup` 화면과 무중단 런타임 교체를 제공합니다.
- `evaluation/`(`run_eval.py`, `compare_modes.py`)은 `LLM_PROVIDER=demo` 기준 오프라인 회귀와 Mode A(`unified`) / Mode B(`specialist`) 비교 하니스를 별도로 실행합니다.
